"""Pornirea, oprirea și chatul de pe cardurile din Personalizare → Interfețe, plus modelul recomandat pentru fiecare."""
import math
import os
import re
import threading
import time
from html import escape

import app_manager as manager
import hf_apps
import library
from . import console, local, lora, prefs
from .core import MODEL, MODELS_DIR, api, human

FITS = "încape pe placă"


def _probe(key):
    return next((r for r in console.LAST if r[0] == key), None)


def online(key):
    """Modelele publicate de server la ultima verificare; None dacă nu răspunde."""
    probe = _probe(key)
    return None if not probe or probe[3] is None else [m for m in probe[3] if isinstance(m, str)]


# ----------------------------------------------------------------------------- alegerea modelului
def strata_best():
    """Varianta Strata potrivită pentru memoria acestui calculator (după cerințele din listă)."""
    vram, ram = (x / 2 ** 30 for x in local.mem_totals())
    if vram < 3.5 or ram < 15:
        return None
    size = "SQ-20" if vram >= 22 else "SQ-15" if vram >= 14 or (vram >= 11 and ram >= 30) else "SQ-10"
    return f"strata::inkling-2-mini::{size}"


def options(key):
    """[(etichetă, valoare)] — modelele publicate dacă serverul merge, altfel cele care pot fi pornite."""
    live = online(key)
    if live is not None:
        live = [m for m in live if not re.search(r"embed|bge-|minilm", m, re.I)]  # nu pot conversa
        return [(m.rsplit("/", 1)[-1] if m.startswith("/") else m, m) for m in live]
    need = manager.APPS.get(key, {}).get("needs_model")
    if need == "strata":
        best = strata_best()
        return [(f"{label} · {gb:g} GB" + (" · recomandat" if f"strata::{fam}::{size}" == best else ""),
                 f"strata::{fam}::{size}") for fam, size, label, gb, _ in manager.STRATA_MODELS]
    if need:
        from . import interfaces
        return [(label, str(MODELS_DIR / v)) for label, v in local.local_choices() if interfaces.fits(key, v)]
    return []


def chosen(key, choices):
    values = [v for _, v in choices]
    saved = (prefs.get("face_models") or {}).get(key)
    if saved in values:
        return saved
    if key == "strata" and strata_best() in values:
        return strata_best()
    return next((v for label, v in choices if FITS in label), values[0] if values else None)


def choose(key, model):
    """Ține minte modelul ales pe card."""
    if model in [v for _, v in options(key)]:
        prefs.put("face_models", {**(prefs.get("face_models") or {}), key: model})


# ----------------------------------------------------------------------------- butoanele de pe card
def _can_stop(key):
    app = manager.APPS[key]
    return bool(app.get("stop_cmd")) or (bool(app.get("start")) and manager.server_running(key))


def row(key):
    """Alegerea modelului și Pornește / Oprește / Chat."""
    from . import face_setup
    if key not in manager.APPS or not face_setup.installed(key) or face_setup.busy(key):
        return ""
    app, name = manager.APPS[key], escape(manager.APPS[key]["label"])

    def button(op, title, ask="", enabled=True):
        return (f'<button type="button" data-op="{op}" aria-label="{escape(title)} {name}"'
                + (f' data-ask="{escape(ask)}"' if ask else "") + ("" if enabled else " disabled") + f'>{escape(title)}</button>')

    if key == "openwebui":
        on = manager.server_running(key)
        return f'<div class="faceRun">{button("halt", "Oprește") if on else button("run", "Pornește")}</div>'
    live, choices = online(key), options(key)
    value, buttons = chosen(key, choices), ""
    if live is not None:
        buttons = button("chat", "Deschide în chat", enabled=bool(choices)) + (button("halt", "Oprește") if _can_stop(key) else "")
    elif manager.server_running(key):
        buttons = "" if app.get("gui") else button("halt", "Oprește")
    elif app.get("start_root"):
        buttons = button("run", "Pornește", "Confirmă: cere parola")
    elif app.get("start"):
        if app.get("needs_model") and not choices:
            return '<div class="faceRun"><small>Nu ai încă un model potrivit pentru pornire.</small></div>'
        ask = ""
        if key == "strata":
            from . import interfaces
            fam, size = value.split("::")[1:]
            if not interfaces.strata_ready(fam, size):
                gb = next(m[3] for m in manager.STRATA_MODELS if m[:2] == (fam, size))
                ask = f"Confirmă: descarcă {gb:g} GB"
        buttons = button("run", "Deschide aplicația" if app.get("gui") else "Pornește", ask)
    pick = ""
    if choices and buttons and (live is None or len(choices) > 1):
        pick = (f'<select data-op="model" aria-label="Model pentru {name}">' + "".join(
            f'<option value="{escape(v)}"{" selected" if v == value else ""}>{escape(label)}</option>'
            for label, v in choices) + "</select>")
    return f'<div class="faceRun">{pick}{buttons}</div>' if buttons else ""


def _busy():
    from . import chat, dialog, loading
    return ("se încarcă un model" if loading.STATE["state"] == "loading" else "se generează un răspuns" if chat.generating
            else "rulează Dialog AI" if dialog.RUN["running"] else "rulează o antrenare" if lora.running() else "")


def _model(key, model):
    values = [v for _, v in options(key)]
    return model if model in values else chosen(key, options(key))


def _plain(text):
    return re.sub(r"[*`]|^[❌⚠️ℹ️☝️]+\s*", "", text or "").strip()


def start(key, model=None):
    """Pornește serverul; întoarce o avertizare sau un text gol."""
    from . import interfaces, servers
    if key not in manager.APPS or not manager.find(key):
        return "Interfața nu este instalată."
    if key in ("llama.cpp", "strata", "vllm", "sglang") and _busy():
        return f"Nu am pornit nimic: {_busy()}."
    model = _model(key, model)
    if key == "strata":
        text = interfaces.strata_action(model)[0]
    elif key == "openwebui" or not manager.APPS[key].get("needs_model"):
        text = servers.mgr_action("start", [key], None, False)
    else:
        text = console.act(key, "start", model)
    started = text.startswith(("🟢", "⏳", "Pornire solicitată")) or not text
    return "" if started else _plain(text)


def stop(key):
    """Oprește serverul și deconectează chatul de el; întoarce o avertizare sau un text gol."""
    from . import engine
    if key not in manager.APPS or not _can_stop(key):
        return "Interfața nu poate fi oprită de aici."
    if key != "openwebui" and _busy():
        return f"Nu am oprit nimic: {_busy()}."
    text = manager.stop(key)
    url = manager.server_url(key)
    if url and MODEL.get("kind") == "openai" and (MODEL.get("obj") or {}).get("url") == url:
        MODEL["owned"] = None
        engine.unload_model()
    return "" if text.startswith("⏹️") else _plain(text)


def connect(key, model=None):
    """(mesaj, vizibilitatea câmpurilor din Testare sau None dacă modelul e deja în chat)."""
    import gradio as gr
    from . import servers
    if online(key) is None:
        raise gr.Error("Serverul nu răspunde încă.", print_exception=False)
    if MODEL.get("owned") == key:
        return "", None
    if _busy():
        raise gr.Error(f"Așteaptă: {_busy()}.", print_exception=False)
    text, *views = servers.server_connect(manager.server_url(key), _model(key, model), "")
    return text, views


def _answers(key):
    """Întreabă direct serverul care pornește, ca să treacă pe „Online” fără să aștepte verificarea de la 5 s."""
    label, url = manager.APPS[key]["label"], manager.server_url(key)
    if not url or hf_apps.server_models(url, timeout=.4) is None:
        return False
    console.LAST[:] = [r for r in console.LAST if r[0] != key] + [console._probe((label, url))]
    return True


def progress():
    """Serverele care pornesc acum sau care s-au oprit cu eroare, cu ultimul rând din jurnal."""
    out = []
    for key, proc in list(manager.SERVERS.items()):
        app = manager.APPS.get(key)
        if not app or app.get("gui") or key == "openwebui" or online(key) is not None:
            continue
        code = proc.poll()
        if code == 0 or (code is None and _answers(key)):
            continue
        lines = [ln for ln in manager.server_log(key, 5).splitlines() if ln.strip()]
        line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", lines[-1]).strip() if lines else ""
        mode, note = ("loading", "pornește…") if code is None else ("error", "S-a oprit")
        stop_it = (f'<button type="button" data-op="halt" data-face="{escape(key)}">Oprește</button>'
                   if code is None else "")
        out.append(f'<div class="loadBar" data-mode="{mode}"><div class="loadLine"><b>{escape(app["label"])}</b>'
                   f'<span>{note}</span></div><div class="loadTrack"><i style="width:100%"></i></div>'
                   f'<small>{escape(line[-180:])}</small>{stop_it}</div>')
    return "".join(out)


# ----------------------------------------------------------------------------- modelul recomandat
TIP = {"t": 0.0, "gguf": None, "busy": False}  # {"repo", "file", "size"} pentru interfețele GGUF
Q4 = re.compile(r"Q4_K_M\.gguf$", re.I)


def best_gguf():
    """Cel mai mare model de conversație popular care încape pe placă, cu fișierul lui Q4_K_M."""
    from . import recommend
    vram = local.mem_totals()[0]
    ranked = []
    for r, repo in recommend.recommend(8):
        billions = float(re.match(r"[\d.]+", r[2]).group())
        if r[0] in ("Conversație", "Imagini + text") and (FITS in r[4] if vram else billions <= 9):
            ranked.append((round(math.log2(billions)), int(r[5].replace(".", "")), repo))
    for *_, repo in sorted(ranked, reverse=True)[:5]:
        for f in api().model_info(repo, files_metadata=True).siblings or []:
            if Q4.search(f.rfilename) and "mmproj" not in f.rfilename.lower() and not library.SHARD.search(f.rfilename):
                return {"repo": repo, "file": f.rfilename, "size": f.size or 0}
    return None


def prepare_tips():
    """Caută recomandarea în fundal, cel mult o dată la 6 ore (sau la 10 minute, dacă nu a mers)."""
    if TIP["busy"] or time.time() - TIP["t"] < (6 * 3600 if TIP["gguf"] else 600):
        return
    TIP["busy"] = True

    def work():
        try:
            TIP["gguf"] = best_gguf() or TIP["gguf"]
        except Exception:
            pass  # fără internet: cardurile rămân fără recomandare
        finally:
            TIP.update(t=time.time(), busy=False)
    threading.Thread(target=work, daemon=True).start()


def _norm(text):
    return "".join(c for c in str(text).lower() if c.isalnum())


def tip(key):
    """{"name", "size", "repo", "file", "have", "how"} sau None. how: "pull" (Ollama), "files" (în HF Lab), "see"."""
    if key == "strata":
        best = strata_best()
        row_ = next((m for m in manager.STRATA_MODELS if best and best.endswith(f"{m[0]}::{m[1]}")), None)
        if not row_:
            return None
        from . import interfaces
        return {"name": row_[2], "size": row_[3] * 2 ** 30, "have": interfaces.strata_ready(*row_[:2]), "how": ""}
    from . import face_setup
    if key in face_setup.NEW_GPU:
        if not lora.unsloth_supported()[0]:
            return None
        gb = local.mem_totals()[0] / 2 ** 30
        repo = lora.recommend_choices()[1] if key == "unsloth" else next(
            (r for r, p, _ in reversed(lora.RECOMMENDED) if p * 2.2 + 1.2 < gb * .9), None)
        if not repo:
            return None
        size = next(p for r, p, _ in lora.RECOMMENDED if r == repo) * 2e9
        have = (MODELS_DIR / repo.replace("/", "__") / "config.json").exists()
        return {"name": repo.split("/")[-1], "repo": repo, "file": None, "size": size, "have": have, "how": "files"}
    best = TIP["gguf"]
    if not best or key == "":
        return None
    how = ("pull" if key in ("ollama", "openwebui") and manager.find("ollama") else
           "files" if key in ("llama.cpp", "openwebui") else "see")
    name = best["repo"].split("/")[-1].removesuffix("-GGUF")
    names = online("ollama") or [] if how == "pull" else [text for pair in local.local_choices() for text in pair]
    have = any(_norm(name) in _norm(n) for n in names)  # și „qwen3.5:9b” din Ollama e tot Qwen3.5-9B
    return {"name": name, **best, "have": have, "how": how}


def tip_row(key):
    from . import downloads
    best = tip(key)
    if not best:
        return ""
    action = ""
    pulling = manager.JOB["status"] == "running" and manager.JOB["action"] == "Descărcare model"
    if best["have"]:
        action = "<i>îl ai deja</i>"
    elif best["how"] == "see":
        action = '<button type="button" data-op="see">Vezi</button>'
    elif best["how"] and (pulling if best["how"] == "pull" else downloads.DL["status"] == "running"
                          and downloads.DL["repo"] == best["repo"]):
        action = "<i>se descarcă…</i>"
    elif best["how"]:
        action = (f'<button type="button" data-op="get" data-ask="Confirmă {human(best["size"])}"'
                  f' aria-label="Descarcă {escape(best["name"])}">Descarcă</button>')
    return (f'<div class="faceTip"><span>Recomandat aici: <b>{escape(best["name"])}</b> · {human(best["size"])}</span>'
            f'{action}</div>')


def get_model(key):
    """Descarcă modelul recomandat: direct în Ollama sau în biblioteca HF Lab. Întoarce (reușit?, mesaj)."""
    from . import downloads, ollama
    best = tip(key)
    if not best or best["have"] or best["how"] not in ("pull", "files"):
        return False, "Nu este nimic de descărcat."
    if best["how"] == "files":
        text = downloads.start_download(best["repo"], [best["file"]] if best["file"] else [], prefs_dest())
        return text.startswith(("⏳", "➕")), _plain(text)
    if online("ollama") is None:
        return False, "Pornește întâi Ollama."
    name = f"hf.co/{best['repo']}:Q4_K_M"
    env = dict(os.environ, OLLAMA_HOST=ollama.api_url().removeprefix("http://"))
    text = manager.start_job("ollama", "Descărcare model", lambda: manager.run(["ollama", "pull", name], env=env))
    return text.startswith("⏳"), _plain(text)


def prefs_dest():
    """Destinația aleasă ultima dată în „Caută modele”, dacă mai există."""
    dest = library.load_config().get("download_dest") or ""
    return dest if dest and os.path.isdir(dest) else ""
