"""Bara de încărcare din Testare / Chat AI și golirea modelelor încărcate."""
import time
from html import escape

import app_manager
from .core import MODEL

STATE = {"state": "idle", "name": "", "t0": 0.0, "est": 5.0, "pct": 0.0, "desc": "", "took": None, "error": ""}
CARD_SERVERS = ("llama.cpp", "vllm", "sglang")


class Track:
    """Se comportă ca gr.Progress, dar păstrează și progresul pentru bara vizibilă din orice pagină."""
    def __init__(self, progress=None):
        self.progress = progress

    def __call__(self, value, desc=None, **kw):
        STATE.update(pct=float(value or 0), desc=desc or STATE["desc"])
        if callable(self.progress):
            self.progress(value, desc=desc, **kw)


def begin(name, est):
    STATE.update(state="loading", name=name, t0=time.time(), est=max(3.0, est), pct=0.0,
                 desc="Pregătesc memoria…", took=None, error="")


def end(error=""):
    STATE.update(state="error" if error else "done", took=time.time() - STATE["t0"], error=error)


def reset():
    if STATE["state"] != "loading":
        STATE.update(state="idle", error="", took=None)


def percent():
    """Estimare după mărimea modelului și viteza discului; 100% apare doar când modelul chiar a răspuns."""
    by_time = (time.time() - STATE["t0"]) / STATE["est"]
    return int(100 * min(0.95, max(STATE["pct"], by_time)))


def html():
    from .engine import short_name
    if STATE["state"] == "loading":
        pct, mode = percent(), "loading"
        title, note = f"Se încarcă {STATE['name']}", f"~{pct}% · {int(time.time() - STATE['t0'])} s"
        detail = STATE["desc"]
    elif MODEL.get("kind"):
        name = short_name(MODEL["name"])
        pct, mode, title, detail = 100, "ready", f"Model încărcat: {name}", MODEL.get("device") or ""
        same = STATE["state"] == "done" and STATE["name"] == name
        note = f"Gata în {STATE['took']:.1f} s" if same else "Gata"
    elif STATE["state"] == "error":
        pct, mode, title, note = 100, "error", f"{STATE['name']} nu s-a încărcat", "Eroare"
        detail = STATE["error"]
    else:
        pct, mode, title, note = 0, "idle", "Niciun model încărcat", ""
        detail = "Alege un model și apasă „Încarcă modelul”."
    return (f'<div class="loadBar" data-mode="{mode}"><div class="loadLine" role="status"><b>{escape(title)}</b>'
            f'<span>{escape(note)}</span></div><div class="loadTrack" role="progressbar" aria-label="Încărcarea modelului"'
            f' aria-valuemin="0" aria-valuemax="100" aria-valuenow="{pct}"><i style="width:{pct}%"></i></div>'
            f'<small>{escape(detail)}</small></div>')


def tick(old):
    import gradio as gr
    new = html()
    return (gr.skip(), gr.skip()) if new == old else (new, new)


# ----------------------------------------------------------------------------- golire
def held():
    """Ce ține acum modele în memorie (nume scurte, pentru butonul din Dashboard)."""
    from . import compare, console, dialog, engine, status
    out = [engine.short_name(MODEL["name"])] if MODEL.get("kind") else []
    out += [f"Comparație {s}: {v['name']}" for s, v in compare.CMP.items() if v]
    out += [f"Dialog {s}: {p['name']}" for s, p in dialog.PART.items() if p and p.get("owned")]
    active = MODEL.get("name") if MODEL.get("kind") else None  # chatul poate folosi chiar modelul din Ollama / Strata
    out += [f"Ollama: {n}" for n, _ in status.ollama_loaded() if n != active]
    out += [f"{r[1]}: {m}" for r in console.LAST if r[0] in CARD_SERVERS and r[5] and MODEL.get("owned") != r[0]
            for m in (r[3] or []) if m != active]
    from . import studio
    if studio.process() and studio.loaded() != active:
        out.append(f"Unsloth: {studio.loaded() or 'pagina'}")
    out += [f"Strata: {m}" for r in console.LAST if r[0] == "strata" for m in (r[3] or []) if m != active]
    return out


def free_all():
    """Scoate din memorie modelele din HF Lab, Comparație, Dialog AI, Ollama și Strata. Fișierele rămân pe disc."""
    from . import chat, compare, console, dialog, engine, lora, ollama, status
    busy = ("se încarcă un model" if STATE["state"] == "loading" else "se generează un răspuns" if chat.generating
            else "rulează Dialog AI" if dialog.RUN["running"] else "rulează o antrenare" if lora.running() else "")
    if busy:
        return f"⚠️ Nu am golit nimic: {busy}. Așteaptă să termine sau oprește activitatea."
    done, failed = [], []
    if MODEL.get("kind"):
        done.append(engine.short_name(MODEL["name"]))
    engine.unload_model()
    for side in compare.CMP:
        if compare.CMP[side]:
            done.append(f"Comparație {side}")
            compare.cmp_stop(side)
    for key in CARD_SERVERS:  # pornite de pe cardul interfeței, nu din Testare
        if app_manager.server_running(key):
            (done if app_manager.stop(key).startswith("⏹️") else failed).append(app_manager.APPS[key]["label"])
            console.LAST[:] = [r for r in console.LAST if r[0] != key]
    if any(p and p.get("owned") for p in dialog.PART.values()):
        done.append("Dialog AI")
        dialog.unload_models()
    from . import studio
    if studio.process():
        studio.halt()
        done.append("Unsloth")
    names = [n for n, _ in ollama.loaded()]
    if names:
        ollama.unload(names)
        for _ in range(20):  # memoria se eliberează în 1–3 s
            left = {n for n, _ in ollama.loaded()} & set(names)
            if not left:
                break
            time.sleep(0.5)
        done += [f"Ollama {n}" for n in names if n not in left]
        failed += [f"Ollama {n}" for n in names if n in left]
    status._OLLAMA["t"] = 0
    import hf_apps
    if app_manager.find("strata") and hf_apps.server_models(app_manager.server_url("strata"), timeout=1) is not None:
        (done if app_manager.stop("strata").startswith("⏹️") else failed).append("Strata")
        console.LAST[:] = [r for r in console.LAST if r[0] != "strata"]
    if failed:
        return "⚠️ Nu s-a putut goli: " + ", ".join(failed) + ("." if not done else f". Golit: {', '.join(done)}.")
    return f"✅ Memorie golită: {', '.join(done)}." if done else "Niciun model încărcat."
