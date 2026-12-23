"""Când a fost folosit fiecare model și cât de repede merge pe fiecare interfață (în hflab_config.json)."""
import time

import app_manager as manager
from . import prefs
from .core import MODEL, MODELS_DIR


def mark(model):
    """Reține ziua ultimei folosiri; cheia e calea completă (sau „strata::…”)."""
    if not model:
        return
    key = str(model) if str(model).startswith("strata::") else str(MODELS_DIR / model)
    prefs.put("used", {**(prefs.get("used") or {}), key: time.strftime("%Y-%m-%d")})


def last_used(model):
    return (prefs.get("used") or {}).get(str(model))


def face():
    """Interfața în care rulează modelul din chat, sau None pentru motoarele din HF Lab."""
    if MODEL.get("owned") in manager.APPS:
        return MODEL["owned"]
    url = (MODEL.get("obj") or {}).get("url") if MODEL.get("kind") == "openai" else None
    from . import studio
    if url and url.rstrip("/") == studio.url().rstrip("/"):
        return "unsloth"
    return next((k for k in manager.APPS if url and manager.server_url(k) == url), None)


def note_speed(rate, tokens):
    """După un răspuns sau un benchmark; răspunsurile foarte scurte nu spun nimic despre viteză."""
    key = face()
    if key and rate and (tokens or 0) >= 20:
        prefs.put("speeds", {**(prefs.get("speeds") or {}), key: {
            "rate": round(float(rate), 1), "model": str(MODEL.get("name") or ""), "date": time.strftime("%Y-%m-%d")}})


def speed(key):
    return (prefs.get("speeds") or {}).get(key)
