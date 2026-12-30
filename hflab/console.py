"""Componente pentru administrarea serviciilor și a stației de lucru."""
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from time import perf_counter
import gradio as gr
import app_manager as manager
import hf_apps
from . import servers, tools
from .core import MODEL

ICONS = {
    "server": "M3 3h18v7H3zM3 14h18v7H3zM6 6h2m-2 11h2M16 6h2m-2 11h2",
    "profile": "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 21a9 7 0 0 1 18 0",
    "book": "M4 2h11l5 5v15H4zM14 2v6h6M8 12h8m-8 4h6",
    "speed": "M3 18a10 10 0 1 1 18 0H3zM12 15l5-8M6 13h1M9 8l1 1",
    "chip": "M5 5h14v14H5zM9 9h6v6H9zM8 2v3m8-3v3M8 19v3m8-3v3M2 8h3m-3 8h3M19 8h3m-3 8h3",
    "settings": "M3 6h18M3 17h18M7 3v6M17 14v6",
    "theme": "M12 2l10 10-10 10L2 12zM12 8l4 4-4 4-4-4z",
    "start": "M6 3l14 9-14 9z",
    "stop": "M5 5h14v14H5z",
    "api": "M7 6l-6 6 6 6M17 6l6 6-6 6M14 3l-4 18",
    "grid": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
}


def icon(key):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[key]}"/></svg>'


def heading(key, section, title):
    return (f'<div class="opsHead"><div class="opsIcon">{icon(key)}</div>'
            f'<div><small>HF LAB &nbsp; / &nbsp; {section}</small><h1>{title}</h1></div></div>')


def _probe(item):
    label, url = item
    key = manager.LABEL_TO_KEY[label]
    start = perf_counter()
    models = hf_apps.server_models(url, timeout=1.2)
    latency = round((perf_counter() - start) * 1000, 1) if models is not None else None
    installed = bool(manager.find(key))
    managed = installed and manager.server_running(key)
    return key, label, url, models, installed, managed, latency, start


def _card(result):
    key, label, url, models, installed, managed, latency, stamp = result
    app = manager.APPS[key]
    online = models is not None
    control = installed and bool(app.get("start") or app.get("start_root"))
    state = ("Online" if online else "Aplicație deschisă" if managed and app.get("gui")
             else "Proces activ" if managed else "Fără răspuns" if installed else "Neinstalat")
    note = ("Pornire automată prin Docker" if key == "docker-model-runner" else
            "API-ul se activează în aplicație" if app.get("gui") else
            "Serviciu de sistem" if app.get("start_root") else
            "Model GGUF" if key == "llama.cpp" else "Model Hugging Face" if app.get("needs_model") else "Serviciu local")
    names = ", ".join(Path(m).name if m.startswith("/") else m for m in (models or []) if isinstance(m, str))
    count = ("1 model" if len(models) == 1 else f"{len(models)} modele") if online else "Modele · N/A"
    can_stop = control and (managed or bool(app.get("stop_root")))
    def button(op, title, enabled=True):
        return (f'<button type="button" data-op="{op}" aria-label="{title} {escape(label)}"'
                f' {"" if enabled else "disabled"}>{icon(op)}{title}</button>')
    beam, hologram = _hologram(key)
    return f"""<article class="nodeCard" data-service="{escape(key)}" style="--beam:{beam}"
        data-ms="{latency if online else ''}" data-measured="{stamp}"
        data-status="{'up' if online else 'pending' if managed else 'down'}">
        <div class="nodeTop"><h3>{escape(label)}</h3><span class="nodeState">{state}</span></div>
        {hologram}
        <code>{escape(url)}</code><div class="nodeMeta"><span>{note}</span><b>{count}</b></div>
        <div class="nodeNames" title="{escape(names)}">{escape(names) or ('Niciun model publicat' if online else
        'Instalare din Managerul de aplicații' if not installed else 'API indisponibil')}</div>
        <details class="nodeDetails"><summary>Latență API · {str(latency) + ' ms' if online else 'indisponibilă'}</summary>
        <div class="trace"></div><p>{escape(names) or ('Fără modele publicate' if online else 'Aștept răspunsul serviciului.')}</p></details>
        <div class="nodeActions">{button('start', 'Pornește', control and not online and not managed)}
        {button('stop', 'Oprește', can_stop)}{button('settings', 'Configurare')}</div></article>"""


_DOCKS = {
    "strata": ("#ffd15c", "M0 2 25 15 16 20 0 12-16 20-25 15Z "
                          "M0 19 25 32 16 37 0 29-16 37-25 32Z "
                          "M0 36 25 49 16 54 0 46-16 54-25 49Z M0 2V12 M0 19V29 M0 36V46"),
    "ollama": ("#55f9de", "M0 4 22 17V42L0 55-22 42V17Z M-22 17 0 30 22 17 M0 30V55 M-11 11 11 24V48 M11 11-11 24V48"),
    "llama.cpp": ("#ffae63", "M0 1 25 36 0 55-25 36Z M0 1V55 M-25 36 0 25 25 36 0 43Z M-25 36 0 15 25 36"),
    "lmstudio": ("#ba95ff", "M0 4 27 17 0 30-27 17Z M-19 25-27 29 0 43 27 29 19 25 M-19 37-27 41 0 55 27 41 19 37 M0 30V55"),
    "jan": ("#69bcff", "M0 3 23 16V43L0 56-23 43V16Z M0 12 15 21V38L0 47-15 38V21Z M0 3V12 M23 16 15 21 M23 43 15 38 M0 56V47 M-23 43-15 38 M-23 16-15 21 M0 20 8 34H-8Z"),
    "vllm": ("#ff82c6", "M-27 11-13 6 0 32 13 6 27 11 0 55Z M-27 11-15 15 0 44 15 15 27 11 M0 44V55 M-15 15-13 6 M15 15 13 6"),
    "docker-model-runner": ("#62e3ff", "M-24 23 0 10 24 23V39L0 53-24 39Z M-24 23 0 37 24 23 M0 37V53 M-12 30V46 M12 30V46 M-12 17 12 30 M12 17-12 30 M0 10V1L12 8V17 M0 1-12 8V17 M-12 8 0 15 12 8 M0 15V24"),
    "lemonade": ("#e5f776", "M0 5 20 13 27 32 15 50-8 54-25 38-23 17Z M0 5 0 30 20 13 M27 32 0 30 15 50 M-8 54 0 30-25 38 M-23 17 0 30"),
    "sglang": ("#939cff", "M-24 17 0 3 24 17 14 23 0 15-5 18 24 36V42L0 56-24 42-14 36 0 44 5 41-24 23Z M-24 17 5 35V41 M5 35 15 30 M-5 18-14 23"),
    "openwebui": ("#7fd4ff", "M-28 6H28V46H-28Z M-28 16H28 M-22 11H-21 M-16 11H-15 M-10 11H-9 M-18 25H4V34H-8L-14 40V34H-18Z M10 28H20 M10 35H20"),
    "unsloth": ("#8dfc8a", "M0 2 9 20 29 22 14 35 19 55 0 45-19 55-14 35-29 22-9 20Z M0 2V45 M-29 22 0 30 29 22 M-14 35 0 30 14 35"),
    "hflab": ("#c5dcff", "M-26 4H-4V26H-26Z M4 4H26V26H4Z M-26 32H-4V54H-26Z M4 32H26V54H4Z"),
}


def _hologram(key):
    beam, path = _DOCKS.get(key, _DOCKS["ollama"])
    return beam, f"""<svg class="hologram" viewBox="-100 -6 200 112" fill="none" stroke="currentColor" aria-hidden="true">
          <path d="M-98 80H-70L-56 68H-33M98 80H70L56 68H33" opacity=".28"/>
          <path class="relay" d="M-98 80H-70L-56 68H-33M33 68H56L70 80H98"/>
          <path d="M-44 74V81L0 100 44 81V74M-44 74 0 56 44 74 0 93Z" opacity=".56" fill="currentColor" fill-opacity=".09"/>
          <path d="M-35 74 0 60 35 74 0 88Z" stroke-width="1.5"/>
          <ellipse cx="0" cy="74" rx="20" ry="5" fill="currentColor" fill-opacity=".36"/>
          <path d="M-20 74-31 22H31L20 74Z" fill="currentColor" opacity=".06" stroke="none"/>
          <path d="M0 74V51" stroke-dasharray="2 3"/>
          <ellipse class="orbitDeck" cy="79" rx="60" ry="21"/>
          <path d="M-50 73L-22 8H22L50 73Q0 98-50 73" fill="currentColor" fill-opacity=".045" stroke-opacity=".15"/>
          <ellipse class="fluxRing" cx="0" cy="74" rx="37" ry="15" stroke-width="2" stroke-dasharray="30 14 3 19"/>
          <g class="crystal"><path class="prism" d="{path}" stroke-width="1.5" stroke-linejoin="round" fill="currentColor" fill-opacity=".14"/></g>
        </svg>"""


def _dock(key, label, url, models):
    from urllib.parse import urlsplit
    beam, hologram = _hologram(key)
    online = models is not None
    status = "Fără răspuns"
    if online:
        unit = "model" if len(models) == 1 else "modele"
        status = f"Online · {len(models)} {unit}"
    return f'''<button type="button" class="dock" data-key="{escape(key)}" data-up="{int(online)}"
        style="--beam:{beam}" title="Configurează {escape(label)}">
        <small class="port">:{urlsplit(url).port}</small>
        <svg class="jump" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
          <path d="M4 16 16 4M5 4H16V15"/></svg>
        {hologram}
        <strong class="name">{escape(label)}</strong><small class="state">{status}</small>
    </button>'''


LAST = []  # rezultatele ultimei verificări, folosite de Interfețe


def monitor():
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_probe, hf_apps.SERVER_PRESETS.items()))
    LAST[:] = results
    rows, badges = [], []
    for key, label, url, models, *_ in results:
        state = "Online" if models is not None else "Fără răspuns"
        rows.append([label, url, state, ", ".join(str(m) for m in (models or []) if m)])
        badges.append(_dock(key, label, url, models))
    results.sort(key=lambda r: (not r[4], r[0] != "ollama"))
    active = sum(r[3] is not None for r in results)
    cards = (f'<div class="nodeSummary"><b>{active} / {len(results)} API-uri online</b>'
             '<span>Verificare la 5 s</span></div><div class="nodeGrid">' +
             "".join(_card(r) for r in results) + "</div>")
    return cards, rows, '<div class="services">' + "".join(badges) + '</div>'


def service(evt):
    if evt.key not in manager.APPS or not manager.server_url(evt.key):
        raise gr.Error("Serviciu necunoscut.")
    return evt.key


def configuration(label, saved):
    key = manager.LABEL_TO_KEY[label]
    app = manager.APPS[key]
    current = saved.get(label, {})
    choices = servers.mgr_model_choices() if app.get("needs_model") else []
    if app.get("needs_model") == "gguf":
        choices = [(s, v) for s, v in choices if v.endswith(".gguf")]
    elif app.get("needs_model") == "strata":
        choices = [(s, v) for s, v in choices if v.startswith("strata::")]
    else:
        choices = [(s, v) for s, v in choices if not v.endswith(".gguf") and not v.startswith("strata::")]
    return (current.get("url", servers.preset_url(label)), "", gr.update(choices=[], value=None),
            gr.update(choices=choices, value=current.get("model"), visible=bool(app.get("needs_model"))),
            f"**{label}** · {app['note']}", "")


def configure(saved, evt: gr.EventData):
    label = manager.APPS[service(evt)]["label"]
    return gr.update(open=True), label, *configuration(label, saved)


def save_config(label, url, model, saved):
    from urllib.parse import urlsplit
    address = urlsplit((url or "").strip())
    if (address.scheme not in ("http", "https") or not address.hostname or address.username
            or address.password or address.query or address.fragment):
        raise gr.Error("Introdu un URL API HTTP sau HTTPS fără date de autentificare.")
    if label not in hf_apps.SERVER_PRESETS:
        raise gr.Error("Serviciu necunoscut.")
    return {**saved, label: {"url": url.strip(), "model": model}}, f"Configurare salvată în sesiune pentru **{label}**."


def control(saved, evt: gr.EventData):
    key = service(evt)
    return act(key, evt.op, saved.get(manager.APPS[key]["label"], {}).get("model"))


def act(key, op, model=None):
    app = manager.APPS[key]
    label = app["label"]
    if op not in ("start", "stop") or not (app.get("start") or app.get("start_root")):
        raise gr.Error("Acțiunea nu este disponibilă pentru acest serviciu.")
    if not manager.find(key):
        raise gr.Error(f"{label} nu este instalat.")
    if op == "start":
        if app.get("needs_model") and not model:
            return f"Pentru **{label}**, alege modelul în Configurare și salvează înainte de pornire."
        if app.get("needs_model") == "gguf" and (not model.endswith(".gguf") or not Path(model).is_file()):
            raise gr.Error("Alege un fișier GGUF disponibil.")
        if hf_apps.server_models(manager.server_url(key), timeout=.6) is not None:
            return f"{label} răspunde deja."
        if app.get("needs_model") == "hf" and model.lower().endswith(".gguf"):
            raise gr.Error("Alege un folder Transformers sau un identificator Hugging Face.")
    result = servers.mgr_action(op, [key], model, False)
    if op == "stop" and MODEL.get("owned") == key and not manager.server_running(key):
        from . import engine
        MODEL["owned"] = None
        engine.unload_model()
    if result.startswith("🟢"):
        return f"Pornire solicitată pentru **{label}**. Urmărește starea API-ului pe card."
    return result


def bench_summary():
    rows = tools.bench_load()
    best = max((float(row[8]) for row in rows if row[8] != ""), default=None)
    return tiles([("Rulări salvate", len(rows)), ("Modele testate", len({r[1] for r in rows})),
                  ("Viteză maximă", f"{best:.1f} tok/s" if best is not None else "N/A")])


def tiles(values):
    return '<div class="opsTiles">' + ''.join(
        f'<article><small>{escape(k)}</small><b>{escape(str(v))}</b></article>' for k, v in values) + '</div>'


def system_report():
    report = tools.system_info()
    values = []
    for line in report.splitlines():
        if line.startswith("| ") and not line.startswith("| |"):
            fields = line.strip("|").split("|", 1)
            if len(fields) == 2:
                values.append(tuple(field.strip() for field in fields))
    return tiles(values), report
