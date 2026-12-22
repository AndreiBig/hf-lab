"""Configurare, stare comună și utilitare."""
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


BASE = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.environ.get("HFLAB_MODELS", BASE / "models"))
MODELS_DIR.mkdir(parents=True, exist_ok=True)
META_FILE = ".hflab.json"

GRADIO_MAJOR = int(gr.__version__.split(".")[0])

# Task-uri pe care interfața le știe testa
CHAT_TASKS = ["text-generation", "image-text-to-text"]
IMAGE_GEN_TASKS = ["text-to-image"]
GENERIC_TASKS = {
    "text-classification": "text",
    "token-classification": "text",
    "fill-mask": "text",
    "summarization": "text",
    "translation": "text",
    "text2text-generation": "text",
    "feature-extraction": "text",
    "sentence-similarity": "text",
    "zero-shot-classification": "text",
    "image-classification": "image",
    "object-detection": "image",
    "image-to-text": "image",
    "automatic-speech-recognition": "audio",
    "audio-classification": "audio",
}
SEARCH_TASKS = ["(oricare)", "text-generation", "image-text-to-text"] + list(GENERIC_TASKS.keys()) + [
    "text-to-image", "image-to-image", "text-to-video", "text-to-speech"]

# Categorii simplificate: task HF + termen de căutare implicit / tag
# search = folosit când câmpul de căutare e gol; tag = filtru adăugat când ai scris ceva
CATEGORIES = {
    "🔎 Toate": dict(task="(oricare)"),
    "💬 Chat": dict(task="text-generation", tag="conversational"),
    "💻 Coding": dict(task="text-generation", search="coder", tag="code"),
    "🧮 Matematică": dict(task="text-generation", search="math"),
    "👁️ Vision": dict(task="image-text-to-text"),
    "🖼️ Generare imagini": dict(task="text-to-image", diffusers=True),
    "✏️ Editare imagini": dict(task="image-to-image", external=True),
    "🎬 Generare video": dict(task="text-to-video", external=True),
    "🎙️ Transcriere audio": dict(task="automatic-speech-recognition"),
    "🔊 Text în voce": dict(task="text-to-speech", external=True),
    "📐 Embeddings / RAG": dict(task="sentence-similarity"),
    "🌍 Traducere": dict(task="translation"),
    "🏷️ Clasificare text": dict(task="text-classification"),
}

STATE = {"token": os.environ.get("HF_TOKEN") or None}
MODEL = {"kind": None, "obj": None, "tok": None, "name": None, "task": None, "device": None, "owned": None,
         "vision": False}
ENGINES = ["🦙 llama.cpp (placa video)", "🐍 încorporat (doar CPU)"]


# ----------------------------------------------------------------------------- utilitare
def human(n):
    if n is None:
        return "?"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def api():
    return HfApi(token=STATE["token"])


SSD_CACHE = "_ssd_cache"  # copii temporare ale modelelor de pe HDD (în models/)


def local_dir_for(repo_id, dest=None):
    return Path(dest or MODELS_DIR) / repo_id.replace("/", "__")


def dest_choices():
    """Unde se poate descărca: models/ + bibliotecile montate și subfolderele lor (ex. HDD_Extern/modele/cod)."""
    def free(p):
        try:
            return human(shutil.disk_usage(p).free) + " liber"
        except OSError:
            return "?"
    out = [(f"models/ pe acest calculator · {free(MODELS_DIR)}", "")]
    for lib in library.libraries():
        if not Path(lib).is_dir():
            continue
        f = free(lib)
        out.append((f"HDD · {lib} · {f}", lib))
        for sub in library.subfolders(lib):
            out.append((f"HDD · {lib}/{sub} · {f}", str(Path(lib) / sub)))
    return out


def dest_default():
    d = library.load_config().get("download_dest", "")
    return d if (not d or Path(d).is_dir()) else ""


def torch_mod():
    import torch
    return torch


def cuda_ok():
    try:
        return torch_mod().cuda.is_available()
    except Exception:
        return False


def llama_cpp_available():
    try:
        import llama_cpp  # noqa: F401
        return True
    except Exception:
        return False


def llama_gpu_offload():
    try:
        import llama_cpp
        return bool(llama_cpp.llama_supports_gpu_offload())
    except Exception:
        return False


def friendly_error(e):
    if isinstance(e, GatedRepoError):
        return ("Model „gated”: trebuie să accepți licența pe pagina modelului de pe huggingface.co "
                "și să te loghezi cu un token în Setări → Cont.")
    if isinstance(e, RepositoryNotFoundError):
        return "Repo inexistent sau privat (verifică numele / token-ul)."
    if isinstance(e, HfHubHTTPError):
        return f"Eroare HTTP Hugging Face: {e}"
    if "out of memory" in str(e).lower():
        return "Memorie insuficientă (VRAM/RAM). Încearcă un model mai mic, GGUF cuantizat, sau device=cpu."
    return f"{type(e).__name__}: {e}"
