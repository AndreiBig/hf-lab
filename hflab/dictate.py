"""Dictare în caseta de mesaj, local, pe procesor: un model Whisper din models/ (placa video rămâne modelului de chat)."""
import base64
import re
import tempfile
import threading
from pathlib import Path

import gradio as gr
import psutil

from . import downloads
from .core import MODELS_DIR, friendly_error
from .media import speech_samples

REPO = "openai/whisper-small"
ORDER = ("large-v3-turbo", "medium", "small", "large-v3", "large-v2", "base", "tiny")  # raport bun calitate / viteză pe procesor
LIMIT = 12 * 1024 ** 2  # caractere base64 (~9 MB de sunet)
IDLE = 600  # secunde după care eliberează memoria
LOCK = threading.Lock()
PIPE = {"path": None, "obj": None, "timer": None}


def model():
    """Folderul celui mai potrivit Whisper descărcat, sau None."""
    found = [d for d in MODELS_DIR.glob("*whisper*") if (d / "config.json").exists() and (d / "preprocessor_config.json").exists()
             and any(d.glob("*.safetensors")) and not d.name.endswith(".en") and not list(d.glob("*.part"))]

    def rank(d):
        return next((i for i, name in enumerate(ORDER) if d.name.lower().endswith(name)), len(ORDER))
    return min(found, key=rank, default=None)


def _release():
    with LOCK:
        PIPE.update(path=None, obj=None, timer=None)


def _pipe(path):
    if PIPE["path"] != path:
        import torch
        import transformers
        PIPE.update(path=None, obj=None)
        PIPE["obj"] = transformers.pipeline("automatic-speech-recognition", model=str(path), device="cpu", dtype=torch.float32)
        PIPE["path"] = path
    if PIPE["timer"]:
        PIPE["timer"].cancel()
    PIPE["timer"] = threading.Timer(IDLE, _release)
    PIPE["timer"].daemon = True
    PIPE["timer"].start()
    return PIPE["obj"]


def tidy(text):
    """Whisper repetă uneori la nesfârșit sau inventează mulțumiri de final la liniște."""
    text = " ".join((text or "").split())
    text = re.sub(r"(\b.{2,60}?[\s,.!?]+)\1{3,}", r"\1", text)
    if len(text) < 90 and re.search(r"(?i)pentru vizionare|abona(ți|re).*canal|^subtitr", text):
        return ""
    return text.strip()


def transcribe(path, language="ro"):
    where = model()
    if not where:
        raise RuntimeError("Lipsește modelul Whisper.")
    samples = speech_samples(path)
    with LOCK:
        import torch
        pipe, threads = _pipe(where), torch.get_num_threads()
        torch.set_num_threads(max(1, min(16, psutil.cpu_count(logical=False) or 4)))
        try:
            out = pipe({"raw": samples, "sampling_rate": 16000}, return_timestamps=True,
                       generate_kwargs={"task": "transcribe", "language": language, "num_beams": 2})
        finally:
            torch.set_num_threads(threads)
    return tidy(out["text"])


def add_text(message, text):
    """Textul dictat se adaugă după ce ai scris deja; atașamentele rămân."""
    message = {"text": message, "files": []} if isinstance(message, str) else dict(message or {})
    old = (message.get("text") or "").rstrip()
    files = [f if isinstance(f, str) else f.get("path") for f in message.get("files") or []]
    return {"text": f"{old} {text}" if old else text, "files": files}


def ui_dictate(message, evt: gr.EventData):
    """(caseta de mesaj, starea, caseta de descărcare)."""
    data = getattr(evt, "audio", None) or ""
    if not model():
        return gr.skip(), "Pentru dictare lipsește modelul Whisper.", gr.update(visible=True)
    if not isinstance(data, str) or not 0 < len(data) <= LIMIT:
        return gr.skip(), "⚠️ Înregistrarea este goală sau prea lungă.", gr.skip()
    try:
        with tempfile.TemporaryDirectory(prefix="hflab-dictare-") as folder:  # nu rămâne nicio înregistrare pe disc
            path = Path(folder) / "voce.webm"
            path.write_bytes(base64.b64decode(data, validate=True))
            text = transcribe(path)
    except ValueError as error:
        return gr.skip(), f"⚠️ {error}", gr.skip()
    except Exception as error:  # noqa: BLE001
        return gr.skip(), f"❌ Dictarea nu a mers: {friendly_error(error)}", gr.skip()
    if not text:
        return gr.skip(), "Nu am înțeles nimic din înregistrare. Vorbește mai aproape de microfon.", gr.skip()
    return add_text(message, text), "🎙️ Am scris ce ai dictat. Verifică textul, mai ales numele și numerele, apoi trimite.", gr.update(visible=False)


def ui_get():
    """Descărcarea lui Whisper, pornită doar de buton."""
    if model():
        return "Whisper este deja descărcat. Apasă „Dictează”.", gr.update(visible=False)
    return downloads.start_download(REPO, []) + " Progresul se vede în Caută modele.", gr.skip()
