"""Export / import al datelor tale (fără modele): pentru mutarea pe Dell sau ca copie de siguranță.

Nu intră niciodată: modelele (models/), token-ul Hugging Face (stă în ~/.cache/huggingface), mediul .venv."""
import json
import time
import zipfile
from pathlib import Path

import gradio as gr

from hflab.core import BASE, human

EXPORT_DIR = BASE / "exporturi"
MANIFEST = "HFLAB_EXPORT.json"

# (cale relativă, descriere, implicit bifat)
PARTS = [
    ("memorie.json", "memoria chat-ului", True),
    ("chats", "conversațiile din Testare / Chat AI", True),
    ("hflab_config.json", "setările (preferințe, biblioteci, legătura Open WebUI)", True),
    ("dialoguri", "discuțiile din Dialog AI", True),
    ("caiete_roluri.json", "caietele rolurilor din Dialog AI", True),
    ("date_antrenare", "datele de antrenare (👍 și fișiere importate)", True),
    ("antrenari", "antrenările LoRA (adaptoare, grafice; fără modelele topite)", True),
    ("comparatii.jsonl", "voturile din Compară", True),
    ("benchmark_results.jsonl", "rezultatele Benchmark", True),
    ("benchmark_results.csv", "rezultatele Benchmark (CSV)", True),
    ("quality_results.jsonl", "testele de calitate", True),
    ("intrebari_calitate.json", "întrebările de calitate", True),
    ("documente", "bazele de documente (pot fi mari)", False),
    ("outputs", "imaginile și fișierele generate (pot fi mari)", False),
]


def _files(rel):
    p = BASE / rel
    if p.is_file():
        return [p]
    if p.is_dir():
        return [f for f in sorted(p.rglob("*")) if f.is_file() and "__pycache__" not in f.parts]
    return []


def _size(rel):
    return sum(f.stat().st_size for f in _files(rel))


def choices():
    out = []
    for rel, what, _ in PARTS:
        if _files(rel):
            out.append((f"{what} · {human(_size(rel))}", rel))
    return out


def default_selection():
    have = {v for _, v in choices()}
    return [rel for rel, _, on in PARTS if on and rel in have]


def export(selected):
    selected = [s for s in (selected or []) if any(s == p[0] for p in PARTS)]
    if not selected:
        raise gr.Error("Bifează ce vrei să exporți.", print_exception=False)
    EXPORT_DIR.mkdir(exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    out, i = EXPORT_DIR / f"hflab-date-{stamp}.zip", 1
    while out.exists():  # niciodată peste o arhivă existentă (ex. cea pe care o imporți)
        i += 1
        out = EXPORT_DIR / f"hflab-date-{stamp}-{i}.zip"
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in selected:
            for f in _files(rel):
                z.write(f, f.relative_to(BASE).as_posix())
                n += 1
        z.writestr(MANIFEST, json.dumps({"created": time.strftime("%Y-%m-%d %H:%M"), "parts": selected,
                                         "from": str(BASE)}, ensure_ascii=False, indent=1))
    return str(out), f"📦 Export gata: **{n} fișiere**, {human(out.stat().st_size)} → `{out.relative_to(BASE)}`"


def _safe_members(z):
    allowed = {p[0] for p in PARTS}
    for m in z.infolist():
        name = m.filename
        if name == MANIFEST or m.is_dir():
            continue
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.parts[0] not in allowed:
            continue  # doar datele HF Lab cunoscute, în folderul aplicației
        yield m


def inspect(zip_path):
    if not zip_path:
        return "Alege arhiva exportată (hflab-date-….zip)."
    try:
        with zipfile.ZipFile(zip_path) as z:
            man = json.loads(z.read(MANIFEST)) if MANIFEST in z.namelist() else {}
            mem = list(_safe_members(z))
    except (zipfile.BadZipFile, OSError, ValueError):
        return "❌ Nu e o arhivă ZIP validă."
    if not mem:
        return "❌ Arhiva nu conține date HF Lab."
    parts = sorted({Path(m.filename).parts[0] for m in mem})
    what = {p[0]: p[1] for p in PARTS}
    clash = sum((BASE / m.filename).exists() for m in mem)
    return (f"Arhivă din {man.get('created', '?')} · {len(mem)} fișiere\n\n" +
            "\n".join(f"- {what.get(p, p)}" for p in parts) +
            (f"\n\n⚠️ {clash} fișiere există deja aici și vor fi înlocuite. Înainte de import fac automat un export "
             "al datelor de acum, ca să le poți recupera." if clash else ""))


def restore(zip_path, confirm):
    if not zip_path:
        raise gr.Error("Alege arhiva.", print_exception=False)
    if not confirm:
        raise gr.Error("Bifează confirmarea: fișierele cu același nume vor fi înlocuite.", print_exception=False)
    safety = None
    current = default_selection() + [p for p in ("documente", "outputs") if _files(p)]
    if current:
        safety, _ = export(current)  # copie de siguranță înainte de suprascriere
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        for m in _safe_members(z):
            dest = BASE / m.filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(dest, "wb") as out:
                out.write(src.read())
            n += 1
    note = f" Copia datelor de dinainte: `{Path(safety).relative_to(BASE)}`." if safety else ""
    return (f"✅ Am importat **{n} fișiere**.{note} Repornește HF Lab ca setările și memoria să fie citite din nou. "
            "Căile spre HDD-uri din setări pot fi diferite pe acest calculator: verifică-le în „Modele instalate”.")
