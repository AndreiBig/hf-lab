"""Încărcarea modelelor (llama.cpp, transformers, diffusers) și generarea."""
import gc
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
import gradio as gr
import httpx
import psutil
from huggingface_hub import HfApi, hf_hub_download
import app_manager
import library
import hf_apps
from huggingface_hub.utils import GatedRepoError, RepositoryNotFoundError, HfHubHTTPError

from hflab.core import *  # noqa: F401,F403
import hflab.hdd as _hdd
import hflab.local as _local
import hflab.loading as _loading


# ----------------------------------------------------------------------------- încărcare model
def short_name(name):
    """Nume scurt pentru afișare: fișierul + folderul lui (nu toată calea /media/...)."""
    p = Path(str(name))
    ssd = "⚡ " if str(name).startswith(SSD_CACHE + "/") else ""
    if p.suffix == ".gguf":  # fișierul spune deja modelul + cuantizarea
        return ssd + library.SHARD.sub("", p.stem + ".gguf").removesuffix(".gguf")
    return ssd + (p.name if p.is_absolute() else str(name).replace("__", "/"))


def model_size(path):
    p = Path(path)
    if p.is_file() and library.SHARD.search(p.name):
        return sum(f.stat().st_size for f in p.parent.glob(library.SHARD.sub("-*-of-*.gguf", p.name)))
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


def on_slow_disk(path):
    """HDD extern / disc USB: încărcarea durează mult mai mult."""
    p = str(Path(path).resolve())
    return p.startswith(("/media/", "/run/media/", "/mnt/"))


def ensure_llamacpp(progress=None):
    """Instalează llama.cpp (fără parolă, ~30 MB) dacă lipsește. Întoarce None sau mesaj de eroare."""
    if app_manager.find("llama.cpp"):
        return None
    msg = app_manager.install("llama.cpp")
    if msg.startswith(("❌", "Așteaptă")):
        return msg
    t0 = time.time()
    while app_manager.JOB["status"] == "running" and time.time() - t0 < 600:
        if progress:
            progress(0.05, desc="Instalez llama.cpp (prima dată, ~30 MB)…")
        time.sleep(1)
    return None if app_manager.find("llama.cpp") else "❌ Instalarea llama.cpp a eșuat (vezi Interfețe → Servere → Jurnal)."


# setări de viteză din 🧪 Testare → Setări avansate (valabile pentru următoarea încărcare)
SPEED = {"kv": "q8_0", "draft": "", "free_ollama": True, "gpus": "auto", "split": ""}
KV_CHOICES = [("q8_0 — jumătate din memorie, practic fără pierderi (recomandat)", "q8_0"),
              ("f16 — precizie maximă, memorie dublă", "f16"),
              ("q4_0 — un sfert din memorie, mică pierdere de calitate", "q4_0")]


def gguf_family(name):
    """Familia modelului din numele fișierului (ex. qwen2.5, gemma-4, llama-3.2): același tokenizer."""
    n = Path(str(name)).name.lower()
    n = re.sub(r"^(meta-|hf-|unsloth-)", "", n)
    m = re.match(r"([a-z]+(?:[-_]?\d+(?:\.\d+)?)?)", n)
    return m.group(1).replace("_", "-") if m else n


# familii cu același tokenizer (ajutătorul poate fi din oricare)
FAMILY_ALIAS = {"llama-3.1": "llama-3", "llama-3.2": "llama-3", "llama-3.3": "llama-3", "llama-3": "llama-3",
                "qwen2": "qwen2.5", "qwen2.5": "qwen2.5"}

# ajutătoare mici recomandate, verificate pe Hugging Face: familie → (repo, fișier)
DRAFTS = {
    "qwen2.5": ("Qwen/Qwen2.5-0.5B-Instruct-GGUF", "qwen2.5-0.5b-instruct-q8_0.gguf"),
    "qwen2.5-coder": ("Qwen/Qwen2.5-Coder-0.5B-Instruct-GGUF", "qwen2.5-coder-0.5b-instruct-q8_0.gguf"),
    "qwen3": ("Qwen/Qwen3-0.6B-GGUF", "Qwen3-0.6B-Q8_0.gguf"),
    "qwen3.5": ("unsloth/Qwen3.5-0.8B-GGUF", "Qwen3.5-0.8B-Q8_0.gguf"),
    "llama-3": ("bartowski/Llama-3.2-1B-Instruct-GGUF", "Llama-3.2-1B-Instruct-Q4_K_M.gguf"),
    "gemma-3": ("ggml-org/gemma-3-1b-it-GGUF", "gemma-3-1b-it-Q8_0.gguf"),
    "gemma-4": ("unsloth/gemma-4-E2B-it-GGUF", "gemma-4-E2B-it-Q8_0.gguf"),
}


def same_family(a, b):
    fa, fb = gguf_family(a), gguf_family(b)
    return FAMILY_ALIAS.get(fa, fa) == FAMILY_ALIAS.get(fb, fb)


def draft_for(main):
    """(repo, fișier) ajutătorul recomandat pentru modelul `main`, sau None."""
    fam = gguf_family(main)
    fam = FAMILY_ALIAS.get(fam, fam)
    if "coder" in Path(str(main)).name.lower() and fam + "-coder" in DRAFTS:
        return DRAFTS[fam + "-coder"]
    return DRAFTS.get(fam)


def draft_download(main):
    """Pune în coada de descărcare ajutătorul potrivit pentru modelul ales (în models/)."""
    import hflab.downloads as _downloads
    if not main or not str(main).lower().endswith(".gguf"):
        return "⚠️ Alege întâi un model GGUF (ajutătorul merge doar cu llama.cpp)."
    rec = draft_for(main)
    if not rec:
        return f"⚠️ Nu am un ajutător recomandat pentru familia `{gguf_family(main)}`."
    repo, fname = rec
    if (MODELS_DIR / repo.replace("/", "__") / fname).exists():
        SPEED["draft"] = "auto"
        return f"✅ Ajutătorul `{fname}` e deja descărcat; „automat” îl va folosi."
    SPEED["draft"] = "auto"
    return _downloads.start_download(repo, [fname], "") + f"\n\nAjutător pentru `{short_name(main)}`; " \
        "după descărcare, „Model ajutător: automat” îl folosește singur."


# profiluri: setări gata făcute pentru llama.cpp (valorile exacte rămân modificabile)
PROFILES = {
    "rapid": {"nctx": 4096, "ngl": -1, "kv": "q8_0", "draft": "auto"},
    "echilibrat": {"nctx": 16384, "ngl": -1, "kv": "q8_0", "draft": ""},
    "context": {"nctx": 0, "ngl": -1, "kv": "q4_0", "draft": ""},
    # modele MoE mai mari decât placa (ex. 30B–235B pe un calculator cu mult RAM): pe placă stau straturile comune
    # și contextul, experții în RAM; NUMA pornit dacă sunt mai multe procesoare
    "mare": {"nctx": 16384, "ngl": -1, "kv": "q8_0", "draft": "", "numa": True},
}
PROFILE_CHOICES = [("Rapid — context scurt, totul pe placă, cu ajutător", "rapid"),
                   ("Echilibrat — 16k context, memorie context q8_0", "echilibrat"),
                   ("Context lung — cât încape, memorie context q4_0", "context"),
                   ("Model mare — placă + RAM (MoE), toate procesoarele", "mare"),
                   ("Reglat automat — ce s-a măsurat pentru fiecare model; la celelalte, setările de mai jos", "tuned"),
                   ("Personalizat — setările de mai jos", "custom")]


def draft_choices():
    """Modele GGUF mici care pot fi „ajutător”; „auto” = cel mai mic din aceeași familie."""
    out = [("fără (normal)", ""), ("automat: cel mai mic model din aceeași familie", "auto")]
    for label, v in _local.local_choices():
        if v.endswith(".gguf") and not library.SHARD.search(v):
            out.append((f"{short_name(v).replace('⚡ ', 'SSD · ')} · {human(model_size(MODELS_DIR / v))}", v))
    return out


def pick_draft(main, choice):
    """Alege modelul ajutător pentru `main` (cale) sau None, cu motivul."""
    if not choice:
        return None, ""
    main = Path(main)
    if choice != "auto":
        d = MODELS_DIR / choice
        if not same_family(d, main):
            return None, f"ajutătorul `{short_name(choice)}` e din altă familie decât modelul (tokenizer diferit)"
        return str(d), ""
    size = model_size(main)
    if size < 2.5e9:  # modelele mici sunt deja rapide: nu e nevoie de ajutător (și nici de avertisment)
        return None, ""
    cands = [MODELS_DIR / v for _, v in _local.local_choices()
             if v.endswith(".gguf") and not library.SHARD.search(v) and same_family(v, main)]
    cands = [c for c in cands if c.resolve() != main.resolve() and model_size(c) < size / 3]
    if not cands:
        return None, f"nu am găsit un model mic din familia `{gguf_family(main)}` (de cel puțin 3× mai mic)"
    coder = "coder" in main.name.lower()  # un ajutător „coder” pentru un model „coder”
    return str(min(cands, key=lambda c: (("coder" in c.name.lower()) != coder, model_size(c)))), ""


_GGUF_FMT = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def gguf_meta(path, keys_end="tokenizer."):
    """Cheile simple din antetul GGUF (arhitectură, nr. de experți…), fără vocabular. {} dacă nu se poate citi."""
    import struct
    out = {}
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                return {}
            f.read(4 + 8)
            n_kv = struct.unpack("<Q", f.read(8))[0]

            def val(t):
                if t == 8:
                    return f.read(struct.unpack("<Q", f.read(8))[0]).decode(errors="replace")
                if t == 9:
                    it, n = struct.unpack("<IQ", f.read(12))
                    return [val(it) for _ in range(n)] if n < 4096 else None
                fmt = _GGUF_FMT[t]
                return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]
            for _ in range(min(n_kv, 512)):
                key = f.read(struct.unpack("<Q", f.read(8))[0]).decode(errors="replace")
                if key.startswith(keys_end):
                    break
                t = struct.unpack("<I", f.read(4))[0]
                out[key] = val(t)
    except Exception:
        return out
    return out


def gguf_moe(path):
    """(experți, experți activi) pentru modelele MoE, sau None pentru cele dense."""
    meta = gguf_meta(path)
    arch = meta.get("general.architecture", "")
    n, used = meta.get(f"{arch}.expert_count") or 0, meta.get(f"{arch}.expert_used_count") or 0
    return (n, used) if n and n > 1 else None


def gpu_free_bytes():
    """Memoria liberă pe plăcile NVIDIA (suma), din nvidia-smi; 0 dacă nu se poate citi."""
    from . import gpu
    return gpu.memory("free") or 0


def placement(path):
    """Cum se împarte modelul: ("gpu" | "moe" | "dens", text pentru starea modelului, încărcare în RAM?).

    MoE mai mare decât placa: llama.cpp (--fit) ține straturile comune + contextul pe placă și experții în RAM;
    la fiecare cuvânt lucrează doar câțiva experți, deci merge aproape ca un model mic. Citirea completă în RAM
    (--load-mode none) e mai rapidă decât mmap când experții stau pe procesor, dacă RAM-ul ajunge."""
    size, free = model_size(path), gpu_free_bytes()
    if not free or size * 1.1 < free:
        return "gpu", "", False
    avail = psutil.virtual_memory().available
    moe = gguf_moe(path)
    load_ram = size - free < avail * 0.8  # partea care rămâne pe procesor încape în RAM-ul liber
    if moe:
        return "moe", f"MoE {moe[1]}/{moe[0]} experți activi · experții în RAM", load_ram
    return "dens", "parte din straturi în RAM (mai lent)", load_ram


def start_llama_server(path, ngl, nctx, threads, numa, progress=None, port=8080):
    """Pornește llama-server cu modelul și așteaptă să fie gata. Întoarce (url, nume_model, mmproj)."""
    err = ensure_llamacpp(progress)
    if err:
        raise RuntimeError(err)
    key = "llama.cpp"
    if port == 8080 and app_manager.server_running(key):
        app_manager.stop(key)
        time.sleep(1)
    import hflab.ollama as _ollama
    SPEED["freed"] = _ollama.make_room(model_size(path), SPEED.get("free_ollama", True))
    where, SPEED["where"], load_ram = placement(path)
    draft, why = pick_draft(path, SPEED["draft"]) if port == 8080 else (None, "")
    if draft and where != "gpu":  # ajutătorul ocupă loc pe placă exact unde e nevoie de el pentru model
        draft, why = None, "modelul nu încape întreg pe placă"
    SPEED["last_draft"], SPEED["why"] = draft, why
    app_manager.LLAMA_OPTS.update(kv=SPEED["kv"], draft=draft or "", gpus=SPEED.get("gpus") or "auto",
                                  split=SPEED.get("split") or "", load="none" if load_ram else "")
    app_manager.LLAMA_OPTS.update(ctx=int(nctx or 0), ngl=int(ngl if ngl is not None else -1),
                                  threads=int(threads or 0), numa=bool(numa), port=port)
    if port == 8080:
        msg = app_manager.start(key, str(path))
        proc = app_manager.SERVERS.get(key)
    else:  # al doilea model (comparație) pe alt port
        cmd, env = app_manager.APPS[key]["start"](str(path))
        logf = open(app_manager.APPS_DIR / f"{key}-{port}.log", "w")
        proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        app_manager.SERVERS[f"{key}:{port}"] = proc
        msg = "🟢"
    app_manager.LLAMA_OPTS["port"] = 8080
    if msg.startswith("❌"):
        raise RuntimeError(msg[2:])
    url = f"http://127.0.0.1:{port}/v1"
    size = model_size(path)
    est = max(5.0, size / (_hdd.HDD_READ if on_slow_disk(path) else 1.5e9)) * 1.3
    t0 = time.time()
    while True:
        el = time.time() - t0
        if proc is not None and proc.poll() is not None:
            logname = f"{key}.log" if port == 8080 else f"{key}-{port}.log"
            tail = (app_manager.APPS_DIR / logname).read_text(errors="replace").strip().splitlines()[-6:]
            if draft and port == 8080:  # ajutătorul nu se potrivește (alt vocabular): pornim fără el
                saved = SPEED["draft"]
                SPEED["draft"] = ""
                try:
                    res = start_llama_server(path, ngl, nctx, threads, numa, progress, port)
                finally:
                    SPEED["draft"] = saved
                SPEED["why"] = f"llama.cpp a refuzat ajutătorul `{short_name(draft)}` (vocabular diferit)"
                return res
            raise RuntimeError("llama.cpp s-a oprit la încărcare:\n" + "\n".join(tail))
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                break
        except Exception:
            pass
        if el > 1800:
            raise RuntimeError("llama.cpp nu a terminat încărcarea în 30 de minute.")
        if progress:
            progress(min(0.95, 0.1 + 0.85 * el / est),
                     desc=f"Încarc în llama.cpp… {int(el)}s / ~{int(est)}s" + (" (de pe HDD)" if on_slow_disk(path) else ""))
        time.sleep(1)
    models = hf_apps.server_models(url, timeout=3) or [Path(path).name]
    return url, models[0], library.mmproj_for(str(path))


def llama_props(port=8080):
    try:
        return httpx.get(f"http://127.0.0.1:{port}/props", timeout=2).json()
    except Exception:
        return {}


def unload_model():
    _loading.reset()
    if MODEL.get("owned"):
        try:
            app_manager.stop(MODEL["owned"])
        except Exception:
            pass
    MODEL.update(kind=None, obj=None, tok=None, name=None, task=None, device=None, owned=None, vision=False,
                 path=None, ctx=None, audio=None)
    gc.collect()
    if cuda_ok():
        torch = torch_mod()
        try:  # câțiva MB de lucru ai cuBLAS stau printre bucățile modelului și țineau tot blocul ocupat pe placă
            torch._C._cuda_clearCublasWorkspaces()
        except AttributeError:
            pass
        torch.cuda.empty_cache()
    return "Niciun model încărcat."


def fast_fp16(cc):
    """Placa face calcule fp16 la viteză mare? Nu pe Maxwell și pe Pascal de tip GP10x (GTX 10xx, Quadro P*),
    unde fp16 merge de zeci de ori mai încet decât fp32. Excepție: P100 (6.0). Volta/Turing și mai noi: da."""
    major, minor = cc
    return major >= 7 or (major, minor) == (6, 0)


def pick_dtype(device, size=0):
    """bf16 pe Ampere+, fp16 pe Volta/Turing/P100, fp32 pe Pascal GP10x/Maxwell (fp16 e foarte lent acolo).

    size = mărimea modelului pe disc (de obicei fp16): dacă în fp32 nu ar încăpea pe placă, rămânem la fp16."""
    torch = torch_mod()
    if device == "cpu":
        return torch.float32
    cc = torch.cuda.get_device_capability(0)
    if cc[0] >= 8:
        return torch.bfloat16
    if fast_fp16(cc):
        return torch.float16
    vram = torch.cuda.get_device_properties(0).total_memory
    return torch.float32 if not size or size * 2 < vram * 0.85 else torch.float16


def with_dtype(fn, *args, dtype=None, **kwargs):
    """transformers nou folosește `dtype`, cel vechi `torch_dtype`."""
    try:
        return fn(*args, dtype=dtype, **kwargs)
    except TypeError:
        return fn(*args, torch_dtype=dtype, **kwargs)


def on_pick_local(name):
    if not name:
        return gr.update()
    p = MODELS_DIR / name
    return _local.detect_task(p if p.is_dir() else p.parent)


def load_model(name, task, device, n_gpu_layers, n_threads, n_ctx, engine=None, numa=False,
               progress=gr.Progress()):
    """Încarcă modelul și ține la zi bara de încărcare din Testare / Chat AI."""
    if not name:
        return "Alege un model local.", *task_visibility(None)
    from . import work
    if work.blocked():
        return f"⚠️ {work.blocked()}", *(gr.update(),) * 6
    path = MODELS_DIR / name
    _loading.begin(short_name(name), model_size(path) / (_hdd.HDD_READ if on_slow_disk(path) else 1.5e9) * 1.3)
    result = None
    try:
        result = _load_model(name, task, device, n_gpu_layers, n_threads, n_ctx, engine, numa,
                             _loading.Track(progress))
        return result
    finally:
        failed = "Încărcarea a fost întreruptă." if result is None else result[0] if not MODEL.get("kind") else ""
        _loading.end(failed.lstrip("❌ ").splitlines()[0] if failed else "")


def _load_model(name, task, device, n_gpu_layers, n_threads, n_ctx, engine, numa, progress):
    unload_model()
    path = MODELS_DIR / name
    t0 = time.time()
    try:
        if name.endswith(".gguf") and engine != ENGINES[1] and device != "cpu":
            from . import tune
            tuned = tune.active(name)
            if tuned:
                n_gpu_layers, n_ctx, n_threads, numa = (tuned[k] for k in ("ngl", "nctx", "threads", "numa"))
            kept = {k: SPEED[k] for k in ("kv", "draft")}
            try:
                SPEED.update({k: tuned[k] for k in kept} if tuned else {})
                url, mname, mm = start_llama_server(path, n_gpu_layers, n_ctx, n_threads, numa, progress)
            finally:
                kv_used = SPEED["kv"]
                SPEED.update(kept)
            props = llama_props()
            modalities = props.get("modalities") or {}
            ctx = (props.get("default_generation_settings") or {}).get("n_ctx") or props.get("n_ctx") or "?"
            MODEL["ctx"] = int(ctx) if str(ctx).isdigit() else None
            MODEL.update(kind="openai", obj={"url": url, "model": mname, "key": None}, name=short_name(name),
                         task="text-generation", owned="llama.cpp", vision=modalities.get("vision", bool(mm)),
                         audio=modalities.get("audio"),
                         device=f"llama.cpp pe placa video · context {ctx}"
                                + (" · reglat automat" if tuned else "")
                                + (f" · context {kv_used}" if kv_used != "f16" else "")
                                + (f" · ajutător {short_name(SPEED['last_draft'])}" if SPEED.get("last_draft") else "")
                                + (f" · {SPEED['where']}" if SPEED.get("where") else "")
                                + (" · NUMA" if numa else "") + (" · imagini și cadre video" if modalities.get("vision", bool(mm)) else "")
                                + (" · audio" if modalities.get("audio") else ""))
        elif name.endswith(".gguf"):
            if not llama_cpp_available():
                return "❌ llama-cpp-python nu e instalat (vezi README).", *task_visibility(None)
            from llama_cpp import Llama
            progress(0.3, desc="Încarc GGUF…")
            ngl = int(n_gpu_layers) if (device != "cpu" and llama_gpu_offload()) else 0
            ngl = 99 if ngl < 0 else ngl
            llm = Llama(model_path=str(path), n_gpu_layers=ngl, n_threads=int(n_threads) or None,
                        n_ctx=int(n_ctx) or 4096, verbose=False, numa=bool(numa))
            MODEL.update(kind="gguf", obj=llm, name=short_name(name), task="text-generation", ctx=int(n_ctx) or 4096,
                         device=f"llama.cpp · {ngl} straturi pe GPU · {int(n_threads)} thread-uri")
        else:
            import transformers
            torch = torch_mod()
            dev = "cuda" if (device in ("auto", "cuda") and cuda_ok()) else "cpu"
            dtype = pick_dtype(dev, model_size(path))
            progress(0.2, desc=f"Încarc pe {dev} ({str(dtype).replace('torch.', '')})…")
            torch.set_num_threads(int(n_threads))
            if task in IMAGE_GEN_TASKS:
                load_diffusers(path, dev, dtype)
            elif task in CHAT_TASKS:
                tok = transformers.AutoTokenizer.from_pretrained(path)
                model = with_dtype(transformers.AutoModelForCausalLM.from_pretrained, path, dtype=dtype,
                                   device_map="auto" if dev == "cuda" else "cpu")
                model.eval()
                MODEL.update(kind="hf-chat", obj=model, tok=tok,
                             ctx=min(int(getattr(model.config, "max_position_embeddings", 0) or 4096), 32768))
            else:
                kw = {"device_map": "auto"} if dev == "cuda" else {"device": "cpu"}
                pipe = with_dtype(transformers.pipeline, task, model=str(path), dtype=dtype, **kw)
                MODEL.update(kind="hf-pipe", obj=pipe)
            MODEL.update(name=short_name(name), task=task,
                         device=f"{dev} · {str(dtype).replace('torch.', '')}{MODEL.pop('extra', '')}")
        MODEL["path"] = str(path)
        from . import usage
        usage.mark(path)
        if MODEL.get("owned") and SPEED.get("why"):
            MODEL["device"] += f" · ⚠️ fără ajutător: {SPEED['why']}"
        if MODEL.get("owned") and SPEED.get("freed"):
            MODEL["device"] += f" · 🦙 {SPEED['freed']}"
            SPEED["freed"] = ""
        msg = f"✅ **{MODEL['name']}** încărcat în {time.time() - t0:.1f}s · {MODEL['device']}"
        if cuda_ok() and MODEL["kind"] in ("hf-chat", "hf-pipe", "diffusers"):
            msg += f" · VRAM folosit: {human(torch_mod().cuda.memory_allocated())}"
        msg += f" · RAM proces: {human(psutil.Process().memory_info().rss)}"
        return msg, *task_visibility(MODEL["task"])
    except Exception as e:
        unload_model()
        hint = ""
        if name.endswith(".gguf") and "Failed to load model" in str(e) and engine == ENGINES[1]:
            hint = ("\n\nℹ️ Probabil arhitectura e prea nouă pentru motorul încorporat. "
                    f"Alege motorul **{ENGINES[0]}** și încarcă din nou.")
        return f"❌ {friendly_error(e)}{hint}", *task_visibility(None)


def load_diffusers(path, dev, dtype):
    if not (path / "model_index.json").exists():
        raise RuntimeError("Modelul nu e în format diffusers (lipsește model_index.json). "
                           "Caută variante cu tag-ul „diffusers” (ex. stabilityai/sd-turbo).")
    import diffusers
    torch = torch_mod()
    variant = None
    meta = path / META_FILE
    if meta.exists():
        variant = json.loads(meta.read_text()).get("variant")
    cls = json.loads((path / "model_index.json").read_text()).get("_class_name", "")
    try:
        pipe = diffusers.AutoPipelineForText2Image.from_pretrained(path, torch_dtype=dtype, variant=variant)
    except Exception:  # pipeline-uri pe care AutoPipeline nu le știe
        pipe = diffusers.DiffusionPipeline.from_pretrained(path, torch_dtype=dtype, variant=variant)
    extra = ""
    if dev == "cuda":
        total = torch.cuda.mem_get_info()[1]
        weights = sum(p.stat().st_size for p in path.rglob("*.safetensors")) or 1
        if weights * 1.3 > total:  # nu încape tot în VRAM → mută pe rând componentele pe GPU
            pipe.enable_model_cpu_offload()
            extra = " · offload CPU↔GPU"
        else:
            pipe.to("cuda")
    pipe.set_progress_bar_config(disable=True)
    name = path.name.lower()
    fast = any(k in name for k in ("turbo", "lightning", "schnell", "lcm", "hyper"))
    MODEL.update(kind="diffusers", obj=pipe, extra=f" · {cls}{extra}", fast=fast)


def generate_image(prompt, negative, steps, guidance, width, height, seed, count, progress=gr.Progress()):
    if MODEL["kind"] != "diffusers":
        return None, "Încarcă întâi un model de generare imagini (task text-to-image)."
    if not (prompt or "").strip():
        return None, "Scrie un prompt."
    torch = torch_mod()
    pipe = MODEL["obj"]
    seed = int(seed) if int(seed) >= 0 else int(time.time()) % 2**31
    gen_dev = "cuda" if cuda_ok() and "cuda" in MODEL["device"] else "cpu"
    generator = torch.Generator(gen_dev).manual_seed(seed)
    steps = int(steps)
    kw = dict(prompt=prompt, num_inference_steps=steps, guidance_scale=float(guidance),
              width=int(width) // 8 * 8, height=int(height) // 8 * 8, num_images_per_prompt=int(count),
              generator=generator)
    if negative and negative.strip() and float(guidance) > 1:
        kw["negative_prompt"] = negative

    def cb(p, i, t, k):
        progress((i + 1) / steps, desc=f"pas {i + 1}/{steps}")
        return k
    if cuda_ok():
        torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    try:
        try:
            images = pipe(**kw, callback_on_step_end=cb).images
        except TypeError:
            images = pipe(**kw).images
    except Exception as e:
        return None, f"❌ {friendly_error(e)}"
    el = time.time() - t0
    stats = (f"**{len(images)} imagine(i)** {kw['width']}×{kw['height']} în {el:.1f}s · "
             f"{el / len(images):.2f}s/imagine · {steps * len(images) / el:.2f} pași/s · seed {seed}")
    if cuda_ok():
        stats += f" · VRAM max: {human(torch.cuda.max_memory_allocated())}"
    stats += f" · {MODEL['device']}"
    out_dir = BASE / "outputs"
    out_dir.mkdir(exist_ok=True)
    for i, im in enumerate(images):
        im.save(out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{seed}-{i}.png")
    return images, stats + " · salvate în `outputs/`"


def image_defaults():
    if MODEL.get("fast"):
        return 1, 0.0, "Model rapid (turbo/lightning/schnell): 1–4 pași, guidance 0."
    return 25, 7.0, "Model standard: 20–30 pași, guidance 5–8."


def task_visibility(task):
    is_chat = task is None or task in CHAT_TASKS
    kind = GENERIC_TASKS.get(task)
    return (gr.update(visible=is_chat), gr.update(visible=kind is not None),
            gr.update(visible=kind == "text"), gr.update(visible=kind == "image"),
            gr.update(visible=kind == "audio"), gr.update(visible=task in IMAGE_GEN_TASKS))


# ----------------------------------------------------------------------------- generare (chat)
def stream_generate(messages, max_new, temperature, top_p, info=None, model=None):
    """Generator: (text_acumulat, nr_tokeni, timp_primul_token). Comun pentru chat și benchmark.
    `info["finish"]` = „length” dacă s-a oprit la limita de tokeni.
    `info["reasoning"]` primește „gândirea” modelelor care raționează; `model` = alt MODEL (comparație)."""
    M = model or MODEL
    t0 = time.time()
    ttft = None
    info = info if info is not None else {}
    info.setdefault("reasoning", "")
    info["finish"] = None
    if M["kind"] == "openai":
        text, n, usage_n = "", 0, None
        srv = M["obj"]
        for delta, usage, think in hf_apps.stream_chat(srv["url"], srv["model"], messages, max_new, temperature,
                                                       top_p, srv.get("key"), info.get("body"), info):
            if usage and usage.get("completion_tokens") is not None:
                usage_n = usage["completion_tokens"]
                info["completion_tokens"] = usage_n
            if think:
                if ttft is None:
                    ttft = time.time() - t0
                info["reasoning"] += think
                n += 1
                yield text, n, ttft
            if delta:
                if ttft is None:
                    ttft = time.time() - t0
                text += delta
                n += 1
                yield text, n, ttft
        yield text, usage_n or n, ttft
        return

    if M["kind"] == "gguf":
        text, n = "", 0
        for chunk in M["obj"].create_chat_completion(messages=messages, max_tokens=int(max_new),
                                                          temperature=float(temperature), top_p=float(top_p),
                                                          stream=True):
            delta = chunk["choices"][0]["delta"].get("content")
            info["finish"] = chunk["choices"][0].get("finish_reason") or info["finish"]
            if delta:
                if ttft is None:
                    ttft = time.time() - t0
                text += delta
                n += 1
                yield text, n, ttft
        return

    from transformers import TextIteratorStreamer, StoppingCriteriaList
    tok, model = M["tok"], M["obj"]
    if getattr(tok, "chat_template", None):
        inputs = tok.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt", return_dict=True,
                                         **(info.get("body") or {}).get("chat_template_kwargs", {}))
    else:  # model de bază fără chat template
        prompt = "\n".join(m["content"] for m in messages) + "\n"
        inputs = tok(prompt, return_tensors="pt")
    inputs = {k: v.to(model.device) for k, v in inputs.items()}
    in_len = inputs["input_ids"].shape[1]
    streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
    gen_kw = dict(**inputs, streamer=streamer, max_new_tokens=int(max_new),
                  pad_token_id=tok.pad_token_id or tok.eos_token_id)
    if temperature > 0:
        gen_kw.update(do_sample=True, temperature=float(temperature), top_p=float(top_p))
    else:
        gen_kw.update(do_sample=False)
    holder = {}
    cancelled = threading.Event()
    gen_kw["stopping_criteria"] = StoppingCriteriaList([lambda *args, **kw: cancelled.is_set()])

    def run():
        try:
            # Inference mode is thread-local. Don't keep the GPU result alive in the UI.
            with torch_mod().inference_mode():
                holder["count"] = int(model.generate(**gen_kw).shape[1] - in_len)
        except Exception as e:  # noqa
            holder["err"] = e
            streamer.end()

    th = threading.Thread(target=run)
    th.start()
    text = ""
    try:
        for piece in streamer:
            if piece and ttft is None:
                ttft = time.time() - t0
            text += piece
            yield text, None, ttft
    finally:
        cancelled.set()
        th.join()
    if "err" in holder:
        raise holder["err"]
    made = holder["count"]
    info["finish"] = "length" if made >= int(max_new) else "stop"
    yield text, made, ttft


def stats_line(n, ttft, elapsed):
    if not n:
        return f"{elapsed:.1f}s"
    gen_time = max(elapsed - (ttft or 0), 1e-6)
    return (f"**{n} tokeni** în {elapsed:.1f}s · primul token: {ttft or 0:.2f}s · "
            f"viteză: **{n / gen_time:.1f} tok/s** · {MODEL['device']}")
