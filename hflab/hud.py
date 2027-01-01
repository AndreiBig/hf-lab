"""Telemetrie locală și prezentarea bibliotecii."""
from pathlib import Path
from html import escape
import json
import re
import psutil
import gradio as gr
import app_manager as manager
import library
from . import local, engine, chat, loading, gpu as _gpu
from .core import MODELS_DIR, MODEL, human

WEB = Path(__file__).with_name("web")
CSS = "\n".join((WEB / f).read_text() for f in ("themes.css", "lab.css", "library.css", "catalog.css", "studio.css", "comparison.css", "ops.css", "dashboard.css", "navigation.css", "system.css", "bench.css", "documents.css", "settings.css"))
JS = (WEB / "lab.js").read_text().replace("// ICONS", (WEB / "icons.js").read_text())
JS = JS.replace("// HARDWARE", (WEB / "hardware.js").read_text())
JS = JS.replace("// SYSTEM", (WEB / "system.js").read_text())
JS = JS.replace("// COMPARISON", (WEB / "comparison.js").read_text())


JS = JS.replace("// EXPERIENCE", (WEB / "experience.js").read_text())
JS = JS.replace("// ISLAND", (WEB / "island.js").read_text())


JS = JS.replace("// NEURAL", (WEB / "neural.js").read_text())
JS = JS.replace("// ORBITAL", (WEB / "orbital.js").read_text())
JS = JS.replace("// PROJECTIONS", (WEB / "projections.js").read_text())


def activities():
    from . import dialog, doc_train, downloads, lora, tune
    items = []
    dl = downloads.DL.copy()
    if dl["status"] == "running":
        percent = min(100, round(100 * dl["done"] / dl["total"])) if dl["total"] else None
        items.append(("cauta", "Descărcare", dl.get("repo") or "Pregătire", percent))
    if loading.STATE["state"] == "loading":
        items.append(("testare", "Încărcare model", loading.STATE["name"], loading.percent()))
    if chat.generating:
        items.append(("testare", "Generare", engine.short_name(MODEL["name"] or ""), None))
    job = manager.JOB
    if job["status"] == "running" and job["app"] in manager.APPS:
        items.append(("interfete", job["action"], manager.APPS[job["app"]]["label"], job["progress"] and round(job["progress"])))
    if tune.LOCK.locked():
        items.append(("testare", "Reglaj automat", "llama.cpp", None))
    if doc_train.RUN["running"]:
        items.append(("documente", "Exemple din documente", doc_train.RUN["doc"],
                      round(100 * doc_train.RUN["done"] / max(1, doc_train.RUN["total"]))))
    if dialog.RUN["running"]:
        items.append(("dialog", "Dialog AI", "Conversație în curs", None))
    if lora.running():
        items.append(("antrenare", "Antrenare", "LoRA", None))
    return items


def telemetry():
    gpu = vram = temp = watts = used = total = None
    row = _gpu.query("utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw", index=0, timeout=2)
    if row and len(row[0]) == 5:
        gpu, used, total, temp, watts = map(_gpu.number, row[0])
        if total and used is not None:
            vram = round(100 * used / total, 1)
    memory = psutil.virtual_memory()
    cpu = psutil.cpu_times()
    planets = [engine.short_name(n) for n in local.list_local_models()
               if local._first_shard_only(n) and not local.missing_weights(MODELS_DIR / n)]
    data = dict(total=sum(cpu[:8]), idle=cpu.idle + getattr(cpu, "iowait", 0),
                RAM=memory.percent, ramFree=round(memory.available / 2**30, 1), threads=psutil.cpu_count(),
                videoUsed=used, videoTotal=total, GPU=gpu, VRAM=vram, temp=temp, watts=watts,
                model=engine.short_name(MODEL["name"]) if MODEL.get("kind") else None,
                activities=activities(), held=loading.held(), speed=chat.last_rate, busy=bool(chat.generating),
                count=len(planets), planets=planets)
    return f'<span id="sample">{escape(json.dumps(data))}</span>'


def card_value(evt: gr.EventData):
    if evt.model not in {v for _, v in local.local_choices()}:
        raise gr.Error("Modelul nu mai este disponibil.")
    return evt.model


def glyph(name):
    paths = {
        "audio": "M5 10v4m4-8v12m5-15v18m5-12v6",
        "chat": "M3 4h18v13H10l-6 4z M7 9h10M7 13h6",
        "code": "M7 6l-6 6 6 6m10-12 6 6-6 6M14 3l-4 18",
        "image": "M12 1Q11 11 2 12q9 1 10 11 1-10 10-11Q13 11 12 1M19 2v5m-2.5-2.5h5",
        "text": "M3 5h18M3 10h14M3 15h18M3 20h10",
        "vision": "M1 12Q12-4 23 12 12 28 1 12M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
        "bench": "M3 20h18M6 16v-5M12 16V4M18 16V8",
        "compare": "M12 3v18M2 6h6v12H2zM16 6h6v12h-6z",
        "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
        "play": "M6 3l14 9-14 9z",
        "refresh": "M21 10a9 9 0 1 0-2 8M21 4v6h-6",
    }
    return f'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="{paths[name]}"/></svg>'


def family_mark(name, fallback):
    marks = {
        "qwen": "M12 2l3 5h6l-3 5 3 5h-6l-3 5-3-5H3l3-5-3-5h6z M9 12l3-4 3 4-3 4z",
        "gemma": "M12 1Q13 11 23 12 13 13 12 23 11 13 1 12 11 11 12 1Z",
        "llama": "M5 18V4l5 5h4l5-5v14l-7 4z M8 13h1m6 0h1m-6 4h4",
        "bert": "M3 5h7q2 0 2 3 0-3 2-3h7v14h-7l-2 2-2-2H3z M12 8v13",
        "mistral": "M2 20V4h4l6 8 6-8h4v16h-5v-8l-5 7-5-7v8z",
        "deepseek": "M2 10q8 2 14-1l6-5-2 7 2 4-6-1Q6 24 2 10Z M7 12h1",
        "stable": "M3 6q5-6 10 0t8 0M3 12q5-6 10 0t8 0M3 18q5-6 10 0t8 0",
    }
    for family, path in marks.items():
        if family in name.lower() or (family == "stable" and "stabilityai" in name.lower()):
            return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
                    f'stroke-linejoin="round"><title>{family.title()}</title><path d="{path}"/></svg>')
    return glyph(fallback)


def gpu_gauge(size):
    if not size:
        return ""
    vram, ram = local.mem_totals()
    capacity = vram or ram
    if not capacity:
        return ""
    ratio = round(size * 115 / capacity)
    label = "VRAM" if vram else "RAM"
    return (f'<div class="gpuGauge" title="Estimare pentru încărcarea integrală, cu 15% rezervă pentru context">'
            f'<i style="--pct:{min(ratio, 100)}%" aria-hidden="true"></i>'
            f'<span>{label} estimată · {human(size * 1.15)}</span><b>{ratio}%</b></div>')


def model_card(value):
    path = MODELS_DIR / value
    external = Path(value).is_absolute()
    gguf = path.suffix.lower() == ".gguf"
    missing = local.missing_weights(path) or not path.exists()
    size = engine.model_size(path)
    name = engine.short_name(value).replace("⚡ ", "").split("/")[-1]
    quant = library.QUANT.search(name) if gguf else None
    if quant:
        name = name[:quant.start()].rstrip("-_. ")
    title = re.sub(r"(?i)^qwen", "Qwen", name)
    title = re.sub(r"(?i)^gemma", "Gemma", title)
    title = re.sub(r"(?i)-instruct$", "", title).replace("-finetuned-sst-2-english", " · SST-2")
    title = re.sub(r"(?<=\d)b\b", "B", title)
    title = title.replace("-", " ").replace("sd turbo", "SD Turbo").replace("coder", "Coder")
    task = "text-generation" if gguf else local.detect_task(path)
    vision = bool(gguf and library.mmproj_for(str(path)))
    kind = ("code" if "coder" in name.lower() else "vision" if vision else "image"
            if task == "text-to-image" else "chat" if task == "text-generation" else "text")
    if task == "automatic-speech-recognition":
        kind = "audio"
    category = dict(audio="Voce", code="Cod", vision="Multimodal", image="Imagine", chat="Conversație", text="Text")[kind]
    fmt = quant[0].upper() if quant else "GGUF" if gguf else "Diffusers" if kind == "image" else "Transformers"
    state = "Incomplet" if missing else "Activ" if MODEL.get("path") == str(path) else "Instalat"
    badge = local.fit_badge(size)
    fit = {"🟢": "Încape pe GPU", "🟡": "GPU + RAM" if local.mem_totals()[0] else "RAM", "🔴": "Memorie insuficientă"}[badge[0]]
    details = f'<span>{escape(fmt)}</span><span>{human(size)}</span>'
    actions = f'<button data-op="runmodel">{glyph("play")} Testează</button>'
    if task == "text-generation":
        actions += f'<button data-op="measure" aria-label="Benchmark" title="Benchmark">{glyph("bench")}</button>'
    if gguf:
        actions += f'<button data-op="pairmodel" aria-label="Compară" title="Compară">{glyph("compare")}</button>'
        if not str(value).startswith("_ollama/") and not library.SHARD.search(path.name) and manager.find("ollama"):
            actions += (f'<button data-op="toollama" data-ask="Copiază {human(size)}" aria-label="Trimite în Ollama"'
                        f' title="Trimite în Ollama">În Ollama</button>')
    if missing:
        actions = '<button data-op="findmodel">Caută modelul</button>'
    return f"""<article class="unit {kind}" data-model="{escape(str(value))}" data-size="{size}"
        data-short="{escape(engine.short_name(value))}" data-place="{'external' if external else 'local'}" data-name="{escape(title)}"
        data-missing="{int(missing)}">
        <div class="art"><button type="button" class="sigil" data-preview="{kind}" aria-haspopup="dialog"
        title="Proiecție 3D" aria-label="Proiecție 3D · {escape(title)}">{family_mark(str(value), kind)}</button><span>{category}</span>
        <small>{'HDD' if external else 'LOCAL'}</small></div>
        <div class="unitBody"><div class="availability"><i></i>{state}</div>
        <div class="unitTitle" title="{escape(str(value))}">{escape(title)}</div>
        <div class="specs">{details}</div>
        {gpu_gauge(size) if not missing else '<div class="memory">Lipsesc fișiere</div>'}
        <div class="fit">{'Verifică descărcarea' if missing else fit}</div>
        <div class="commands">{actions}</div></div></article>"""


def cards():
    from . import interfaces
    face = interfaces.current()
    items = (interfaces.strata_cards() if face == "strata" else
             [interfaces.unsloth_card(v, model_card(v)) if face == "unsloth" else model_card(v) for _, v in local.local_choices() if interfaces.fits(face, v)])
    empty = ("Nu există modele pentru această selecție." if items or not face else
             f"Nu ai încă modele care să ruleze în {interfaces.FACES[face][0]}. Le găsești în „Caută modele”.")
    return f"""<section class="vault">
        <div class="vaultHead">
        <label>{glyph("search")}<input type="search" placeholder="Caută în bibliotecă" aria-label="Caută în bibliotecă"></label>
        <button data-op="rescan" title="Reîmprospătează" aria-label="Reîmprospătează">{glyph("refresh")}</button></div>
        <div class="vaultBar"><button data-filter="all" aria-pressed="true">Toate</button>
        <button data-filter="local">Locale</button><button data-filter="external">HDD extern</button>
        <button type="button" class="nxGalaxySwitch" aria-pressed="false">{glyph("vision")} Galaxy</button>
        <select aria-label="Sortare"><option value="default">Recomandate</option>
        <option value="alpha">Nume A–Z</option><option value="size">Mărime ↓</option></select></div>
        {interfaces.banner(face)}
        <div class="units">{''.join(items)}</div><div class="noResults" hidden>{escape(empty)}</div>
        </section>"""
