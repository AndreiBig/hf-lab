"""Pagina Unsloth (Unsloth Studio): pornirea unui model de pe disc, starea lui, chatul din HF Lab și linkul spre pagină.

Pachetele paginii stau într-un mediu alăturat celui de antrenare, deci antrenarea nu este atinsă. Conturile și
conversațiile paginii stau tot aici și rămân după dezinstalare."""
import json
import os
import shlex
import signal
import subprocess
import time
from html import escape
from pathlib import Path

import httpx
import psutil

import app_manager as manager
from . import lora
from .core import MODEL, MODELS_DIR

PORT = int(os.environ.get("HFLAB_STUDIO_PORT", 8890))
SIZE = "~0,5 GB"
CONTEXT = 8192
PROC = {"p": None}
SEEN = {"t": 0.0, "live": None, "ref": None, "name": None}


def page():
    return f"http://127.0.0.1:{PORT}/"


def url():
    return page() + "v1"


def link(title="Pagina Unsloth ↗"):
    return f'<a href="{page()}" target="_blank" rel="noopener noreferrer">{escape(title)}</a>'


def home():
    return manager.APPS_DIR / "unsloth-studio"


def python():
    return home() / "unsloth_studio/bin/python"  # numele folderului e cerut de Unsloth


def available():
    """Se poate folosi pe calculatorul acesta: Unsloth instalat și placă suportată."""
    return bool(lora.unsloth_python()) and lora.unsloth_supported()[0]


def ready():
    """Pachetele paginii sunt puse și corespund versiunii Unsloth instalate."""
    try:
        done = (home() / "GATA").read_text().strip()
    except OSError:
        return False
    return python().exists() and done == (manager.installed_version("unsloth") or "?")


# ----------------------------------------------------------------------------- pornirea
def _context(path):
    try:
        cfg = json.loads((Path(path) / "config.json").read_text())
        cfg = cfg.get("text_config") or cfg
        return min(CONTEXT, int(cfg.get("max_position_embeddings") or CONTEXT))
    except (OSError, ValueError, TypeError):
        return 2048


def script(path):
    """Comanda completă: pregătirea mediului (doar când lipsește), apoi serverul cu modelul ales."""
    q, venv = lambda x: shlex.quote(str(x)), home() / "unsloth_studio"
    prepare = ""
    if not ready():
        base = lora.unsloth_python()
        prepare = f'''echo "HFLAB pregatire"
rm -rf {q(venv)} {q(home() / "GATA")}
{q(base)} -m venv {q(venv)}
SP=$({q(base)} -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
OV=$({q(python())} -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
echo "$SP" > "$OV/unsloth_baza.pth"
grep -v '^datasets==' "$SP/studio/backend/requirements/studio.txt" > {q(home() / "pachete.txt")}
{q(python())} -m pip install -q --disable-pip-version-check -r {q(home() / "pachete.txt")}
{q(python())} -c 'import fastapi, uvicorn, fastmcp, unsloth_cli'
echo {q(manager.installed_version("unsloth") or "?")} > {q(home() / "GATA")}
'''
    run = [python(), "-m", "unsloth_cli", "studio", "run", "--model", path, "--max-seq-length", _context(path),
           "--host", "127.0.0.1", "--port", PORT, "--no-cloudflare", "--disable-tools", "--api-key-name", "hflab"]
    return f'set -e\n{prepare}echo "HFLAB pornire"\nexec ' + " ".join(q(x) for x in run)


def launch(path):
    """Pornește serverul; întoarce o avertizare sau un text gol."""
    import socket
    if process():
        return "Unsloth rulează deja: oprește întâi modelul de acum."
    if not available():
        return "Unsloth nu este instalat sau placa video nu este suportată."
    path = Path(MODELS_DIR / path)
    if not (path / "config.json").exists():
        return "Unsloth pornește doar modele Transformers complete, de pe disc."
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            return f"Portul {PORT} este folosit de alt program."
    home().mkdir(parents=True, exist_ok=True)
    # jurnalul conține cheia serverului: îl citește doar utilizatorul
    log = os.open(home() / "server.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    env = dict(os.environ, UNSLOTH_STUDIO_HOME=str(home()), PYTHONUNBUFFERED="1", NO_COLOR="1")
    try:
        PROC["p"] = subprocess.Popen(["bash", "-c", script(path)], stdout=log, stderr=subprocess.STDOUT, env=env,
                                     cwd=str(home()), start_new_session=True)
    finally:
        os.close(log)
    pid = PROC["p"].pid
    _record().write_text(json.dumps({"pid": pid, "t": psutil.Process(pid).create_time(), "model": str(path)}))
    SEEN.update(t=0.0, live=None, ref=None, name=None)
    return ""


def _record():
    return home() / "hflab.json"


def _saved():
    try:
        return json.loads(_record().read_text())
    except (OSError, ValueError):
        return {}


def process():
    """Procesul pornit de HF Lab, găsit și după repornirea aplicației, sau None."""
    saved = _saved()
    if PROC["p"]:
        PROC["p"].poll()  # altfel procesul terminat rămâne „zombie”
    try:
        proc = psutil.Process(saved["pid"])
        if abs(proc.create_time() - saved["t"]) < 1 and proc.status() != psutil.STATUS_ZOMBIE:
            return proc
    except (KeyError, psutil.Error):
        pass
    return None


# ----------------------------------------------------------------------------- starea
def key():
    try:
        return next((home() / "auth").glob(".cli_api_key_hflab_*")).read_text().strip()
    except (StopIteration, OSError):
        return ""


def _get(path, timeout=1.5):
    secret = key()
    r = httpx.get(page() + path, headers={"Authorization": f"Bearer {secret}"} if secret else {}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def loaded():
    """Numele modelului încărcat acum în Unsloth, sau None. Verificat cel mult o dată la 2 secunde."""
    if time.time() - SEEN["t"] < 2:
        return SEEN["live"]
    live = None
    if process():
        try:
            ref = _get("api/inference/status").get("active_model")
            if ref and ref != SEEN["ref"]:  # lista cu nume e mai lentă: o cerem doar când se schimbă modelul
                SEEN["name"] = next((m["id"] for m in _get("v1/models", 5)["data"] if m.get("loaded")), None)
                SEEN["ref"] = ref if SEEN["name"] else None
            live = SEEN["name"] if ref else None
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            live = None
    SEEN.update(t=time.time(), live=live)
    return live


def _log():
    try:
        return (home() / "server.log").read_text(errors="replace")
    except OSError:
        return ""


def state():
    """("off" | "prepare" | "loading" | "ready" | "empty" | "error", modelul)"""
    model = _saved().get("model") or ""
    if process():
        if loaded():
            return "ready", loaded()
        text = _log()
        if "Model loaded:" in text:
            if SEEN["t"] < (home() / "server.log").stat().st_mtime:  # verificat înainte să fie gata: mai întrebăm o dată
                SEEN["t"] = 0.0
                if loaded():
                    return "ready", loaded()
            return "empty", ""  # serverul merge, dar modelul a fost scos din pagina Unsloth
        return "loading" if "HFLAB pornire" in text else "prepare", Path(model).name
    if PROC["p"] and PROC["p"].poll() not in (None, 0):
        return "error", Path(model).name
    return "off", ""


def is_model(value):
    """Cardul acesta este modelul din Unsloth (cel care se încarcă sau cel încărcat)?"""
    name = state()[1]
    return bool(name) and Path(str(value)).name == name.rsplit("/", 1)[-1]


def dismiss():
    """Închide mesajul despre pornirea eșuată."""
    if PROC["p"] and PROC["p"].poll() is not None:
        PROC["p"] = None


def _why():
    """Ultima eroare din jurnal, fără rânduri care pot conține cheia."""
    lines = [ln.strip() for ln in _log().splitlines() if "error" in ln.lower() and "key" not in ln.lower()]
    if any(x in " ".join(lines).lower() for x in ("does not fit", "out of memory")):
        return "Modelul nu încape acum pe placa video. Golește memoria din Dashboard sau alege un model mai mic."
    text = lines[-1] if lines else "Detalii în jurnalul server.log din folderul unsloth-studio."
    try:
        text = json.loads(text)["event"]
    except (ValueError, KeyError, TypeError):
        pass
    return text[-220:]


def bar():
    """Bara din „Modele instalate” și din Interfețe."""
    mode, model = state()
    if mode == "off":
        return ""
    title, note, detail, buttons = {
        "prepare": ("Unsloth", "pregătire…", f"Descarc pachetele paginii Unsloth ({SIZE}), doar prima dată.", ""),
        "loading": (f"Unsloth: {model}", "se încarcă…", "Pornesc serverul și încarc modelul pe placa video.", ""),
        "ready": (f"Model încărcat în Unsloth: {model}", "Gata",
                  "La prima deschidere a paginii Unsloth îți alegi o parolă locală.",
                  '<button type="button" data-op="chat">Deschide în chat</button>' + link()),
        "empty": ("Unsloth rulează fără model", "Pornit", "Modelul a fost scos din memorie.", link()),
        "error": (f"Unsloth: {model}", "S-a oprit", _why() if mode == "error" else "",
                  '<button type="button" data-op="forget">Închide</button>')}[mode]
    title = title.replace(model, model.split("__")[-1]) if model else title
    css = {"prepare": "loading", "empty": "ready"}.get(mode, mode)
    stop_it = "" if mode == "error" else '<button type="button" data-op="halt">Oprește</button>'
    return (f'<div class="loadBar" data-mode="{css}" data-face="unsloth" role="status"><div class="loadLine">'
            f'<b>{escape(title)}</b><span>{note}</span></div><div class="loadTrack"><i style="width:100%"></i></div>'
            f'<small>{escape(detail)}</small><div class="barLinks">{buttons}{stop_it}</div></div>')


# ----------------------------------------------------------------------------- chatul și oprirea
def connect():
    """(mesaj, vizibilitatea câmpurilor din Testare sau None dacă modelul e deja în chat)."""
    import gradio as gr
    from . import face_run, servers
    model = loaded()
    if not model:
        raise gr.Error("Unsloth nu are încă un model încărcat.", print_exception=False)
    obj = MODEL.get("obj") if MODEL.get("kind") == "openai" else None
    if obj and obj.get("url") == url() and obj.get("model") == model:
        return "", None
    if face_run._busy():
        raise gr.Error(f"Așteaptă: {face_run._busy()}.", print_exception=False)
    text, *views = servers.server_connect(url(), model, key())
    return text, views


def halt():
    """Oprește serverul pornit de aici și deconectează chatul de el."""
    from . import engine
    proc = process()
    if proc:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            for _ in range(75):  # întâi eliberează placa și își salvează datele
                if not _group(proc.pid):
                    break
                time.sleep(.2)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if PROC["p"]:
        PROC["p"].poll()
    PROC["p"] = None
    _record().unlink(missing_ok=True)
    SEEN.update(t=0.0, live=None, ref=None, name=None)
    if MODEL.get("kind") == "openai" and (MODEL.get("obj") or {}).get("url") == url():
        MODEL["owned"] = None
        engine.unload_model()
    return ""


def _group(pgid):
    """Mai sunt procese vii în grup? (modelul rulează într-un proces separat)"""
    if PROC["p"]:
        PROC["p"].poll()
    for p in psutil.process_iter(["status"]):
        try:
            if os.getpgid(p.pid) == pgid and p.info["status"] != psutil.STATUS_ZOMBIE:
                return True
        except (ProcessLookupError, PermissionError, psutil.Error):
            pass
    return False
