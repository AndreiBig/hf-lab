"""Cardurile de descoperire folosesc aceleași date și planuri ca descărcarea manuală."""
from html import escape

import gradio as gr

from . import downloads, search
from .hud import glyph, family_mark, gpu_gauge


def icon(kind):
    paths = {
        "download": "M12 2v13m-5-5 5 5 5-5M3 15v5h18v-5",
        "heart": "M12 21 3 12C-3 4 7 0 12 6c5-6 15-2 9 6z",
        "detail": "M4 5h16M4 12h16M4 19h10",
    }
    return f'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="{paths[kind]}"/></svg>'


def landing():
    tiles = []
    for name, kind, query in [("Qwen", "chat", "Qwen"), ("Gemma", "vision", "Gemma"),
                              ("DeepSeek", "code", "DeepSeek")]:
        tiles.append(f'<button class="unit {kind}" data-query="{query}"><span class="art">'
                     f'<span class="sigil">{glyph(kind)}</span>{name}{glyph("search")}</span></button>')
    return '<div class="vault"><div class="resultHead">Căutări rapide</div><div class="units">' + ''.join(tiles) + '</div></div>'


def card(row):
    repo, task, fmt, date, size, downloads_count, likes = row
    owner, _, name = repo.rpartition("/")
    kind, title = {
        "text-generation": ("chat", "Conversație"),
        "image-text-to-text": ("vision", "Multimodal"),
        "text-to-image": ("image", "Generare imagini"),
        "image-to-image": ("image", "Editare imagini"),
        "automatic-speech-recognition": ("text", "Transcriere"),
        "text-classification": ("text", "Clasificare"),
        "feature-extraction": ("text", "Vectorizare"),
    }.get(task, ("text", task or "Tip nespecificat"))
    if "coder" in name.lower():
        kind, title = "code", "Cod"
    weight, _, variant = size.partition(" (")
    amount, _, unit = weight.partition(" ")
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    estimate = float(amount) * 1024 ** units.index(unit) if unit in units and amount.replace(".", "", 1).isdigit() else 0
    tags = "".join(f"<span>{escape(t)}</span>" for t in (fmt, variant.rstrip(")")) if t and t != "?")
    return f"""<article class="unit {kind}" data-repo="{escape(repo)}">
        <div class="art"><div class="sigil">{family_mark(repo, kind)}</div><span>{escape(title)}</span></div>
        <div class="unitBody">
        <div class="publisher"><span>{escape(owner or 'Hugging Face')}</span><time>{escape(date)}</time></div>
        <div class="unitTitle" title="{escape(repo)}">{escape(name)}</div>
        <div class="specs">{tags}</div>
        <div class="memory"><span>De descărcat</span><b>{escape(weight) if weight != '?' else 'N/A'}</b></div>
        {gpu_gauge(estimate)}
        <div class="popularity"><span title="Descărcări">{icon("download")}{downloads_count:,}</span>
        <span title="Aprecieri">{icon("heart")}{likes:,}</span></div>
        <div class="commands"><button data-op="fetchmodel">{icon("download")} Descarcă</button>
        <button data-op="inspectmodel">{icon("detail")} Detalii</button></div></div></article>"""


def find(query, task, fmt, limit, app, cat, diffusers_only, size):
    rows, message = search.search_models(query, task, fmt, limit, app, cat, diffusers_only, size)
    if not rows:
        return landing(), message, []
    content = '<div class="vault"><div class="units">' + "".join(map(card, rows)) + "</div></div>"
    return content, message, [r[0] for r in rows]


def selected(ids, evt: gr.EventData):
    if evt.repo not in ids:
        raise gr.Error("Rezultatul s-a schimbat. Alege din nou modelul.")
    return evt.repo


def inspect_model(ids, evt: gr.EventData):
    return selected(ids, evt), gr.update(open=True), gr.update(choices=[], value=[]), "", ""


def download(ids, dest, evt: gr.EventData):
    return downloads.start_download(selected(ids, evt), [], dest)


def suggestion(evt: gr.EventData):
    return evt.query
