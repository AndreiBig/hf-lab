"""Modelele din folderul models/."""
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
import hflab.engine as _engine


# ----------------------------------------------------------------------------- modele locale
def detect_task(path: Path):
    meta = path / META_FILE
    if meta.exists():
        try:
            t = json.loads(meta.read_text()).get("pipeline_tag")
            if t:
                return t
        except Exception:
            pass
    if (path / "model_index.json").exists():
        return "text-to-image"
    if list(path.rglob("*.gguf")):
        return "text-generation"
    cfg = path / "config.json"
    if cfg.exists():
        try:
            config = json.loads(cfg.read_text())
            archs = " ".join(config.get("architectures") or [])
            if config.get("model_type") == "whisper" or "WhisperForConditionalGeneration" in archs:
                return "automatic-speech-recognition"
            for key, task in [("ForCausalLM", "text-generation"), ("ForConditionalGeneration", "text2text-generation"),
                              ("ForSequenceClassification", "text-classification"),
                              ("ForTokenClassification", "token-classification"), ("ForMaskedLM", "fill-mask"),
                              ("ForImageClassification", "image-classification"),
                              ("ForObjectDetection", "object-detection"),
                              ("ForSpeechSeq2Seq", "automatic-speech-recognition"),
                              ("ForCTC", "automatic-speech-recognition"),
                              ("ForAudioClassification", "audio-classification")]:
                if key in archs:
                    return task
        except Exception:
            pass
    return "feature-extraction"


def missing_weights(path):
    return (path.is_dir() and (path / "config.json").exists()
            and not any((path / pattern).exists() for pattern in ("model.safetensors", "pytorch_model.bin"))
            and not any(path.glob("*.safetensors")) and not any(path.glob("*.bin"))
            and not any(path.glob("*.gguf")) and not (path / "model_index.json").exists())


def list_local_models():
    try:
        import hflab.ollama as _ollama
        _ollama.sync_links()  # modelele lui Ollama apar aici prin legături (fără copiere)
    except Exception:
        pass
    out = []
    for d in sorted(MODELS_DIR.iterdir()):
        if not d.is_dir():
            continue
        ggufs = sorted(d.rglob("*.gguf"))
        if ggufs:
            out += [str(g.relative_to(MODELS_DIR)) for g in ggufs if "mmproj" not in g.name.lower()]
        else:
            out.append(d.name)
    return out


_MEM = {}


def mem_totals():
    """(VRAM, RAM) totale, în octeți; citite o singură dată."""
    if not _MEM:
        vram = 0
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5).stdout.split("\n")[0]
            vram = float(out) * 1024 ** 2
        except Exception:
            pass
        _MEM.update(vram=vram, ram=psutil.virtual_memory().total)
    return _MEM["vram"], _MEM["ram"]


def fit_badge(size):
    """Cât de bine încape modelul (fișierul + ~15% pentru context)."""
    vram, ram = mem_totals()
    need = size * 1.15
    if vram and need < vram * 0.9:
        return "🟢 încape pe placă"
    if need < vram * 0.9 + ram * 0.7:
        return "🟡 placă + RAM" if vram else "🟡 în RAM"
    return "🔴 prea mare"


def pretty_label(value, size=None, lib=None):
    """„qwen2.5-coder-1.5b-instruct · Q4_K_M · 1.0 GB · 🟢 încape pe placă” în loc de calea completă."""
    p = Path(str(value))
    size = _engine.model_size(p if p.is_absolute() else MODELS_DIR / value) if size is None else size
    prefix = "💽 " if lib else ("⚡ " if str(value).startswith(SSD_CACHE + "/") else
                                "🦙 " if str(value).startswith("_ollama/") else "")
    if p.suffix.lower() == ".gguf":
        stem = library.SHARD.sub("", p.name).removesuffix(".gguf").removesuffix(".GGUF")
        q = library.QUANT.search(stem)
        quant = q.group(0).upper() if q else ""
        name = (stem[:q.start()] + stem[q.end():]).strip("-_. ") if q else stem
        parts = [name or stem, quant]
    else:
        parts = [p.name if p.is_absolute() else str(value).replace("__", "/")]
    parts += [human(size), fit_badge(size)]
    if lib:
        parts.append(f"{Path(lib).parent.name}/{Path(lib).name}")
    return prefix + " · ".join(x for x in parts if x)


def _first_shard_only(v):
    m = library.SHARD.search(str(v))
    return not m or m.group(1) == "00001"


def local_choices():
    """Alegeri pentru dropdown-uri: modelele din models/ + cele din bibliotecile salvate (HDD extern etc.)."""
    out = [(pretty_label(n), n) for n in list_local_models() if _first_shard_only(n)]
    try:
        out += [(pretty_label(m["path"], m["size"], m.get("library") or m["folder"]), m["path"])
                for m in library.library_models()]
    except Exception:
        pass
    return [(re.sub("[🟢🟡🔴] ", "", label.replace("💽 ", "HDD · ").replace("⚡ ", "SSD · ")), value)
            for label, value in out]


def local_table():
    rows = []
    for d in sorted(MODELS_DIR.iterdir()):
        if d.is_dir() and d.name == "_ollama":  # legături către modelele lui Ollama: câte un rând pe model
            for m in sorted(x for x in d.iterdir() if x.is_dir()):
                size = sum(p.stat().st_size for p in m.glob("*.gguf") if p.exists())
                rows.append([f"🦙 Ollama/{m.name}", "text-generation", "GGUF (din Ollama, fără copie)", human(size)])
            continue
        if d.is_dir():
            size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
            fmt = "GGUF" if list(d.rglob("*.gguf")) else "Transformers"
            rows.append([d.name.replace("__", "/"), detect_task(d), fmt, human(size)])
    free = shutil.disk_usage(MODELS_DIR).free
    return rows, f"Folder modele: `{MODELS_DIR}` · spațiu liber: **{human(free)}**"


def delete_local(name):
    if not name:
        return "Scrie numele (repo) de șters.", *local_table()
    if name.strip().startswith(("🦙", "_ollama")):
        return "Modelele din Ollama se șterg din Ollama (`ollama rm <model>`); aici sunt doar legături.", *local_table()
    d = local_dir_for(name.strip())
    if not d.exists() or MODELS_DIR not in d.resolve().parents:
        return f"Nu găsesc `{name}` local.", *local_table()
    if MODEL.get("path") and Path(MODEL["path"]).resolve().is_relative_to(d.resolve()):
        _engine.unload_model()
    shutil.rmtree(d)
    return f"🗑️ Șters `{name}`.", *local_table()
