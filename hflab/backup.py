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


def export(selected, dest=None, prefix="hflab-date"):
    selected = [s for s in (selected or []) if any(s == p[0] for p in PARTS)]
    if not selected:
        raise gr.Error("Bifează ce vrei să exporți.", print_exception=False)
    dest = Path(dest or EXPORT_DIR)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    out, i = dest / f"{prefix}-{stamp}.zip", 1
    while out.exists():  # niciodată peste o arhivă existentă (ex. cea pe care o imporți)
        i += 1
        out = dest / f"{prefix}-{stamp}-{i}.zip"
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


# ----------------------------------------------------------------------------- backup automat
AUTO_DIR = EXPORT_DIR / "automate"
INTERVALS = {"oprit": 0, "zilnic": 1, "săptămânal": 7}
AUTO = {"thread": None, "error": ""}


def auto_settings():
    import hflab.prefs as P
    return P.get("auto_backup", "săptămânal"), int(P.get("auto_backup_keep", 5))


def auto_list():
    return sorted(AUTO_DIR.glob("hflab-auto-*.zip"), key=lambda f: f.stat().st_mtime) if AUTO_DIR.exists() else []


def auto_due(now=None):
    every, _ = auto_settings()
    days = INTERVALS.get(every, 0)
    if not days:
        return False
    last = auto_list()
    return not last or (now or time.time()) - last[-1].stat().st_mtime >= days * 86400 - 600


def auto_run():
    """Un backup acum în exporturi/automate/, apoi păstrez doar ultimele N arhive automate."""
    _, keep = auto_settings()
    path, msg = export(default_selection(), AUTO_DIR, "hflab-auto")
    old = auto_list()
    for f in old[:max(0, len(old) - max(1, keep))]:
        f.unlink(missing_ok=True)
    AUTO["error"] = ""
    return path, msg


def auto_status():
    every, keep = auto_settings()
    have = auto_list()
    last = (f"ultimul: {time.strftime('%d.%m.%Y %H:%M', time.localtime(have[-1].stat().st_mtime))} "
            f"({human(have[-1].stat().st_size)})" if have else "încă niciunul")
    err = f" · ❌ ultima încercare: {AUTO['error']}" if AUTO["error"] else ""
    if not INTERVALS.get(every):
        return f"Backup automat oprit · {len(have)} arhive în `exporturi/automate/`{err}"
    return (f"🕒 Backup automat **{every}** · păstrez ultimele {keep} · {last} · "
            f"{len(have)} arhive în `exporturi/automate/`{err}")


def auto_save(every, keep):
    import hflab.prefs as P
    P.put("auto_backup", every if every in INTERVALS else "săptămânal")
    P.put("auto_backup_keep", max(1, min(50, int(keep or 5))))
    return auto_status()


def start_scheduler(check_every=1800, first_after=120):
    """Fir de fundal: verifică la 30 de minute dacă e timpul pentru un backup. Pornit o singură dată, din app.py."""
    import threading
    if AUTO["thread"]:
        return

    def loop():
        time.sleep(first_after)
        while True:
            try:
                if auto_due():
                    auto_run()
            except Exception as e:  # un backup ratat nu are voie să oprească aplicația
                AUTO["error"] = str(e)[:200]
            time.sleep(check_every)
    AUTO["thread"] = threading.Thread(target=loop, name="hflab-backup", daemon=True)
    AUTO["thread"].start()
