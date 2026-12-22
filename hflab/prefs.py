"""Preferințele interfeței, păstrate între reporniri (în hflab_config.json, cheia „ui”)."""
import library

DEFAULTS = {"model": None, "engine": None, "nctx": 0, "ngl": -1, "threads": None, "numa": None,
            "kv": "q8_0", "draft": "", "fmt": "", "size": "", "limit": 30}


def get(key, default=None):
    v = library.load_config().get("ui", {}).get(key)
    return v if v is not None else (default if default is not None else DEFAULTS.get(key))


def put(key, value):
    cfg = library.load_config()
    ui = cfg.setdefault("ui", {})
    if ui.get(key) == value:
        return
    ui[key] = value
    library.save_config(cfg)


def machine():
    """Recunoaște calculatorul: setările măsurate pe unul nu sunt bune pe altul."""
    import os
    import platform
    import psutil
    return f"{platform.node()} · {os.cpu_count()} fire · {round(psutil.virtual_memory().total / 2 ** 30)} GB"


def saver(key, cast=None):
    """Handler Gradio care salvează valoarea primită sub `key`."""
    def _save(v):
        put(key, cast(v) if (cast and v is not None) else v)
    return _save


# ----------------------------------------------------------------------------- notificări
_LAST = {}


def toast(key):
    """Handler pentru .change pe un mesaj Markdown: arată rezultatul/eroarea ca notificare în colț."""
    import gradio as gr

    def _t(text):
        text = (text or "").strip()
        if not text or _LAST.get(key) == text:
            return
        _LAST[key] = text
        # ultimul paragraf contează (mesajele care cresc pe parcurs au starea curentă la final)
        last = [p for p in text.split("\n\n") if p.strip()][-1].strip()
        line = last.splitlines()[0].replace("**", "").replace("`", "").strip()
        if len(line) > 180:
            line = line[:177] + "…"
        if line.startswith(("❌", "⚠️")):
            gr.Warning(line, duration=8)
        elif line.startswith(("✅", "🎯", "🗑️", "⏏️")) or line.startswith("Gata"):
            gr.Info(line, duration=4)
    return _t
