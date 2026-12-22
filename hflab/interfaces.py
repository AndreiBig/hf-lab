"""Interfețele în care pot rula modelele (Interfețe) și filtrarea bibliotecii după ele."""
import json
import re
from html import escape

import app_manager as manager
import hf_apps
import library
from . import console, face_run, face_setup, local, lora, prefs, studio, webui
from .core import CHAT_TASKS, MODELS_DIR

# cheie → (nume, ce modele poate rula, tipul de compatibilitate)
FACES = {
    "": ("Toate modelele", "Fără filtru: tot ce ai în bibliotecă", "all"),
    "openwebui": ("Open WebUI", "GGUF, prin Ollama sau prin llama.cpp din HF Lab", "gguf"),
    "ollama": ("Ollama", "GGUF într-un singur fișier; cele care nu sunt încă în Ollama trebuie importate", "gguf1"),
    "llama.cpp": ("llama.cpp", "Orice model GGUF, inclusiv împărțit în mai multe fișiere", "gguf"),
    "strata": ("Strata", "Modelele proprii Strata: MoE mari pe placă, RAM și SSD", "strata"),
    "unsloth": ("Unsloth", "Antrenare și chat: modele Transformers, necomprimate", "train"),
    "lmstudio": ("LM Studio", "Modele GGUF", "gguf"),
    "jan": ("Jan", "Modele GGUF", "gguf"),
    "vllm": ("vLLM", "Modele de chat Transformers", "hf"),
    "sglang": ("SGLang", "Modele de chat Transformers", "hf"),
    "docker-model-runner": ("Docker Model Runner", "GGUF și modele de chat Transformers", "gguf+hf"),
    "lemonade": ("Lemonade", "Modele GGUF", "gguf"),
}


def current():
    key = prefs.get("interface") or ""
    return key if key in FACES else ""


def _hf_chat(path):
    try:
        cfg = json.loads((path / "config.json").read_text())
    except (OSError, ValueError):
        return False
    return ("CausalLM" in " ".join(cfg.get("architectures") or []) and local.detect_task(path) in CHAT_TASKS
            and not local.missing_weights(path))


def fits(key, value):
    """Poate interfața `key` să ruleze modelul local `value`?"""
    kind = FACES[key][2]
    if kind == "all":
        return True
    path = MODELS_DIR / value
    if path.suffix.lower() == ".gguf":
        return kind in ("gguf", "gguf+hf") or (kind == "gguf1" and not library.SHARD.search(path.name))
    if kind == "train":
        return path.is_dir() and bool(lora._is_trainable(path))
    return kind in ("hf", "gguf+hf") and _hf_chat(path)


def strata_ready(family, size):
    data = manager.STRATA_DATA / "Strata-data"
    return (data / "packs" / f"{family}-{size.lower()}").is_dir() and (data / "models" / family).is_dir()


def counts(values):
    """Câte modele de pe calculator merg cu fiecare interfață."""
    out = {key: sum(fits(key, v) for v in values) for key in FACES}
    out["strata"] = sum(strata_ready(fam, size) for fam, size, *_ in manager.STRATA_MODELS)
    return out


def state(key):
    """(pornit?, text) — din ultima verificare a serverelor, fără cereri noi."""
    if key == "":
        return True, "HF Lab"
    if key == "openwebui":
        url = webui.current_url()
        have = bool(manager.find(key))
        return bool(url), ("Pornit · :" + url.rsplit(":", 1)[-1] if url else "Oprit" if have else "Neinstalat")
    if face_setup.can(key) and face_setup.busy(key):
        removing = key != "unsloth" and manager.JOB["action"] == "Dezinstalare"
        return False, "Se dezinstalează…" if removing else "Se instalează…"
    if key == "unsloth":
        if lora.running():
            return True, "Antrenare în curs"
        mode = studio.state()[0]
        if mode in ("ready", "empty", "loading", "prepare"):
            return True, {"ready": "Online · 1 model", "empty": "Online · fără model"}.get(mode, "Pornește…")
        ready = bool(lora.unsloth_python())
        return ready, "Instalat" if ready else "Neinstalat"
    probe = next((r for r in console.LAST if r[0] == key), None)
    if not probe:
        return False, "Se verifică…"
    models, installed, managed = probe[3:6]
    if models is not None:
        return True, "Online · " + ("1 model" if len(models) == 1 else f"{len(models)} modele")
    return False, "Pornește…" if managed else "Oprit" if installed or face_setup.installed(key) else "Neinstalat"


def _card(key, chosen, number):
    name, what, _ = FACES[key]
    up, status = state(key)
    beam, hologram = console._hologram(key or "hflab")
    picked = key == chosen
    second = ""
    if key == "openwebui" and up:
        second = (f'<a href="{escape(webui.current_url())}" target="_blank" rel="noopener noreferrer">Deschide ↗</a>')
    elif key == "unsloth" and up:
        second = ('<button type="button" data-op="train">Antrenare</button>'
                  + (studio.link("Deschide ↗") if studio.state()[0] in ("ready", "empty") else ""))
    elif key == "strata" and up:
        second = strata_link("Deschide ↗")
    elif key in manager.APPS and manager.server_url(key):
        second = '<button type="button" data-op="server">Server</button>'
    more = face_run.tip_row(key) + face_setup.extras(key)
    if more:
        more = f'<details class="faceFold"><summary aria-label="Mai multe: {escape(name)}">Mai multe</summary>{more}</details>'
    return f'''<article class="faceCard" data-face="{escape(key)}" data-up="{int(up)}" data-picked="{int(picked)}"
        style="--beam:{beam}">
        <button type="button" class="facePick" data-op="pick" aria-pressed="{str(picked).lower()}">
          {hologram}<strong>{escape(name)}</strong><small class="faceState">{escape(status)}</small>
          <span>{escape(what)}</span></button>
        <div class="faceRow"><button type="button" data-op="models">Modele · {number}</button>{second}</div>
        {face_run.row(key)}{face_run.speed_row(key)}{face_setup.button(key)}{more}</article>'''


def html():
    chosen = current()
    number = counts([v for _, v in local.local_choices()])
    return f'''<div class="paletteIntro"><small>HF LAB &nbsp; / &nbsp; SERVERE ȘI APLICAȚII</small><h1>Interfețe</h1>
        <p>Alege interfața cu care lucrezi. Pagina „Modele instalate” arată apoi doar modelele pe care le poate rula,
        iar căutarea se filtrează la fel. Instalarea, pornirea și chatul sunt direct pe card.</p></div>
        <div class="faceGrid">{"".join(_card(k, chosen, number[k]) for k in FACES)}</div>'''


def refresh(old):
    """Redesenează cardurile doar când s-a schimbat ceva (altfel s-ar pierde focusul la fiecare verificare)."""
    import gradio as gr
    new = html()
    return (gr.skip(), gr.skip()) if new == old else (new, new)


def follow(old_cards, old_bar):
    """Urmărește instalările: bara în fiecare secundă, cardurile doar când se schimbă starea lor."""
    import gradio as gr
    bar = face_run.question() + face_setup.progress() + face_run.progress()
    if bar == old_bar:
        return (gr.skip(),) * 4
    modes = [re.findall(r'data-mode="\w+"', b or "") for b in (bar, old_bar)]
    if modes[0] == modes[1]:  # s-a schimbat doar rândul din jurnal
        return gr.skip(), gr.skip(), bar, bar
    return *refresh(old_cards), bar, bar


def search_filters(key, before=""):
    """(aplicație, format, tip) pentru „Caută modele”. Unsloth antrenează doar modele Transformers de chat."""
    import gradio as gr
    if key == "unsloth":
        return "", "safetensors", "text-generation"
    app = {"openwebui": "ollama"}.get(key, key)
    reset = before == "unsloth"
    return app, "" if reset else gr.update(), "(oricare)" if reset else gr.update()


def pick(key):
    """Salvează interfața aleasă; întoarce filtrele de căutare potrivite."""
    if key not in FACES:
        import gradio as gr
        raise gr.Error("Interfață necunoscută.")
    before = current()
    prefs.put("interface", key)
    return search_filters(key, before)


# ----------------------------------------------------------------------------- biblioteca filtrată
def banner(key):
    if not key:
        return ""
    return (f'<div class="faceFilter"><span>Interfață: <b>{escape(FACES[key][0])}</b> · {escape(FACES[key][1])}</span>'
            '<button data-op="allmodels">Arată toate</button></div>')


def _norm(text):
    return "".join(c for c in str(text).lower() if c.isalnum())


def strata_online():
    """Modelul publicat acum de Strata, sau None dacă nu rulează."""
    models = hf_apps.server_models(manager.server_url("strata"), timeout=1.2)
    return models[0] if models else None


def strata_page():
    """Pagina proprie Strata (chat și monitor), disponibilă doar cât rulează serverul."""
    return manager.server_url("strata").removesuffix("/").removesuffix("/v1") + "/"


def strata_link(title="Pagina Strata ↗"):
    return f'<a href="{escape(strata_page())}" target="_blank" rel="noopener noreferrer">{escape(title)}</a>'


def strata_starting():
    """Modelul Strata care se încarcă acum („strata::familie::mărime”), sau None."""
    proc = manager.SERVERS.get("strata")
    if not proc or proc.poll() is not None or face_run.online("strata") is not None:
        return None
    args = list(proc.args)
    try:
        return f'strata::{args[args.index("--family") + 1]}::{args[args.index("--model") + 1]}'
    except (ValueError, IndexError):
        return None


def strata_loaded():
    """(valoarea din listă sau None, numele de afișat) pentru modelul încărcat în Strata; None dacă nu rulează."""
    models = face_run.online("strata")
    if not models:
        return None
    for fam, size, label, *_ in manager.STRATA_MODELS:
        if _norm(fam + size) == _norm(models[0]):
            return f"strata::{fam}::{size}", label
    return None, models[0]


def library_bar():
    """Bara de sus din „Modele instalate”: întrebarea despre memorie, pornirea, apoi modelul încărcat în Strata."""
    bar = face_run.question() + face_run.progress()
    ready = strata_loaded()
    if ready:
        bar += (f'<div class="loadBar" data-mode="ready" data-face="strata" role="status"><div class="loadLine">'
                f'<b>Model încărcat în Strata: {escape(ready[1])}</b><span>Gata</span></div>'
                f'<div class="loadTrack"><i style="width:100%"></i></div><div class="barLinks">'
                f'<button type="button" data-op="chat">Deschide în chat</button>{strata_link()}'
                f'<button type="button" data-op="halt">Oprește</button></div></div>')
    return bar


def follow_library(old_bar, old_state):
    """Ține la zi bara din „Modele instalate”; cardurile se redesenează doar când se schimbă starea Strata."""
    import gradio as gr
    from . import hud
    bar = library_bar()
    face = current()
    now = f"{strata_starting()} {strata_loaded()}" if face == "strata" else str(studio.state()) if face == "unsloth" else ""
    new = (bar, bar) if bar != old_bar else (gr.skip(), gr.skip())
    return *new, *((hud.cards(), now) if now != old_state else (gr.skip(), gr.skip()))


def strata_cards():
    from .hud import family_mark, glyph
    loaded, starting = (strata_loaded() or (None,))[0], strata_starting()
    out = []
    for fam, size, label, gb, fit in manager.STRATA_MODELS:
        value = f"strata::{fam}::{size}"
        ready, active, loading = strata_ready(fam, size), value == loaded, value == starting
        text = "Pornește" if ready else f"Descarcă și pornește · {gb:g} GB"
        stop = '<button data-op="stratahalt">Oprește</button>'
        buttons = (f'<button data-op="stratachat">{glyph("play")} Chat</button>{strata_link("Strata ↗")}{stop}' if active else
                   f'<button disabled>Se încarcă…</button>{stop}' if loading else
                   f'<button data-op="strata">{glyph("play")} {text}</button>')
        kind = "code" if fam == "coder" else "chat"
        out.append(f'''<article class="unit {kind}" data-model="{value}" data-size="{gb * 1e9:.0f}"
            data-place="local" data-name="{escape(label)}" data-missing="{int(not ready)}">
            <div class="art"><div class="sigil">{family_mark(label, kind)}</div>
            <span>{"Cod" if kind == "code" else "Conversație"}</span><small>STRATA</small></div>
            <div class="unitBody"><div class="availability"><i></i>{"Încărcat, răspunde" if active else "Se încarcă…" if loading else "Descărcat" if ready
            else "Nedescărcat"}</div><div class="unitTitle">{escape(label)}</div>
            <div class="specs"><span>Strata</span><span>~{gb:g} GB</span></div>
            <div class="fit">{escape(fit)}</div>
            <div class="commands">{buttons}</div></div></article>''')
    return out


def unsloth_card(value, page):
    """Cardul obișnuit, cu starea și butoanele paginii Unsloth. Neschimbat unde Unsloth nu poate porni modelul."""
    from .hud import glyph
    if not studio.available() or 'data-missing="1"' in page:
        return page
    mode = studio.state()[0] if studio.is_model(value) else "off"
    stop = '<button data-op="unslothhalt">Oprește</button>'
    if mode == "ready":
        text, buttons = "Încărcat, răspunde", (f'<button data-op="unslothchat">{glyph("play")} Chat</button>'
                                               f'{studio.link("Unsloth ↗")}{stop}')
    elif mode in ("prepare", "loading"):
        text, buttons = "Se încarcă…", f'<button disabled>Se încarcă…</button>{stop}'
    else:
        ask = "" if studio.ready() else f' data-ask="Confirmă: descarcă {studio.SIZE}"'
        start = f'<button data-op="unsloth"{ask}>{glyph("play")} Pornește</button>'
        return page.replace('<div class="commands">', '<div class="commands">' + start, 1).replace(
            f'<button data-op="runmodel">{glyph("play")} Testează</button>', '<button data-op="runmodel">Testează</button>', 1)
    page = re.sub(r'(<div class="availability"><i></i>)[^<]*', lambda m: m[1] + text, page, count=1)
    return re.sub(r'<div class="commands">.*?</div>', lambda m: f'<div class="commands">{buttons}</div>', page,
                  count=1, flags=re.S)


def strata_action(value):
    """(mesaj, URL, model) — URL și model doar când serverul răspunde deja și chatul se poate conecta."""
    from . import servers
    if value not in {v for _, v in manager.strata_model_choices()}:
        import gradio as gr
        raise gr.Error("Model Strata necunoscut.")
    if not manager.find("strata"):
        return "⚠️ Strata nu este instalat. Îl instalezi din Interfețe.", None, None
    running = strata_online()
    if running:
        if _norm(running) == _norm("".join(value.split("::")[1:])):
            return "", manager.server_url("strata"), running
        return f"⚠️ Strata rulează deja `{running}`. Oprește-o, apoi pornește alt model.", None, None
    return servers.mgr_action("start", ["strata"], value, False), None, None
