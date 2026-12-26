"""Asistenți: combinații salvate de model, instrucțiuni, parametri, documente și acces la internet."""
import json
from pathlib import Path

import gradio as gr

from . import sources
from .confirmation import confirmed
from .core import BASE, MODEL, MODELS_DIR

STORE = BASE / "asistenti.json"
NONE = "Fără asistent"
FIELDS = ("system", "max_new", "temperature", "top_p", "memory", "web", "kb", "model")
READY = {
    "Programator": {"system": "Ești programator cu experiență. Scrii cod corect, complet și ușor de rulat, apoi explici în câteva "
                              "propoziții. Dacă lipsește o informație importantă, întrebi înainte.", "max_new": 2048, "temperature": 0.2},
    "Traducător": {"system": "Ești traducător. Traduci textul primit: din română în engleză, iar din orice altă limbă în română. "
                             "Păstrezi tonul și formatarea și scrii doar traducerea.", "max_new": 2048, "temperature": 0.2, "memory": False},
    "Descrieri de poze": {"system": "Descrii fotografii pentru publicare. Pentru fiecare imagine scrii un titlu scurt, o descriere de două "
                                    "propoziții și 15 cuvinte cheie. Descrii doar ce se vede; nu inventezi nume, locuri sau date.",
                          "max_new": 700, "temperature": 0.4, "memory": False},
    "Redactor": {"system": "Corectezi și îmbunătățești texte în română: greșeli, diacritice, claritate. Păstrezi sensul și vocea autorului. "
                           "Întâi scrii textul corectat, apoi pe scurt ce ai schimbat.", "max_new": 1500, "temperature": 0.3, "memory": False},
}
DEFAULT = {"system": "Ești un asistent util. Răspunde concis.", "max_new": 2048, "temperature": 0.7, "top_p": 0.95, "memory": True,
           "web": "local", "kb": "", "model": ""}


def own():
    try:
        data = json.loads(STORE.read_text())
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(items):
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(items, ensure_ascii=False, indent=1))
    temp.replace(STORE)


def names():
    mine = own()
    return [NONE, *sorted(mine), *(n for n in READY if n not in mine)]


def get(name):
    return {**DEFAULT, **(own().get(name) or READY.get(name) or {})}


def apply(name):
    """Valorile pentru câmpurile paginii + modelul de încărcat (gol = rămâne cel de acum)."""
    a = get(name)
    kb = a["kb"] if a["kb"] in [v for _, v in sources.kb_choices()] else ""
    model, note = a["model"], ""
    if model and not (MODELS_DIR / model).exists():
        note, model = f"⚠️ Modelul asistentului nu mai este pe disc: `{model}`. Folosesc modelul încărcat acum.", ""
    elif model and MODEL.get("path") == str(MODELS_DIR / model):
        model = ""
    if a["kb"] and not kb:
        note += f" ⚠️ Baza de documente „{a['kb']}” nu mai există."
    return (a["system"], a["max_new"], a["temperature"], a["top_p"], a["memory"], a["web"],
            gr.update(choices=sources.kb_choices(), value=kb), model, "" if name == NONE else name,
            note.strip() or ("" if name == NONE else f"Asistent: **{name}**"))


def save(name, system, max_new, temperature, top_p, memory, web, kb, with_model):
    name = " ".join((name or "").split())[:40]
    if not name or name == NONE:
        raise gr.Error("Scrie un nume pentru asistent.", print_exception=False)
    model = ""
    if with_model:
        try:
            model = str(Path(MODEL.get("path") or "").relative_to(MODELS_DIR))
        except ValueError:
            model = ""
        if model in ("", "."):
            raise gr.Error("Încarcă întâi modelul din „Model local” sau debifează „Ține minte și modelul încărcat acum”.", print_exception=False)
    items = own()
    items[name] = dict(zip(FIELDS, (system or "", int(max_new), float(temperature), float(top_p), bool(memory),
                                    "internet" if web == "internet" else "local", kb or "", model)))
    _save(items)
    return gr.update(choices=names(), value=name), f"✅ Asistentul „{name}” este salvat."


def delete(name, session):
    items = own()
    if name not in items:
        raise gr.Error("Pot șterge doar asistenții salvați de tine.", print_exception=False)
    if not confirmed(session, name):
        return gr.skip(), f"⚠️ Apasă din nou în 15 s ca să ștergi asistentul „{name}”."
    del items[name]
    _save(items)
    return gr.update(choices=names(), value=name if name in READY else NONE), f"🗑️ Asistentul „{name}” a fost șters."
