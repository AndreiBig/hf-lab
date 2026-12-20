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
            archs = " ".join(json.loads(cfg.read_text()).get("architectures") or [])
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


def list_local_models():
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


def local_choices():
    """Alegeri pentru dropdown-uri: modelele din models/ + cele din bibliotecile salvate (HDD extern etc.)."""
    out = [(n.replace(SSD_CACHE + "/", "⚡ copie SSD/"), n) for n in list_local_models()]
    try:
        out += [(library.label(m), m["path"]) for m in library.library_models()]
    except Exception:
        pass
    return out


def local_table():
    rows = []
    for d in sorted(MODELS_DIR.iterdir()):
        if d.is_dir():
            size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
            fmt = "GGUF" if list(d.rglob("*.gguf")) else "Transformers"
            rows.append([d.name.replace("__", "/"), detect_task(d), fmt, human(size)])
    free = shutil.disk_usage(MODELS_DIR).free
    return rows, f"Folder modele: `{MODELS_DIR}` · spațiu liber: **{human(free)}**"


def delete_local(name):
    if not name:
        return "Scrie numele (repo) de șters.", *local_table()
    d = local_dir_for(name.strip())
    if not d.exists() or MODELS_DIR not in d.resolve().parents:
        return f"Nu găsesc `{name}` local.", *local_table()
    if MODEL.get("path") and Path(MODEL["path"]).resolve().is_relative_to(d.resolve()):
        _engine.unload_model()
    shutil.rmtree(d)
    return f"🗑️ Șters `{name}`.", *local_table()
