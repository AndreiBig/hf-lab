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


def estimate(base, max_len, batch):
    """Memorie estimată pe placă (GB) și dacă încape."""
    if not base:
        return ""
    import torch
    p = model_params(base)
    cc = torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (0, 0)
    bytes_w = 2 if cc[0] >= 8 else 4
    need = p * bytes_w * 1.15 / 2**30 + 0.4 + int(batch) * int(max_len) * p / 1e9 * 0.0009
    free = 0
    if torch.cuda.is_available():
        free = torch.cuda.mem_get_info()[0] / 2**30
    where = (f"încape pe placa video ({free:.1f} GB liberi)" if need < free * 0.92 else
             f"**nu încape** acum pe placă ({free:.1f} GB liberi): eliberează memoria sau alege un model mai mic")
    kind = "bf16" if bytes_w == 2 else "fp32 (placa nu are bf16 rapid)"
    return f"Model de ≈{p / 1e9:.1f}B · {kind} · necesar estimat **≈{need:.1f} GB** · {where}"


# ----------------------------------------------------------------------------- antrenarea
def running():
    p = JOB["proc"]
    return bool(p and p.poll() is None)


def start(base, files, name, preset, epochs, max_len, batch, accum, free_ollama):
    if running():
        raise gr.Error("O antrenare rulează deja.", print_exception=False)
    if not base:
        raise gr.Error("Alege modelul de bază.", print_exception=False)
    if not files:
        raise gr.Error("Alege datele de antrenare.", print_exception=False)
    name = re.sub(r"[^\w-]+", "-", (name or "").strip()).strip("-")[:40] or time.strftime("lora-%m%d-%H%M")
    rank, lr, _ = PRESETS.get(preset, PRESETS["Normal"])
    job = JOBS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    job.mkdir(parents=True)
    cfg = {"base": base, "data": list(files), "name": name, "rank": rank, "lr": lr, "epochs": float(epochs),
           "max_len": int(max_len), "batch": int(batch), "accum": int(accum), "preset": preset,
           "examples": sum(count(f) for f in files), "created": time.strftime("%Y-%m-%d %H:%M")}
    (job / "job.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
    freed = ""
    if free_ollama:
        import hflab.ollama as _ollama
        done = _ollama.unload()
        freed = f" · am eliberat din Ollama: {', '.join(done)}" if done else ""
    log = open(job / "consola.log", "w")
    JOB["proc"] = subprocess.Popen([sys.executable, "-m", "hflab.lora_train", str(job)], cwd=str(BASE),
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
    elif last["phase"] in ("done", "error", "start", "load"):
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
        cfg = json.loads((d / "job.json").read_text())
        last = (read_log(d) or [{"phase": "?"}])[-1]
        mark = {"done": "✅", "error": "❌", "train": "⏳", "load": "⏳", "start": "⏳"}.get(last["phase"], "•")
        if last["phase"] in ("train", "load", "start") and not (running() and str(JOB["dir"]) == str(d)):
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
    msg = f"🧩 Model complet: `{out.relative_to(BASE)}` ({human(sum(p.stat().st_size for p in out.glob('*')))})"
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
    msg = f"📦 GGUF: `{out.relative_to(BASE)}` ({human(out.stat().st_size)})"
    with open(Path(job) / "model.txt", "a") as f:
        f.write("  \n" + msg)
    return msg + f" · gata de folosit în Testare, Compară și Dialog AI („{cfg['name']}”)."


def delete_job(job):
    if not job:
        raise gr.Error("Alege o antrenare.", print_exception=False)
    if running() and str(JOB["dir"]) == str(job):
        raise gr.Error("Oprește întâi antrenarea.", print_exception=False)
    shutil.rmtree(job, ignore_errors=True)
    return "🗑️ Antrenarea a fost ștearsă (modelele create din ea rămân în models/).", gr.update(choices=job_choices(),
                                                                                              value=None)
