"""Răspunsuri citite cu voce, local, pe procesor: Piper (GPL, instalat separat în voce/mediu) cu vocea românească „Mihai”.

Nimic nu pleacă din calculator; internetul e folosit doar o dată, la instalare."""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import gradio as gr
import httpx
import numpy as np

from . import sources
from .core import BASE, friendly_error

DIR = BASE / "voce"
ENV = DIR / "mediu"
PACKAGE = "piper-tts==1.9.2"
URL = "https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/ro/ro_RO/mihai/medium/"
NAME = "ro_RO-mihai-medium.onnx"
FILES = {NAME: "ac9e1be65c059279c53500f11e8c276657c7e48a2d33b733add35dbe75748e29",
         NAME + ".json": "676076b40563fd494fca394265b0a90f9a984f2949b89ed3c83447917b3e8f3a"}
LIMIT = 5000  # caractere citite dintr-un răspuns (~5 minute de vorbire)
LOCK = threading.Lock()


def python():
    return ENV / "bin" / "python"


def ready():
    return python().exists() and any(ENV.glob("lib/python3*/site-packages/piper/__init__.py")) and all(
        (DIR / "voci" / f).exists() for f in FILES)


def readable(text):
    """Textul așa cum trebuie rostit: fără cod, tabele, linkuri, marcaje și surse."""
    text = sources.strip(text)
    text = re.sub(r"<think>.*?(</think>|$)", " ", text, flags=re.S)
    text = re.sub(r"```.*?(```|$)", "\nCodul este pe ecran.\n", text, flags=re.S)
    text = re.sub(r"\$\$.*?\$\$", "\nFormula este pe ecran.\n", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", text)
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:#{1,6}|>|[-*+•]|\d+[.)])\s+", "", line).strip()
        if re.fullmatch(r"[\s|:*_=-]*", line):
            continue
        line = re.sub(r"\s*\|\s*", ", ", line.strip("|"))
        line = re.sub(r"[*`~]+|(?<!\w)_+|_+(?!\w)", "", line)
        line = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]", "", line)
        line = " ".join(line.replace("→", ",").split()).strip(" ,")
        if re.search(r"\w", line):
            out.append(line if line[-1] in ".!?:;…" else line + ".")
    text = "\n".join(out)
    if len(text) > LIMIT:
        cut = max(text.rfind(e, 0, LIMIT) for e in (". ", "! ", "? ", "\n"))
        text = text[:cut + 1 if cut > LIMIT // 2 else LIMIT].rstrip() + "\nRestul răspunsului este pe ecran."
    return text


def speak(text):
    """(frecvență, eșantioane) pentru playerul din pagină."""
    text = readable(text)
    if not text:
        raise RuntimeError("Răspunsul nu are text de citit.")
    with tempfile.TemporaryDirectory(prefix="hflab-voce-") as folder:
        source, out = Path(folder) / "text.txt", Path(folder) / "voce.wav"
        source.write_text(text, encoding="utf-8")
        done = subprocess.run([str(python()), "-I", "-m", "piper", "-m", str(DIR / "voci" / NAME), "-i", str(source), "-f", str(out),
                               "--sentence-silence", "0.25"], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        if done.returncode or not out.exists():
            raise RuntimeError("Vocea nu a pornit: " + (done.stderr.strip().splitlines() or ["motiv necunoscut"])[-1][:200])
        with wave.open(str(out)) as w:
            data = np.frombuffer(w.readframes(w.getnframes()), np.int16)
            if not len(data):
                raise RuntimeError("Vocea nu a scos niciun sunet.")
            return w.getframerate(), data


# ----------------------------------------------------------------------------- pagina
def last_reply(history):
    from .chat import normalize_history
    messages = normalize_history(history)
    if not messages or messages[-1].get("role") != "assistant" or messages[-1].get("metadata"):
        return ""
    text = messages[-1].get("content")
    return text.strip() if isinstance(text, str) else ""


def _play(text):
    try:
        return gr.update(value=speak(text), visible=True), gr.skip()
    except Exception as error:
        return gr.update(value=None, visible=False), f"⚠️ {friendly_error(error)}"


def ui_listen(history):
    """Butonul „Ascultă”: (player, mesaj, caseta de instalare, ce s-a citit)."""
    if not ready():
        return gr.skip(), "Vocea nu este instalată pe acest calculator.", gr.update(visible=True), gr.skip()
    text = last_reply(history)
    if not text:
        return gr.skip(), "Nu există încă un răspuns de citit.", gr.skip(), gr.skip()
    return *_play(text), gr.skip(), [len(history), text]


def ui_auto(on, history, seen):
    """După fiecare răspuns, dacă bifa e pusă. Un răspuns nereușit nu îl recitește pe cel dinainte."""
    if not on or not ready():
        return gr.skip(), gr.skip(), gr.skip()
    text = last_reply(history)
    if not text or seen == [len(history), text]:
        return gr.skip(), gr.skip(), gr.skip()
    return *_play(text), [len(history), text]


def ui_toggle(on):
    from . import prefs
    prefs.put("voice", bool(on))
    return gr.update(visible=bool(on) and not ready())


# ----------------------------------------------------------------------------- instalare
def _run(command, label):
    """Rulează o comandă și raportează timpul; ridică eroare cu ultimul rând dacă nu reușește."""
    t0 = time.time()
    with tempfile.TemporaryFile("w+") as log:
        proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            while proc.poll() is None:
                yield f"⏳ {label} {int(time.time() - t0)} s"
                time.sleep(1)
        finally:
            if proc.poll() is None:
                proc.terminate()
        if proc.returncode:
            log.seek(0)
            raise RuntimeError((log.read().strip().splitlines() or ["comanda a eșuat"])[-1][:300])


def _fetch(name, digest):
    target = DIR / "voci" / name
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
        return
    part, seen, got = target.with_name(name + ".part"), hashlib.sha256(), 0
    try:
        with httpx.stream("GET", URL + name, follow_redirects=True, timeout=httpx.Timeout(60, connect=15)) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(1024 * 1024):
                    f.write(chunk)
                    seen.update(chunk)
                    got += len(chunk)
                    yield f"⏳ Descarc vocea „Mihai”: {got / 1e6:.0f} din {total / 1e6:.0f} MB"
        if seen.hexdigest() != digest:
            raise RuntimeError("fișierul vocii nu este cel așteptat; nu l-am păstrat")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def install():
    """Generator: (mesaj, caseta de instalare). Pornit doar de buton."""
    if not LOCK.acquire(blocking=False):
        yield "Instalarea vocii rulează deja.", gr.skip()
        return
    try:
        (DIR / "voci").mkdir(parents=True, exist_ok=True)
        if not any(ENV.glob("lib/python3*/site-packages/piper/__init__.py")):
            shutil.rmtree(ENV, ignore_errors=True)  # rest dintr-o instalare întreruptă
            for text in _run([sys.executable, "-m", "venv", str(ENV)], "Pregătesc mediul separat…"):
                yield text, gr.skip()
            for text in _run([str(python()), "-m", "pip", "install", "-q", "--only-binary", ":all:", PACKAGE],
                             "Descarc Piper (circa 65 MB; pe o rețea lentă durează câteva minute)…"):
                yield text, gr.skip()
        for name, digest in FILES.items():
            for text in _fetch(name, digest):
                yield text, gr.skip()
        yield "✅ Vocea este instalată. Apasă „Ascultă” la un răspuns.", gr.update(visible=False)
    except Exception as error:
        yield f"❌ Vocea nu s-a instalat: {friendly_error(error)}", gr.skip()
    finally:
        LOCK.release()
