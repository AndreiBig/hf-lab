"""Instalarea interfețelor din Personalizare → Interfețe: butonul de pe card, progresul și anularea."""
import os
import signal
import time
from html import escape

import app_manager as manager
from . import lora, webui

SIZES = {"unsloth": "~6,5 GB"}
DETAILS = {
    "unsloth": "Instalat într-un mediu Python separat, fără să atingă aplicația. Apoi: Antrenare → motorul Unsloth.",
    "strata": "Instalat doar în folderul tău, cu verificarea sumei de control. "
              "Modelul (de la 12 GB) îl alegi apoi pe card.",
    "openwebui": "Se deschide doar de pe acest calculator. La prima deschidere îți faci un cont local.",
}
NEW_GPU = ("unsloth", "vllm", "sglang")  # cer o placă NVIDIA cu CC 7.0+ (P5000 are 6.1)
UPDATABLE = ("strata", "unsloth", "openwebui", "jan", "llama.cpp")
ACTIONS = ("Instalare", "Actualizare", "Dezinstalare", "Revenire", "Descărcare model", "Copiere model")
CHANGES = ACTIONS[:4]  # cele care schimbă aplicația însăși
DONE = {"Instalare": "Instalat", "Actualizare": "Actualizat", "Descărcare model": "Model descărcat",
        "Copiere model": "Model copiat", "Dezinstalare": "Dezinstalat", "Revenire": "Versiunea veche e din nou activă"}
SHOW_DONE = 30  # secunde cât rămâne pe ecran mesajul de reușită
_ENDED = {}  # (cheie, rulare) → momentul când am văzut că s-a terminat


def can(key):
    return key == "unsloth" or key in manager.APPS


def installed(key):
    return bool(lora.unsloth_python() if key == "unsloth" else manager.find(key))


def _name(key):
    return "Unsloth" if key == "unsloth" else manager.APPS[key]["label"]


def busy(key):
    if key == "unsloth":
        p = lora.INSTALL["proc"]
        return bool(p and p.poll() is None)
    return manager.JOB["status"] == "running" and manager.JOB["app"] == key and manager.JOB["action"] in CHANGES


def new_version(key):
    """Versiunea nouă, doar dacă e mai mare decât cea instalată (verificată în fundal, la 6 ore)."""
    return manager.update_available(key) if key in UPDATABLE else None


def button(key):
    """Butonul de pe card. Prima apăsare arată mărimea descărcării (data-ask), a doua pornește instalarea."""
    if not can(key):
        return ""
    have = installed(key)
    new = new_version(key) if have else None
    if have and not new:
        return ""
    if key == "openwebui" and not have and webui.current_url():
        return ""  # ai deja un Open WebUI pornit altfel; nu punem încă unul lângă el
    title = f"Actualizează la {new}" if have else "Instalează"
    size = SIZES.get(key) or manager.APPS[key]["size"].split(" + ")[0]
    ask = f"Confirmă: {'până la ' if have else ''}{size}"
    if key in NEW_GPU and not lora.unsloth_supported()[0]:
        other = "motorul Standard din Antrenare" if key == "unsloth" else "llama.cpp sau Ollama"
        return f'<div class="faceSetup"><small>Nu merge pe placa acestui calculator. Folosește {other}.</small></div>'
    if key != "unsloth" and manager.APPS[key]["root"]:
        ask += " · cere parola"
    if busy(key):
        return '<div class="faceSetup"><button type="button" disabled>Se lucrează…</button></div>'
    return (f'<div class="faceSetup"><button type="button" data-op="install" data-ask="{escape(ask)}"'
            f' aria-label="{title} {escape(_name(key))}">{title}</button></div>')


def install(key):
    """Pornește instalarea sau actualizarea în fundal; întoarce o avertizare sau un text gol."""
    import gradio as gr
    if not can(key):
        raise gr.Error("Interfață necunoscută.", print_exception=False)
    if busy(key):
        return "Instalarea rulează deja."
    have = installed(key)
    if key in NEW_GPU and not lora.unsloth_supported()[0]:
        return f"Nu am instalat {_name(key)}: cere o placă NVIDIA RTX 20xx sau mai nouă (CC 7.0+)."
    if key == "unsloth":
        if lora.running():
            return "Așteaptă să se termine antrenarea, apoi actualizează Unsloth."
        text = lora.unsloth_install()
        return text if (text or "").startswith("⚠️") else ""
    if have and key not in UPDATABLE:
        return f"{_name(key)} este deja instalat."
    if have:
        from . import interfaces
        if key == "strata" and (interfaces.strata_online() or manager.server_running(key)):
            return "Strata rulează acum. Oprește-o de pe card, apoi actualizează."
        if key == "llama.cpp" and manager.server_running(key):
            return "llama.cpp are un model încărcat. Golește modelul din Dashboard, apoi actualizează."
        text = manager.update(key)
    else:
        text = manager.install(key)
    return "" if text.startswith("⏳") else text


def extras(key):
    """Rândul discret de jos: revenirea la versiunea veche și dezinstalarea."""
    if not can(key) or not installed(key) or busy(key):
        return ""
    old = manager.previous_version(key)
    back = f'<button type="button" data-op="back" data-ask="Confirmă: {escape(old)}">Revino la {escape(old)}</button>' if old else ""
    root = key != "unsloth" and manager.APPS[key]["root"]
    ask = "Confirmă: cere parola" if root else "Confirmă dezinstalarea"
    return (f'<div class="faceMore">{back}<button type="button" data-op="remove" data-ask="{ask}"'
            f' aria-label="Dezinstalează {escape(_name(key))}">Dezinstalează</button></div>')


def _occupied(key):
    from . import face_run, interfaces, studio
    if manager.JOB["status"] == "running":
        return "rulează altă instalare"
    if key == "unsloth" and studio.process():
        return "pagina Unsloth rulează; oprește-o întâi"
    if key == "strata" and interfaces.strata_online():
        return "Strata rulează; oprește-o întâi"
    if key != "openwebui" and key in manager.APPS and manager.server_running(key):
        return f"{_name(key)} rulează; oprește-l întâi"
    return face_run._busy()


def back(key):
    why = _occupied(key)
    text = f"Nu am schimbat nimic: {why}." if why else manager.go_back(key)
    return "" if text.startswith("⏳") else text


def remove(key):
    """Dezinstalează aplicația; modelele, conturile și conversațiile rămân. Întoarce o avertizare sau un text gol."""
    if not can(key) or not installed(key):
        return "Interfața nu este instalată."
    why = "se instalează acum" if busy(key) else _occupied(key)
    if why:
        return f"Nu am dezinstalat nimic: {why}."
    if key == "unsloth":
        lora.unsloth_uninstall()
        lora.INSTALL["proc"] = None
        return ""
    text = manager.uninstall(key)
    return "" if text.startswith("⏳") else text


def cancel(key):
    if not busy(key):
        return
    if key == "unsloth":
        try:
            os.killpg(lora.INSTALL["proc"].pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        manager.cancel_job()


def _state(key):
    """(mod, procent, ultimul rând din jurnal, identificatorul rulării) sau None."""
    if key == "unsloth":
        p = lora.INSTALL["proc"]
        if not p:
            return None
        try:
            lines = (lora.unsloth_dir() / "instalare.log").read_text(errors="replace").strip().splitlines()
        except OSError:
            lines = []
        code = p.poll()
        mode = "loading" if code is None else "ready" if code == 0 else "error"
        return mode, None, "Anulat." if code and (code < 0 or code == 143) else (lines or [""])[-1], p.pid
    job = manager.JOB
    if job["app"] != key or job["action"] not in ACTIONS or job["status"] == "idle":
        return None
    mode = {"running": "loading", "done": "ready"}.get(job["status"], "error")
    return mode, job["progress"], (job["log"] or [""])[-1], job["seq"]


def progress():
    """Bara cu instalările în curs, reușite de curând sau eșuate."""
    out = []
    for key in dict.fromkeys(("unsloth", manager.JOB["app"])):
        state = _state(key) if key and can(key) else None
        if not state:
            continue
        mode, pct, line, run = state
        if mode == "ready" and time.monotonic() - _ENDED.setdefault((key, run), time.monotonic()) > SHOW_DONE:
            continue
        note = {"loading": f"{pct:.0f}%" if pct is not None else "în lucru…", "ready": DONE.get(manager.JOB["action"], "Instalat") if key != "unsloth" else "Instalat",
                "error": "Neterminat"}[mode]
        width = pct if mode == "loading" and pct is not None else 100
        detail = line[-180:]
        if mode == "ready":
            detail = DETAILS.get(key, "") if key == "unsloth" or manager.JOB["action"] in CHANGES[:2] else ""
        stop = (f'<button type="button" data-op="cancel" data-face="{escape(key)}">Anulează</button>'
                if mode == "loading" else "")
        out.append(f'<div class="loadBar" data-mode="{mode}"><div class="loadLine"><b>{escape(_name(key))}</b>'
                   f'<span>{note}</span></div><div class="loadTrack"><i style="width:{width:.0f}%"></i></div>'
                   f'<small>{escape(detail)}</small>{stop}</div>')
    return "".join(out)
