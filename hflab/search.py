"""Căutare pe Hugging Face, formate și planul de descărcare."""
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


# ----------------------------------------------------------------------------- căutare
def on_category(cat):
    spec = CATEGORIES.get(cat, {})
    if spec.get("diffusers"):
        return gr.update(value=spec["task"]), (
            "ℹ️ În 🧪 Testare se pot rula modelele în format **diffusers** (bifa „doar diffusers” e pusă). "
            "Pentru început: `stabilityai/sd-turbo` (~2.6 GB, o imagine în 1 pas) sau `segmind/tiny-sd`."), True
    note = ("ℹ️ Modelele din această categorie nu se pot încă testa direct în tab-ul 🧪 Testare; "
            "le poți descărca și folosi în aplicațiile din secțiunea „🔌 Folosește în aplicații”."
            if spec.get("external") else "")
    return gr.update(value=spec.get("task", "(oricare)")), note, False


FORMAT_FILTERS = [("Orice format", ""), ("GGUF (llama.cpp, Ollama, LM Studio)", "gguf"),
                  ("safetensors (Transformers)", "safetensors"), ("MLX (doar Mac)", "mlx"), ("ONNX", "onnx"),
                  ("Doar ce poate rula HF Lab", "runnable"), ("Ascunde formatele proprii (.strata etc.)", "nocustom")]
RUN_FORMATS = {"gguf", "safetensors", "pytorch"}


def format_ok(fmts, code):
    """Filtrele care nu se pot face pe server: după formatele reale ale fișierelor."""
    if code == "runnable":
        return bool(set(fmts) & RUN_FORMATS)
    if code == "nocustom":
        return not [f for f in fmts if f not in KNOWN_EXT.values()]
    return True


def search_models(query, task, fmt, limit, app="", cat=None, diffusers_only=False, size=""):
    try:
        spec = CATEGORIES.get(cat) or {}
        query = (query or "").strip()
        kwargs = dict(search=query or spec.get("search") or None, sort="downloads", limit=int(limit))
        tags = []
        if spec.get("tag") and (query or not spec.get("search")):
            tags.append(spec["tag"])
        if task and task != "(oricare)":
            kwargs["pipeline_tag"] = task
        if fmt is True:  # compatibilitate: vechea bifă „doar GGUF”
            fmt = "gguf"
        if fmt in ("gguf", "safetensors", "mlx", "onnx"):
            tags.append(fmt)
        if diffusers_only:
            tags.append("diffusers")
        if tags:
            kwargs["filter"] = tags
        if app == "strata":  # Hugging Face nu cunoaște încă Strata ca aplicație: căutăm la autorul modelelor
            kwargs["author"] = "strata-engine"
        elif app:
            kwargs["apps"] = app
        bounds = size_bounds(size)
        post = fmt in ("runnable", "nocustom")
        if not bounds and not post:
            rows = [r for r, _, _ in enrich_rows(list(api().list_models(**kwargs)))]
            return rows, f"{len(rows)} rezultate. Pentru alte variante, deschide Detalii."
        bounds = bounds or (0, float("inf"))
        # cu filtru de mărime: verificăm candidații pe loturi până strângem destule rezultate
        from itertools import islice
        target = int(limit)
        kwargs["limit"] = 400
        it = iter(api().list_models(**kwargs))
        rows, scanned = [], 0
        while len(rows) < target:
            batch = list(islice(it, 48))
            if not batch:
                break
            scanned += len(batch)
            rows += [r for r, b, f in enrich_rows(batch)
                     if b is not None and bounds[0] <= b <= bounds[1] and format_ok(f, fmt)]
        rows = rows[:target]
        return rows, (f"{len(rows)} rezultate cu filtrele alese (din {scanned} modele verificate). "
                      "Pentru alte variante, deschide Detalii.")
    except Exception as e:
        return [], f"❌ {friendly_error(e)}"


def on_select_row(evt: gr.SelectData, table):
    try:
        row = evt.index[0]
        repo = table.iloc[row, 0] if hasattr(table, "iloc") else table[row][0]
        return repo
    except Exception:
        return gr.update()


INFO_CACHE = {}


def apps_for_pick(repo_id, picked):
    info = INFO_CACHE.get((repo_id or "").strip())
    if not info:
        return gr.update()
    return hf_apps.apps_markdown(info, picked[0] if picked else None)


def send_to_app(repo_id, picked, app_key):
    """Trimite modelul direct într-o aplicație instalată (ollama pull / docker model pull)."""
    repo_id = (repo_id or "").strip()
    a = hf_apps.APPS.get(app_key)
    if not repo_id or not a or not a.get("pull"):
        yield "Alege un model GGUF și o aplicație."
        return
    if not hf_apps.installed_status().get(app_key):
        yield f"❌ {a['label']} nu e instalat pe acest calculator ({a['docs']})."
        return
    q = hf_apps.quant_tag(picked[0] if picked else None)
    cmd = a["pull"](repo_id, q)
    yield f"⏳ `{' '.join(cmd)}` …"
    import subprocess
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        last = ""
        for line in proc.stdout:
            line = line.strip().split("\r")[-1]
            if line:
                last = line
                yield f"⏳ `{' '.join(cmd)}`\n\n{last}"
        proc.wait()
        if proc.returncode == 0:
            if app_key == "ollama":
                from . import ollama
                ollama.set_context()
            yield f"✅ Modelul e acum în {a['label']}: `hf.co/{repo_id}:{q}`. Îl testezi din tabul Interfețe."
        else:
            hint = " Pornește întâi serverul: `ollama serve`." if app_key == "ollama" and "connect" in last.lower() else ""
            yield f"❌ {a['label']} a răspuns: {last}{hint}"
    except Exception as e:
        yield f"❌ {friendly_error(e)}"


def repo_details(repo_id):
    repo_id = (repo_id or "").strip()
    if not repo_id:
        return "Introdu un repo (ex. `Qwen/Qwen2.5-0.5B-Instruct`).", gr.update(choices=[], value=[]), ""
    try:
        info = api().model_info(repo_id, files_metadata=True)
        files = [(s.rfilename, s.size or 0) for s in (info.siblings or [])]
        total = sum(sz for _, sz in files)
        ggufs = [f for f, _ in files if f.endswith(".gguf")]
        weights = sum(sz for f, sz in files if f.endswith((".safetensors", ".bin", ".gguf", ".pt", ".pth")))
        gated = getattr(info, "gated", False)
        lines = [
            f"### {repo_id}",
            f"- Task: **{info.pipeline_tag or '?'}** · librărie / format: {library_label(info)}{format_note(info)} · descărcări: {info.downloads or 0:,}",
            f"- Mărime totală repo: {human(total)} · **de descărcat: {human(estimate_download(info)[0])}** "
            f"{('(' + estimate_download(info)[1] + ')') if estimate_download(info)[1] else ''}",
            f"- Adăugat pe Hugging Face: {info.created_at.strftime('%Y-%m-%d') if info.created_at else '?'} · "
            f"ultima modificare: {info.last_modified.strftime('%Y-%m-%d') if info.last_modified else '?'}",
            f"- Gated: {'da — necesită acceptarea licenței + token' if gated else 'nu'}",
        ]
        if ggufs:
            lines.append(f"- Repo GGUF cu {len(ggufs)} fișiere: **alege doar cuantizarea dorită** (ex. Q4_K_M) în lista de mai jos.")
        lines.append("\n| fișier | mărime |\n|---|---|")
        for f, sz in sorted(files, key=lambda x: -x[1])[:40]:
            lines.append(f"| `{f}` | {human(sz)} |")
        if len(files) > 40:
            lines.append(f"| … încă {len(files) - 40} fișiere | |")
        choice_labels = [f for f in ggufs]
        default = default_gguf({name: size for name, size in files})
        INFO_CACHE[repo_id] = info
        return "\n".join(lines), gr.update(choices=choice_labels, value=default), hf_apps.apps_markdown(info, default[0] if default else None)
    except Exception as e:
        return f"❌ {friendly_error(e)}", gr.update(choices=[], value=[]), ""


def diffusers_file_plan(repo_id, siblings):
    """Alege doar fișierele necesare unui pipeline diffusers (fără checkpoint-uri duplicate).
    Returnează (lista_fișiere, variant)."""
    names = [s.rfilename for s in siblings]
    idx = json.loads(Path(hf_hub_download(repo_id, "model_index.json", token=STATE["token"])).read_text())
    folders = [k for k, v in idx.items() if isinstance(v, list) and v and v[0]]
    return choose_diffusers_files(names, folders)


def choose_diffusers_files(names, folders):
    keep, used_fp16 = ["model_index.json"], False
    for folder in folders:
        inside = [n for n in names if n.startswith(folder + "/") and n.count("/") == 1]
        weights = [n for n in inside if n.endswith((".safetensors", ".bin"))]
        keep += [n for n in inside if n not in weights and not n.endswith(SKIP_EXT)]  # config-uri, tokenizer
        is_fp16 = lambda n: ".fp16." in n or ".fp16-" in n
        is_plain = lambda n: not re.search(r"\.(fp16|fp32|bf16|ema|non_ema)[.-]", n)
        for group in ([n for n in weights if n.endswith(".safetensors") and is_fp16(n)],
                      [n for n in weights if n.endswith(".safetensors") and is_plain(n)],
                      [n for n in weights if n.endswith(".bin") and is_fp16(n)],
                      [n for n in weights if n.endswith(".bin") and is_plain(n)]):
            if group:
                keep += group
                used_fp16 |= is_fp16(group[0])
                break
    return keep, ("fp16" if used_fp16 else None)


SKIP_DIRS = ("onnx/", "openvino/", "coreml/", "original/", "flax/", "tf/")
SKIP_EXT = (".gguf", ".onnx", ".onnx_data", ".msgpack", ".h5", ".ot", ".tflite")


def default_gguf(sizes):
    """Nu confunda proiectorul vizual sau modelul auxiliar cu ponderile principale."""
    options = [name for name in sizes if name.endswith(".gguf") and "mmproj" not in name.lower()
               and not re.search(r"(?i)(?:^|[/_.-])(?:mtp|dflash|draft)(?:[/_.-]|$)", name)]
    if not options:
        return []
    ordered = sorted(options, key=lambda g: (sizes[g], g))
    preferred = next((g for g in options if "q4_k_m" in g.lower()), None)
    if not preferred:
        preferred = next((g for g in ordered if "q4" in g.lower()), ordered[len(ordered) // 2])
    return [preferred]


def download_plan(info, gguf_files=None):
    """Ce fișiere se descarcă efectiv. Returnează (fișiere, variant, notă)."""
    sizes = {s.rfilename: (s.size or 0) for s in (info.siblings or [])}
    names = list(sizes)
    if "model_index.json" in sizes:  # diffusers
        files, variant = diffusers_file_plan(info.id, info.siblings)
        return files, variant, "diffusers" + (" fp16" if variant else "")
    ggufs = [n for n in names if n.endswith(".gguf") and "mmproj" not in n.lower()]
    if ggufs:
        picks = list(gguf_files or default_gguf(sizes))
        if not picks:
            raise ValueError("Repo fără model GGUF principal. Alege manual fișierele din Detalii.")
        files = []
        for pick in picks:
            if pick not in names or not pick.endswith(".gguf"):
                raise ValueError("Selecția nu aparține modelului curent. Redeschide Detalii.")
            shard = library.SHARD.search(pick)
            if shard:
                files.extend(g for g in ggufs if library.SHARD.search(g)
                             and library.SHARD.sub("", g) == library.SHARD.sub("", pick))
            else:
                files.append(pick)
        small = [n for n in names if not n.endswith(SKIP_EXT) and sizes[n] < 5 * 1024 ** 2 and "/" not in n]
        return sorted(set(files)) + small, None, "GGUF " + ", ".join(hf_apps.quant_tag(p) for p in picks)
    files = [n for n in names if not n.startswith(SKIP_DIRS) and not n.endswith(SKIP_EXT)]
    if any(n.endswith(".safetensors") for n in files):
        files = [n for n in files if not re.search(r"(pytorch_model|diffusion_pytorch_model).*\.bin$", n)]
    return files, None, ""


def estimate_download(info, gguf_file=None):
    """Cât se descarcă efectiv (aceeași logică ca la Descarcă). Returnează (bytes, notă)."""
    sizes = {s.rfilename: (s.size or 0) for s in (info.siblings or [])}
    files, _, note = download_plan(info, [gguf_file] if gguf_file else None)
    return sum(sizes.get(f, 0) for f in files), note


KNOWN_EXT = {".gguf": "gguf", ".safetensors": "safetensors", ".bin": "pytorch", ".pt": "pytorch", ".pth": "pytorch",
             ".onnx": "onnx", ".mlmodel": "coreml", ".mlpackage": "coreml", ".tflite": "tflite", ".h5": "keras",
             ".msgpack": "flax", ".ckpt": "ckpt", ".nemo": "nemo", ".engine": "tensorrt"}
SMALL_EXT = {".json", ".md", ".txt", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".jinja", ".model", ".py", ".yaml",
             ".yml", ".gitattributes", ".tiktoken", ""}


def file_formats(info):
    """Formatele fișierelor de greutăți din repo, după extensie (inclusiv formate proprii, ex. .strata)."""
    sizes = {}
    for sb in info.siblings or []:
        ext = Path(sb.rfilename).suffix.lower()
        if ext in SMALL_EXT:
            continue
        fmt = KNOWN_EXT.get(ext, ext.lstrip("."))
        sizes[fmt] = sizes.get(fmt, 0) + (sb.size or 0)
    # formatele cu greutăți mari primele; ignorăm fișierele mici (< 50 MB în total pe format)
    return [f for f, b in sorted(sizes.items(), key=lambda x: -x[1]) if b == 0 or b > 50e6]


RUNNABLE = {"gguf", "safetensors", "pytorch", "transformers", "diffusers", "sentence-transformers", "?"}


def format_note(info):
    other = [f for f in file_formats(info) if f not in RUNNABLE and f not in KNOWN_EXT.values()]
    if not other:
        return ""
    fmts = ", ".join(f"`.{f}`" for f in other)
    if "gguf" in file_formats(info):
        return f" (⚠️ {fmts} cere programul propriu al autorului; HF Lab descarcă și rulează doar fișierele GGUF)"
    return f" (⚠️ {fmts} cere programul propriu al autorului; HF Lab nu-l poate rula)"


def library_label(info):
    """Librăria declarată + formatele reale ale fișierelor, ex. „transformers · gguf” sau „strata + gguf”."""
    fmts = [f for f in file_formats(info) if f not in ("safetensors", "pytorch")
            or not info.library_name]
    lib = info.library_name or ""
    extra = [f for f in fmts if f != lib]
    if not lib:
        return " + ".join(extra[:3]) or "?"
    return lib + (" · " + " + ".join(extra[:2]) if extra else "")


def enrich_rows(models):
    """Adaugă data și mărimea de descărcat (cereri în paralel)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(m):
        b, lib, fmts = None, m.library_name or "", []
        try:
            info = api().model_info(m.id, files_metadata=True)
            b, note = estimate_download(info)
            size = human(b) + (f" ({note})" if note else "")
            lib = library_label(info)
            fmts = file_formats(info)
        except Exception:
            size = "?"
        date = m.created_at.strftime("%Y-%m-%d") if getattr(m, "created_at", None) else ""
        return [m.id, m.pipeline_tag or "", lib, date, size, m.downloads or 0, m.likes or 0], b, fmts
    with ThreadPoolExecutor(16) as ex:
        return list(ex.map(one, models))


GB = 1024 ** 3


def size_filter_choices():
    ch = [("Orice mărime", "")]
    if cuda_ok():
        vram = torch_mod().cuda.get_device_properties(0).total_memory
        ch.append((f"Încape în placa video ({vram / GB:.0f} GB)", "vram"))
    ch.append((f"Încape în RAM ({psutil.virtual_memory().total / GB:.0f} GB)", "ram"))
    ch += [("< 1 GB", "0-1"), ("1–4 GB", "1-4"), ("4–8 GB", "4-8"), ("8–16 GB", "8-16"),
           ("16–32 GB", "16-32"), ("32–64 GB", "32-64"), ("> 64 GB", "64-")]
    return ch


def size_bounds(code):
    """→ (min_bytes, max_bytes) sau None. Las loc pentru context/activări: 85% din VRAM, 70% din RAM."""
    if not code:
        return None
    if code == "vram":
        return 0, torch_mod().cuda.get_device_properties(0).total_memory * 0.85
    if code == "ram":
        return 0, psutil.virtual_memory().total * 0.7
    lo, hi = code.split("-")
    return float(lo) * GB, (float(hi) * GB if hi else float("inf"))
