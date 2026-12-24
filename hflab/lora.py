"""Antrenare LoRA: alegi un model de bază (Transformers) și datele (din Dialog AI sau fișiere proprii),
antrenezi un adaptor mic, apoi îl „topești” în model și (opțional) îl transformi în GGUF pentru llama.cpp."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import gradio as gr

from hflab.core import BASE, MODELS_DIR, human
import hflab.dialog as _dialog

JOBS_DIR = BASE / "antrenari"
DATA_DIR = _dialog.DATA_DIR
UPLOAD_DIR = DATA_DIR / "incarcate"
LLAMA_TAG = "b13554"  # aceeași versiune ca llama-server din aplicație
JOB = {"proc": None, "dir": None}

PRESETS = {  # (rank, rată de învățare, epoci) — cât de mult „schimbă” modelul
    "Ușor (păstrează stilul modelului)": (8, 1e-4, 2),
    "Normal": (16, 2e-4, 3),
    "Puternic (învață mult, risc de a uita)": (32, 3e-4, 5),
}


def _app_dir():
    import app_manager
    return app_manager.APPS_DIR / "llama.cpp" / "convert"


# ----------------------------------------------------------------------------- modele și date
def _is_trainable(d):
    if not (d / "config.json").exists() or not list(d.glob("*.safetensors")):
        return False
    try:
        cfg = json.loads((d / "config.json").read_text())
        tk = json.loads((d / "tokenizer_config.json").read_text()) if (d / "tokenizer_config.json").exists() else {}
    except ValueError:
        return False
    arch = " ".join(cfg.get("architectures") or [])
    return "CausalLM" in arch and ("chat_template" in tk or (d / "chat_template.jinja").exists())


def model_params(d):
    """Număr aproximativ de parametri, din mărimea fișierelor și tipul lor."""
    size = sum(p.stat().st_size for p in Path(d).glob("*.safetensors"))
    try:
        dt = json.loads((Path(d) / "config.json").read_text()).get("torch_dtype", "bfloat16")
    except ValueError:
        dt = "bfloat16"
    return size / (4 if dt == "float32" else 2)


def base_choices():
    out = []
    for d in sorted(MODELS_DIR.iterdir()):
        if d.is_dir() and _is_trainable(d):
            tag = " · antrenat de tine" if (d / "HFLAB_LORA.json").exists() else ""
            out.append((f"{d.name.replace('__', '/')} · {model_params(d) / 1e9:.1f}B{tag}", str(d)))
    return out


def data_choices():
    if not DATA_DIR.exists():
        return []
    files = sorted(DATA_DIR.glob("*.jsonl")) + sorted(UPLOAD_DIR.glob("*.jsonl") if UPLOAD_DIR.exists() else [])
    return [(f"{f.relative_to(DATA_DIR)} · {count(f)} exemple", str(f)) for f in files]


CLEAN_FILE = "pregatite_din_dialog.jsonl"
_MARKERS = re.compile(r"\[GATA\]|^[ \t]*\**[ \t]*(?:CAUT[ĂA]|SEARCH)[ \t]*\**[ \t]*:.*$", re.I | re.M)


def clean_data(files, min_chars=20):
    """Curăță exemplele înainte de antrenare: scoate duplicatele, răspunsurile prea scurte și marcajele
    de control ([GATA], CAUTĂ:). Scrie date_antrenare/pregatite_din_dialog.jsonl. Întoarce (cale, raport)."""
    seen, out = set(), []
    stats = {"total": 0, "scurte": 0, "duplicate": 0, "invalide": 0}
    for f in files or []:
        for line in Path(f).read_text().splitlines():
            if not line.strip():
                continue
            stats["total"] += 1
            try:
                ex = json.loads(line)
                msgs = [dict(m) for m in ex["messages"]]
                if (not msgs or msgs[-1].get("role") != "assistant" or
                        any(not isinstance(m.get("content"), str) or not m.get("role") for m in msgs)):
                    raise ValueError("Mesaje invalide")
            except (ValueError, KeyError, TypeError):
                stats["invalide"] += 1
                continue
            ans = re.sub(r"\n{3,}", "\n\n", _MARKERS.sub("", msgs[-1].get("content") or "")).strip()
            if len(ans) < min_chars:
                stats["scurte"] += 1
                continue
            msgs[-1]["content"] = ans
            ask = next((m.get("content") or "" for m in reversed(msgs[:-1]) if m["role"] == "user"), "")
            key = (re.sub(r"\W+", " ", ask.lower()).strip()[-300:], re.sub(r"\W+", " ", ans.lower()).strip())
            if key in seen:
                stats["duplicate"] += 1
                continue
            seen.add(key)
            out.append({**ex, "messages": msgs})
    dest = DATA_DIR / CLEAN_FILE
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in out))
    gone = [f"{stats[k]} {k}" for k in ("duplicate", "scurte", "invalide") if stats[k]]
    rep = (f"🧹 **{len(out)} exemple** pregătite din {stats['total']}"
           + (f" (am scos: {', '.join(gone)})" if gone else " (nimic de scos)") + f" → `date_antrenare/{CLEAN_FILE}`")
    return str(dest), rep


def count(f):
    try:
        return sum(1 for line in Path(f).read_text().splitlines() if line.strip())
    except OSError:
        return 0


def import_file(path):
    """Fișier propriu: JSONL cu „messages”, sau CSV/TXT cu întrebare/răspuns (separate prin tab sau „|||”)."""
    if not path:
        raise gr.Error("Alege un fișier.", print_exception=False)
    src = Path(path)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    out, bad = [], 0
    text = src.read_text(errors="replace")
    if src.suffix.lower() in (".jsonl", ".json"):
        rows = [text] if src.suffix.lower() == ".json" else text.splitlines()
        for line in rows:
            if not line.strip():
                continue
            try:
                ex = json.loads(line)
            except ValueError:
                bad += 1
                continue
            for e in ex if isinstance(ex, list) else [ex]:
                if isinstance(e, dict) and e.get("messages"):
                    out.append({"messages": e["messages"]})
                elif isinstance(e, dict) and (e.get("instruction") or e.get("prompt")) and (e.get("output") or e.get("response")):
                    q = (e.get("instruction") or e.get("prompt")) + (f"\n\n{e['input']}" if e.get("input") else "")
                    out.append({"messages": [{"role": "user", "content": q},
                                             {"role": "assistant", "content": e.get("output") or e.get("response")}]})
                else:
                    bad += 1
    else:
        for line in text.splitlines():
            parts = re.split(r"\t|\|\|\|", line, maxsplit=1)
            if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                out.append({"messages": [{"role": "user", "content": parts[0].strip()},
                                         {"role": "assistant", "content": parts[1].strip()}]})
            elif line.strip():
                bad += 1
    if not out:
        raise gr.Error("Nu am găsit exemple. Format: JSONL cu „messages”, sau rânduri „întrebare<TAB>răspuns”.",
                       print_exception=False)
    dest = UPLOAD_DIR / (re.sub(r"[^\w.-]+", "_", src.stem) + ".jsonl")
    dest.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in out))
    return f"✅ {len(out)} exemple salvate în `{dest.relative_to(DATA_DIR.parent)}`" + (f" · {bad} rânduri ignorate" if bad else "")


def preview(files):
    files = files or []
    if not files:
        return "Alege datele de antrenare."
    n, chars, sample, answers = 0, 0, None, set()
    for f in files:
        for line in Path(f).read_text().splitlines():
            try:
                m = json.loads(line)["messages"]
            except (ValueError, KeyError):
                continue
            n += 1
            chars += sum(len(x.get("content") or "") for x in m)
            sample = sample or m
            answers.add((m[-1].get("content") or "").strip().lower()[:200])
    if not n:
        return "Fișierele alese nu au exemple."
    tip = ("⚠️ Foarte puține exemple: modelul aproape că nu se va schimba. Strânge măcar 50–100 (👍 în Dialog AI)."
           if n < 20 else "Bun pentru o primă încercare." if n < 200 else "Set bun.")
    if len(answers) < max(3, n // 4):
        tip += (f" ⚠️ Doar {len(answers)} răspunsuri diferite: modelul le va repeta și unde nu trebuie. "
                "Amestecă exemple variate (și câteva obișnuite), sau alege „Ușor”.")
    last = sample[-1]["content"].replace("\n", " ")
    return (f"**{n} exemple** · ~{chars // max(n, 1) // 3} tokeni pe exemplu · {tip}\n\n"
            f"Exemplu de răspuns învățat: _{last[:220]}{'…' if len(last) > 220 else ''}_")


def estimate(base, max_len, batch, engine="peft"):
    """Memorie estimată pe placă (GB) și dacă încape."""
    if not base:
        return ""
    import torch
    p = model_params(base)
    cc = torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (0, 0)
    bytes_w = 2 if cc[0] >= 8 else 4
    q4 = engine == "unsloth"
    need = need_gb(p / 1e9, bytes_w, q4, max_len, batch)
    free = 0
    if torch.cuda.is_available():
        free = torch.cuda.mem_get_info()[0] / 2**30
    where = (f"încape pe placa video ({free:.1f} GB liberi)" if need < free * 0.92 else
             f"**nu încape** acum pe placă ({free:.1f} GB liberi): eliberează memoria sau alege un model mai mic")
    kind = "Unsloth, 4 biți" if q4 else "bf16" if bytes_w == 2 else "fp32 (placa nu are bf16 rapid)"
    return f"Model de ≈{p / 1e9:.1f}B · {kind} · necesar estimat **≈{need:.1f} GB** · {where}"


# ----------------------------------------------------------------------------- antrenarea
def running():
    p = JOB["proc"]
    return bool(p and p.poll() is None)


def start(base, files, name, preset, epochs, max_len, batch, accum, free_ollama, general=True, engine="peft"):
    if running():
        raise gr.Error("O antrenare rulează deja.", print_exception=False)
    if not base:
        raise gr.Error("Alege modelul de bază.", print_exception=False)
    if not files:
        raise gr.Error("Alege datele de antrenare.", print_exception=False)
    name = re.sub(r"[^\w-]+", "-", (name or "").strip()).strip("-")[:40] or time.strftime("lora-%m%d-%H%M")
    rank, lr, _ = PRESETS.get(preset, PRESETS["Normal"])
    job = JOBS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    cfg = {"base": base, "data": list(files), "name": name, "rank": rank, "lr": lr, "epochs": float(epochs),
           "max_len": int(max_len), "batch": int(batch), "accum": int(accum), "preset": preset,
           "examples": sum(count(f) for f in files), "created": time.strftime("%Y-%m-%d %H:%M"),
           "general": bool(general), "engine": engine if engine == "unsloth" else "peft"}
    py = sys.executable
    if cfg["engine"] == "unsloth":
        py = unsloth_python()
        if not py:
            raise gr.Error("Unsloth nu e instalat: apasă „Instalează Unsloth” sau alege motorul Standard.",
                           print_exception=False)
    job.mkdir(parents=True)
    (job / "job.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
    freed = ""
    if free_ollama:
        import hflab.ollama as _ollama
        done = _ollama.unload()
        freed = f" · am eliberat din Ollama: {', '.join(done)}" if done else ""
    log = open(job / "consola.log", "w")
    # ca script (nu modul): mediul Unsloth nu are restul aplicației, iar lora_train nu are nevoie de el
    JOB["proc"] = subprocess.Popen([str(py), "-I", "-u", str(BASE / "hflab" / "lora_train.py"), str(job)],
                                   cwd=str(job),
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                   env=dict(os.environ, PYTHONUNBUFFERED="1", TOKENIZERS_PARALLELISM="false"))
    JOB["dir"] = job
    return f"🚀 Antrenarea „{name}” a pornit{freed}.", gr.update(choices=job_choices(), value=str(job))


def stop():
    p = JOB["proc"]
    if not running():
        return "Nu rulează nicio antrenare."
    p.send_signal(signal.SIGTERM)  # se oprește după pasul curent și salvează adaptorul
    return "⏹ Se oprește după pasul curent și salvează ce a învățat până acum…"


def read_log(job):
    f = Path(job) / "progres.jsonl" if job else None
    if not f or not f.exists():
        return []
    out = []
    for line in f.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def status(job=None):
    """(markdown, date pentru grafic) pentru antrenarea aleasă sau cea curentă."""
    import pandas as pd
    job = job or (str(JOB["dir"]) if JOB["dir"] else None)
    recs = read_log(job)
    empty = pd.DataFrame({"pas": [], "pierdere": [], "set": []})
    if not recs:
        return ("Nicio antrenare încă." if not job else "Pornește…"), empty
    cfg = json.loads((Path(job) / "job.json").read_text())
    last = recs[-1]
    lines = [f"### {cfg['name']}", f"Bază: `{Path(cfg['base']).name}` · {cfg.get('examples', '?')} exemple · "
             f"{cfg.get('preset', '')}"]
    ready = next((r for r in recs if r["phase"] == "ready"), None)
    if ready:
        lines.append(ready["msg"])
    if last["phase"] == "train":
        pct = 100 * last["step"] / last["steps"]
        eta = time.strftime("%M:%S", time.gmtime(last.get("eta", 0)))
        vram = f" · placa: {last['vram']} GB" if last.get("vram") else ""
        lines.append(f"**Pas {last['step']} / {last['steps']}** ({pct:.0f}%) · mai durează ~{eta}{vram}")
    elif last["phase"] in ("done", "error", "start", "load", "check"):
        lines.append(("❌ " if last["phase"] == "error" else "") + last.get("msg", ""))
    proc_dead = job == str(JOB["dir"]) and JOB["proc"] and JOB["proc"].poll() not in (None, 0)
    if proc_dead and last["phase"] not in ("error", "done"):
        tail = (Path(job) / "consola.log").read_text(errors="replace")[-600:]
        lines.append(f"❌ Procesul s-a oprit neașteptat:\n```\n{tail}\n```")
    tr = [r for r in recs if r["phase"] == "train"]
    vl = [r for r in recs if "val_loss" in r]
    if vl and len(vl) > 1:
        a, b = vl[0]["val_loss"], vl[-1]["val_loss"]
        verdict = ("scade: modelul învață" if b < a * 0.97 else "aproape la fel: modelul învață puțin" if b <= a * 1.03
                   else "crește: probabil a „tocit” datele (prea multe epoci)")
        lines.append(f"Pierdere pe verificare: {a} → {b} ({verdict})")
    if (Path(job) / "model.txt").exists():
        lines.append((Path(job) / "model.txt").read_text())
    rows = [{"pas": r["step"], "pierdere": r["loss"], "set": "antrenare"} for r in tr]
    rows += [{"pas": r["step"], "pierdere": r["val_loss"], "set": "verificare"} for r in vl]
    return "  \n".join(lines), pd.DataFrame(rows) if rows else empty


def job_choices():
    if not JOBS_DIR.exists():
        return []
    out = []
    for d in sorted(JOBS_DIR.iterdir(), reverse=True):
        if not (d / "job.json").exists():
            continue
        try:
            cfg = json.loads((d / "job.json").read_text())
            if not isinstance(cfg, dict) or not all(isinstance(cfg.get(k), str) for k in ("name", "base")):
                continue
            cfg.setdefault("created", "—")
            last = (read_log(d) or [{"phase": "?"}])[-1]
            if not isinstance(last, dict) or not isinstance(last.get("phase"), str):
                last = {"phase": "?"}
        except (ValueError, OSError):
            continue
        mark = {"done": "⚠️" if "uitat" in (last.get("check") or "") else "✅", "error": "❌", "train": "⏳",
                "load": "⏳", "start": "⏳", "check": "⏳"}.get(last["phase"], "•")
        if last["phase"] in ("train", "load", "start", "check") and not (running() and str(JOB["dir"]) == str(d)):
            mark = "⚠️"  # întreruptă (aplicația a fost închisă)
        out.append((f"{mark} {cfg['name']} · {Path(cfg['base']).name.split('__')[-1]} · {cfg['created']}", str(d)))
    return out


# ----------------------------------------------------------------------------- rezultatul
def _merged_dir(job):
    cfg = json.loads((Path(job) / "job.json").read_text())
    return MODELS_DIR / f"{Path(cfg['base']).name}-LoRA-{cfg['name']}"


def merge(job, progress=gr.Progress()):
    """Model Transformers complet în models/ (merge în Testare, Compară, Benchmark)."""
    if not job or not (Path(job) / "adaptor").exists():
        raise gr.Error("Alege o antrenare terminată (cu adaptor salvat).", print_exception=False)
    if running() and str(JOB["dir"]) == str(job):
        raise gr.Error("Antrenarea încă rulează.", print_exception=False)
    out = _merged_dir(job)
    progress(0.2, desc="Topesc adaptorul în model (pe procesor)…")
    r = subprocess.run([sys.executable, "-m", "hflab.lora_train", "merge", str(job), str(out)], cwd=str(BASE),
                       capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        raise gr.Error(f"Topirea nu a mers: {(r.stderr or r.stdout)[-500:]}", print_exception=False)
    msg = f"🧩 Model complet: `{out.name}` ({human(sum(p.stat().st_size for p in out.glob('*')))})"
    (Path(job) / "model.txt").write_text(msg)
    return msg + " · îl găsești în Testare și în Modele instalate."


def converter_ready():
    d = _app_dir()
    return (d / "convert_hf_to_gguf.py").exists() and (d / "gguf-py" / "gguf").exists()


def fetch_converter(progress=None):
    """Scripturile de conversie din llama.cpp (aceeași versiune), fără compilare: ~40 MB descărcați o dată."""
    import requests
    d = _app_dir()
    d.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/ggml-org/llama.cpp/archive/refs/tags/{LLAMA_TAG}.tar.gz"
    tgz = d / "src.tgz"
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tgz, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    keep = ("convert_hf_to_gguf.py", "conversion/", "gguf-py/", "LICENSE")
    with tarfile.open(tgz) as t:
        members = []
        for m in t.getmembers():
            rel = m.name.split("/", 1)[-1]
            if any(rel == k or rel.startswith(k) for k in keep) and (m.isfile() or m.isdir()):
                m.name = rel
                members.append(m)
        t.extractall(d, members=members, filter="data")
    tgz.unlink()


def to_gguf(job, quant, progress=gr.Progress()):
    """Model topit → un singur fișier GGUF în models/ (llama.cpp, Compară, Dialog AI, Open WebUI)."""
    if not job:
        raise gr.Error("Alege o antrenare.", print_exception=False)
    merged = _merged_dir(job)
    if not (merged / "config.json").exists():
        merge(job, progress)
    if not converter_ready():
        progress(0.3, desc="Descarc convertorul llama.cpp (o singură dată)…")
        fetch_converter()
    cfg = json.loads((Path(job) / "job.json").read_text())
    out_dir = MODELS_DIR / f"{merged.name}-GGUF"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{merged.name.split('__')[-1]}-{quant}.gguf"
    progress(0.6, desc=f"Transform în GGUF ({quant})…")
    d = _app_dir()
    r = subprocess.run([sys.executable, str(d / "convert_hf_to_gguf.py"), str(merged), "--outtype", quant,
                        "--outfile", str(out)], cwd=str(d), capture_output=True, text=True, timeout=3600,
                       env=dict(os.environ, PYTHONPATH=str(d / "gguf-py")))
    if r.returncode != 0 or not out.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
        raise gr.Error(f"Conversia nu a mers: {(r.stderr or r.stdout)[-600:]}", print_exception=False)
    msg = f"📦 GGUF: `{out.name}` ({human(out.stat().st_size)})"
    with open(Path(job) / "model.txt", "a") as f:
        f.write("  \n" + msg)
    return msg + f" · gata de folosit în Testare, Compară și Dialog AI („{cfg['name']}”)."


def delete_job(job):
    if not job:
        raise gr.Error("Alege o antrenare.", print_exception=False)
    if running() and str(JOB["dir"]) == str(job):
        raise gr.Error("Oprește întâi antrenarea.", print_exception=False)
    folder = Path(job)
    if (folder.is_symlink() or folder.parent.resolve() != JOBS_DIR.resolve()
            or not (folder / "job.json").is_file()):
        raise gr.Error("Antrenarea selectată nu mai este disponibilă.", print_exception=False)
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        raise gr.Error("Ștergerea antrenării nu s-a încheiat. Verifică permisiunile folderului.",
                       print_exception=False) from exc
    return "🗑️ Antrenarea a fost ștearsă (modelele create din ea rămân în models/).", gr.update(choices=job_choices(),
                                                                                              value=None)


# ----------------------------------------------------------------------------- model de bază recomandat
RECOMMENDED = [  # (repo, miliarde de parametri, descriere)
    ("Qwen/Qwen2.5-0.5B-Instruct", 0.5, "foarte rapid, bun pentru încercări"),
    ("Qwen/Qwen2.5-1.5B-Instruct", 1.5, "echilibrat: cel mai bun pentru placa de 8 GB"),
    ("Qwen/Qwen2.5-3B-Instruct", 3.1, "mai deștept; pe 8 GB doar cu Unsloth (4 biți)"),
    ("Qwen/Qwen2.5-7B-Instruct", 7.6, "cel mai deștept; doar cu Unsloth (4 biți), descărcare ~15 GB"),
]


def _gpu():
    """(memorie totală GB, octeți pe parametru la antrenare)"""
    import torch
    if not torch.cuda.is_available():
        return 0.0, 4
    cc = torch.cuda.get_device_capability(0)
    return torch.cuda.get_device_properties(0).total_memory / 2**30, (2 if cc[0] >= 8 else 4)


def need_gb(params_b, bytes_w, q4=False, max_len=1024, batch=1):
    """Memorie estimată pe placă la antrenare (GB). 4 biți (Unsloth/QLoRA): ~0.6 octeți pe parametru."""
    weights = params_b * 1e9 * (0.55 if q4 else bytes_w * 1.15) / 2**30
    act = int(batch) * int(max_len) * params_b * (0.0002 if q4 else 0.0009)  # Unsloth ține activările mici
    return weights + (0.7 if q4 else 0.4) + act


def fits(params_b, total=None, bytes_w=None, q4=False):
    if total is None:
        total, bytes_w = _gpu()
    return need_gb(params_b, bytes_w, q4) + (0.6 if q4 else 0.8) < total * 0.85


def q4_ready():
    """Unsloth instalat și placa suportată oficial: atunci recomandările țin cont de 4 biți."""
    return bool(unsloth_python()) and unsloth_supported()[0]


def default_base(choices=None):
    """Cel mai mare model de bază descărcat care încape pe placă (altfel primul)."""
    choices = base_choices() if choices is None else choices
    q4 = q4_ready()
    ok = [(model_params(v), v) for _, v in choices if fits(model_params(v) / 1e9) or
          (q4 and fits(model_params(v) / 1e9, q4=True))]
    return max(ok)[1] if ok else (choices[0][1] if choices else None)


def recommend_choices():
    total, bw = _gpu()
    q4 = q4_ready()
    have = {Path(v).name for _, v in base_choices()}
    out, best = [], None
    for repo, p, why in RECOMMENDED:
        ok = fits(p, total, bw)
        ok4 = q4 and fits(p, total, bw, q4=True)
        mark = ("✅ descărcat" if repo.replace("/", "__") in have else "încape" if ok
                else "încape cu Unsloth" if ok4 else "⚠️ prea mare pentru placă")
        ok = ok or (ok4 and p <= 4)  # implicit nu recomandăm descărcarea de 15 GB
        out.append((f"{repo} · {p}B · {why} · {mark}", repo))
        if ok:
            best = repo
    return out, best


def download_base(repo):
    import hflab.downloads as _dl
    if not repo:
        raise gr.Error("Alege un model.", print_exception=False)
    if (MODELS_DIR / repo.replace("/", "__") / "config.json").exists():
        return f"✅ **{repo}** e deja descărcat: îl găsești la „Model de bază”."
    return _dl.start_download(repo, [], "")


def download_state(seen):
    """Progresul descărcării (același motor ca în „Caută modele”)."""
    import hflab.downloads as _dl
    html, _, seq = _dl.download_progress(seen)
    busy = _dl.DL["status"] == "running"
    upd = gr.update(choices=base_choices()) if seq != seen else gr.update()
    return html, upd, seq, gr.Timer(active=busy)


# ----------------------------------------------------------------------------- înainte / după
from hflab.lora_train import CHECKS as _CHECKS  # noqa: E402
GENERAL_CHECK = [q for q, _ in _CHECKS]  # nu sunt în exemplele obișnuite


def compare(job, prompts, progress=gr.Progress()):
    """Aceleași întrebări: modelul de bază vs. modelul cu adaptor (proces separat, apoi memoria se eliberează)."""
    if not job or not (Path(job) / "adaptor").exists():
        raise gr.Error("Alege o antrenare terminată.", print_exception=False)
    if running():
        raise gr.Error("Așteaptă să se termine antrenarea (placa e ocupată).", print_exception=False)
    qs = [q.strip() for q in (prompts or "").splitlines() if q.strip()][:12]
    if not qs:
        raise gr.Error("Scrie măcar o întrebare.", print_exception=False)
    out = Path(job) / "comparatie.json"
    (Path(job) / "intrebari.json").write_text(json.dumps(qs, ensure_ascii=False))
    progress(0.2, desc=f"Întreb modelul înainte și după antrenare ({len(qs)} întrebări)…")
    r = subprocess.run([sys.executable, "-m", "hflab.lora_train", "compare", str(job)], cwd=str(BASE),
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0 or not out.exists():
        raise gr.Error(f"Comparația nu a mers: {(r.stderr or r.stdout)[-500:]}", print_exception=False)
    rows = json.loads(out.read_text())
    return [[x["q"], x["before"], x["after"]] for x in rows]


def default_prompts(job):
    """Două întrebări din datele de antrenare + câteva obișnuite (să vezi și ce n-ar trebui să se schimbe)."""
    qs = []
    if job and (Path(job) / "job.json").exists():
        cfg = json.loads((Path(job) / "job.json").read_text())
        for f in cfg.get("data", []):
            try:
                for line in Path(f).read_text().splitlines():
                    m = json.loads(line)["messages"]
                    q = next((x["content"] for x in reversed(m[:-1]) if x["role"] == "user"), "")
                    if q and q not in qs and len(q) < 300:
                        qs.append(q.replace("\n", " "))
                    if len(qs) >= 2:
                        break
            except (OSError, ValueError, KeyError):
                continue
            if len(qs) >= 2:
                break
    return "\n".join(qs + GENERAL_CHECK)


# ----------------------------------------------------------------------------- Ollama
def gguf_of(job):
    merged = _merged_dir(job)
    files = sorted((MODELS_DIR / f"{merged.name}-GGUF").glob("*.gguf"))
    return files[0] if files else None


def to_ollama(job, quant="q8_0", progress=gr.Progress()):
    """Modelul antrenat intră în Ollama (apare în Open WebUI și în toate aplicațiile legate de Ollama)."""
    import hflab.ollama as _ollama
    if not job:
        raise gr.Error("Alege o antrenare.", print_exception=False)
    g = gguf_of(job)
    if not g:
        to_gguf(job, quant, progress)
        g = gguf_of(job)
    exe = shutil.which("ollama")
    if not exe:
        raise gr.Error("Nu găsesc programul „ollama” pe acest calculator.", print_exception=False)
    cfg = json.loads((Path(job) / "job.json").read_text())
    name = "hflab-" + re.sub(r"[^a-z0-9._-]+", "-", cfg["name"].lower()).strip("-")
    mf = Path(job) / "Modelfile"
    mf.write_text(f"FROM {g}\nPARAMETER temperature 0.7\n")
    progress(0.7, desc=f"Adaug „{name}” în Ollama…")
    host = _ollama.api_url().replace("http://", "")
    r = subprocess.run([exe, "create", name, "-f", str(mf)], capture_output=True, text=True, timeout=1800,
                       env=dict(os.environ, OLLAMA_HOST=host))
    if r.returncode != 0:
        raise gr.Error(f"Ollama nu a acceptat modelul: {(r.stderr or r.stdout)[-400:]}", print_exception=False)
    _ollama.set_context()
    with open(Path(job) / "model.txt", "a") as f:
        f.write(f"  \n🦙 În Ollama: `{name}`")
    return f"🦙 Modelul e în Ollama ca **{name}**: îl găsești în Open WebUI, Dialog AI și Compară."


# ----------------------------------------------------------------------------- Unsloth (motor rapid, mediu separat)
INSTALL = {"proc": None}


def unsloth_dir():
    import app_manager
    return app_manager.APPS_DIR / "unsloth"


def unsloth_python():
    p = unsloth_dir() / "venv" / "bin" / "python"
    return p if p.exists() and (unsloth_dir() / "GATA").exists() else None


def gpu_cc():
    import torch
    return torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (0, 0)


def unsloth_supported():
    """(suportat oficial, explicație). Unsloth cere „compute capability” 7.0+ (RTX 20xx și mai noi)."""
    cc = gpu_cc()
    if cc == (0, 0):
        return False, "fără placă NVIDIA, Unsloth nu merge"
    if cc[0] >= 7:
        return True, f"placa ta (CC {cc[0]}.{cc[1]}) e suportată"
    return False, (f"placa ta (CC {cc[0]}.{cc[1]}, ex. P5000) e sub minimul oficial 7.0, iar Unsloth vine cu "
                   "torch pe CUDA 13, care nu mai suportă plăcile Pascal: folosește motorul Standard")


def unsloth_install():
    """Mediu Python separat (Unsloth își aduce versiunile lui de torch/transformers): nu atinge aplicația."""
    if INSTALL["proc"] and INSTALL["proc"].poll() is None:
        return "Instalarea rulează deja…"
    from . import studio
    if studio.process():
        return "⚠️ Pagina Unsloth rulează: oprește-o întâi."
    d = unsloth_dir()
    d.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(d).free < 15 * 2 ** 30:  # la actualizare, mediul vechi rămâne pe disc până la sfârșit
        return "⚠️ Nu e loc pe disc: instalarea are nevoie de ~15 GB liberi."
    if (d / "GATA").exists():
        (d / "GATA").rename(d / "ERA_GATA")
    py = shutil.which("python3.12") or shutil.which("python3.13") or shutil.which("python3.11") or sys.executable
    # la actualizare, mediul vechi stă deoparte și revine singur la eșec sau la anulare
    script = (f'set -e; cd "{d}"; if [ -d venv.vechi ]; then rm -rf venv; mv venv.vechi venv; fi; '
              f'if [ -e ERA_GATA ]; then mv venv venv.vechi; '
              f'trap \'c=$?; if [ $c -ne 0 ]; then rm -rf venv; mv venv.vechi venv; touch GATA; '
              f'echo "Am revenit la versiunea dinainte."; fi; rm -f ERA_GATA\' EXIT; trap "exit 143" TERM; fi; '
              f'"{py}" -m venv "{d}/venv"; "{d}/venv/bin/python" -m pip install -U pip; '
              f'"{d}/venv/bin/python" -m pip install -U unsloth; '
              f'"{d}/venv/bin/python" -c "import unsloth, torch; print(\'unsloth\', unsloth.__version__, '
              f'\'torch\', torch.__version__, torch.cuda.is_available())"; touch "{d}/GATA"; rm -rf venv.vechi')
    log = open(d / "instalare.log", "w")
    INSTALL["proc"] = subprocess.Popen(["bash", "-c", script], stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
    return "⏳ Instalez Unsloth (câțiva GB, durează câteva minute)…"


def unsloth_status():
    d = unsloth_dir()
    p = INSTALL["proc"]
    if p and p.poll() is None:
        tail = (d / "instalare.log").read_text(errors="replace").strip().splitlines()[-1:] if (d / "instalare.log").exists() else []
        return f"⏳ Se instalează… `{(tail or [''])[0][-120:]}`"
    if unsloth_python():
        ver = (d / "instalare.log").read_text(errors="replace").strip().splitlines()[-1] if (d / "instalare.log").exists() else ""
        return f"✅ Unsloth instalat · {ver}"
    if p and p.poll() not in (None, 0):
        tail = (d / "instalare.log").read_text(errors="replace")[-500:]
        return f"❌ Instalarea nu a mers:\n```\n{tail}\n```"
    return "Unsloth nu e instalat."


def unsloth_uninstall():
    if INSTALL["proc"] and INSTALL["proc"].poll() is None:
        raise gr.Error("Așteaptă să se termine instalarea.", print_exception=False)
    if running() and json.loads((Path(JOB["dir"]) / "job.json").read_text()).get("engine") == "unsloth":
        raise gr.Error("O antrenare cu Unsloth rulează acum.", print_exception=False)
    from . import studio
    if studio.process():
        raise gr.Error("Pagina Unsloth rulează: oprește-o întâi.", print_exception=False)
    shutil.rmtree(studio.home() / "unsloth_studio", ignore_errors=True)  # conturile și conversațiile paginii rămân
    shutil.rmtree(unsloth_dir(), ignore_errors=True)
    return "🗑️ Unsloth a fost dezinstalat (mediul lui separat a fost șters; aplicația nu e afectată)."


def engine_choices():
    ok, why = unsloth_supported()
    have = bool(unsloth_python())
    u = "Unsloth (rapid, 4 biți: modele mai mari)" + ("" if have else " · neinstalat")
    return [("Standard (peft)", "peft"), (u, "unsloth")], ("unsloth" if have and ok else "peft"), why
