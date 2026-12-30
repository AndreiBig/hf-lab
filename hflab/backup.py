"""Export / import al datelor tale (fără modele): pentru mutarea pe Dell sau ca copie de siguranță.

Nu intră niciodată: modelele (models/), token-ul Hugging Face (stă în ~/.cache/huggingface), mediul .venv."""
import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

import gradio as gr

import library
from hflab import prefs
from hflab.core import BASE, META_FILE, MODELS_DIR, human, local_dir_for

EXPORT_DIR = BASE / "exporturi"
MANIFEST = "HFLAB_EXPORT.json"

# (cale relativă, descriere, implicit bifat)
PARTS = [
    ("memorie.json", "memoria chat-ului", True),
    ("chats", "conversațiile din Testare / Chat AI", True),
    ("hflab_config.json", "setările (preferințe, biblioteci, legătura Open WebUI)", True),
    ("dialoguri", "discuțiile din Dialog AI", True),
    ("asistenti.json", "asistenții din Testare / Chat AI", True),
    ("intrebari_mele.json", "întrebările tale pentru clasament", True),
    ("clasament.json", "ultimul clasament al modelelor", True),
    ("loturi", "rezultatele lucrului în lot", True),
    ("rapoarte", "rapoartele cozii de noapte", True),
    ("caiete_roluri.json", "caietele rolurilor din Dialog AI", True),
    ("date_antrenare", "datele de antrenare (👍 și fișiere importate)", True),
    ("antrenari", "antrenările LoRA (adaptoare, grafice; fără modelele topite)", True),
    ("comparatii.jsonl", "voturile din Compară", True),
    ("benchmark_results.jsonl", "rezultatele Benchmark", True),
    ("benchmark_results.csv", "rezultatele Benchmark (CSV)", True),
    ("quality_results.jsonl", "testele de calitate", True),
    ("teste_cod.jsonl", "testele de cod pe niveluri", True),
    ("intrebari_calitate.json", "întrebările de calitate", True),
    ("documente", "bazele de documente (pot fi mari)", False),
    ("outputs", "imaginile și fișierele generate (pot fi mari)", False),
]


# setări care descriu calculatorul, nu preferințele tale: la mutare rămân cele de aici
LOCAL_KEYS = ("threads", "numa", "gpus", "split", "nctx", "ngl", "tuned", "speeds", "used", "webui_url", "webui_bridge",
              "previous_version", "auto_second", "auto_second_last", "ollama_ctx", "ollama_ctx_by")


def models():
    """Modelele descărcate de pe Hugging Face, ca lista lor să poată fi refăcută pe alt calculator."""
    out = []
    for meta in sorted(MODELS_DIR.glob("*/" + META_FILE)):
        try:
            repo = json.loads(meta.read_text())["repo_id"]
        except (OSError, ValueError, KeyError):
            continue
        ggufs = [f for f in sorted(meta.parent.rglob("*.gguf")) if f.is_file()]
        out.append({"repo": repo, "files": [f.relative_to(meta.parent).as_posix() for f in ggufs],
                    "size": sum(f.stat().st_size for f in meta.parent.rglob("*") if f.is_file())})
    return out


def missing(zip_path):
    """Modelele din arhivă care nu sunt pe calculatorul acesta."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            listed = json.loads(z.read(MANIFEST)).get("models") or []
        out = []
        for m in listed:
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", str(m["repo"])):
                continue
            files = [str(f) for f in m.get("files") or []]
            here = local_dir_for(m["repo"])
            left = [f for f in files if not (here / f).exists()]
            if left or not (files or (here / META_FILE).exists()):
                out.append({"repo": m["repo"], "files": left, "size": int(m.get("size") or 0)})
        return out
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        return []


def missing_view(zip_path):
    todo = missing(zip_path) if zip_path else []
    if not todo:
        return gr.update(visible=False)
    return gr.update(visible=True, value=f"Descarcă modelele care lipsesc ({len(todo)} · {human(sum(m['size'] for m in todo))})")


def fetch_missing(zip_path):
    from . import downloads
    todo = missing(zip_path) if zip_path else []
    if not todo:
        return "Toate modelele din arhivă sunt deja aici."
    size, free = sum(m["size"] for m in todo), shutil.disk_usage(MODELS_DIR).free
    if free < size * 1.1:
        return f"⚠️ Nu e loc pe disc: modelele au {human(size)}, liberi sunt {human(free)}."
    for m in todo:
        text = downloads.start_download(m["repo"], m["files"], "")
        if text.startswith("❌"):
            return text
    return f"⏳ Descarc {len(todo)} modele ({human(size)}), pe rând. Progresul e în „Caută modele”."


def _merge_config(raw, foreign):
    """Setările din arhivă; de pe alt calculator, păstrează valorile locale care țin de hardware și de căi."""
    new = json.loads(raw)
    if foreign:
        now = library.load_config()
        ui, mine = new.setdefault("ui", {}), now.get("ui", {})
        for k in LOCAL_KEYS:
            ui.pop(k, None)
            if k in mine:
                ui[k] = mine[k]
        if ui.get("profile") == "tuned":
            ui["profile"] = mine.get("profile", "custom")
        libs = [*now.get("libraries", []), *new.get("libraries", [])]
        new["libraries"] = [p for p in dict.fromkeys(libs) if Path(p).is_dir()]
        if not Path(new.get("download_dest") or "/").is_dir():
            new["download_dest"] = ""
    return json.dumps(new, indent=2, ensure_ascii=False).encode()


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
                                         "from": str(BASE), "machine": prefs.machine(), "models": models()}, ensure_ascii=False, indent=1))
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
        man = json.loads(z.read(MANIFEST)) if MANIFEST in z.namelist() else {}
        foreign = man.get("machine", prefs.machine()) != prefs.machine()
        for m in _safe_members(z):
            dest = BASE / m.filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            if m.filename == "hflab_config.json":
                dest.write_bytes(_merge_config(z.read(m), foreign))
            else:
                with z.open(m) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            n += 1
    note = f" Copia datelor de dinainte: `{Path(safety).relative_to(BASE)}`." if safety else ""
    return (f"✅ Am importat **{n} fișiere**.{note} Repornește HF Lab ca setările și memoria să fie citite din nou. "
            + ("Arhiva vine de pe alt calculator: am păstrat setările de aici pentru placă, procesor și HDD-uri."
               if foreign else ""))


# ----------------------------------------------------------------------------- backup automat
AUTO_DIR = EXPORT_DIR / "automate"
INTERVALS = {"oprit": 0, "zilnic": 1, "săptămânal": 7}
AUTO = {"thread": None, "error": "", "second": ""}
COPYING = threading.Lock()
SECOND = "HF Lab - copii"  # folderul nostru de pe al doilea disc; dacă lipsește, discul nu e conectat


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
    mirror()
    return path, msg


def _disk(path):
    """Discul fizic pe care stă un folder (două partiții ale aceluiași disc se strică împreună)."""
    dev = os.stat(path).st_dev
    node = Path(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}")
    if not node.exists():
        return str(dev)
    node = node.resolve()
    while (parts := sorted((node / "slaves").glob("*"))):  # disc criptat sau LVM: discul de dedesubt
        node = parts[0].resolve()
    return (node.parent if (node / "partition").exists() else node).name


def second_choices():
    """Discurile conectate acum, altele decât cel cu aplicația."""
    out = [("Nu copia pe alt disc", "")]
    for path in library.drives():
        try:
            inside = any(v and Path(path).is_relative_to(v) for _, v in out)  # o bibliotecă de pe un disc deja în listă
            if path != str(Path.home()) and not inside and os.access(path, os.W_OK) and _disk(path) != _disk(BASE):
                out.append((path, path))
        except OSError:
            continue
    chosen = prefs.get("auto_second") or ""
    return out if chosen in [v for _, v in out] else [*out, (chosen, chosen)]


def _second_dir():
    """Folderul de copii al acestui calculator, sau None dacă discul nu e conectat. Nu creează niciodată rădăcina."""
    chosen = prefs.get("auto_second")
    root = Path(chosen) / SECOND if chosen else None
    if not root or not root.is_dir():
        return None
    name = re.sub(r"[^\w.-]+", "-", prefs.machine() or "calculator").strip("-.") or "calculator"
    return root / name  # laptopul și Dell pot folosi același disc fără să-și șteargă copiile


def second_save(folder):
    folder = str(folder or "").strip()
    if not folder:
        prefs.put("auto_second", "")
        AUTO["second"] = ""
        return "Copia pe alt disc este oprită. Arhivele de acolo rămân neatinse."
    path = Path(folder).expanduser().resolve()
    if not path.is_dir():
        return f"❌ Nu găsesc folderul `{path}`. Conectează discul și încearcă din nou."
    try:
        (path / SECOND).mkdir(exist_ok=True)
    except OSError as error:
        return f"❌ Nu pot scrie în `{path}`: {error.strerror or error}"
    prefs.put("auto_second", str(path))
    prefs.put("auto_second_last", "")
    if not auto_list():
        auto_run()
    else:
        mirror()
    same = ("  \n⚠️ Folderul este pe același disc cu aplicația: nu te ajută dacă discul se strică."
            if _disk(path) == _disk(BASE) else "")
    return second_status() + same


def mirror():
    """Duce pe al doilea disc arhivele automate care lipsesc acolo. Întoarce câte a copiat."""
    if not prefs.get("auto_second"):
        return 0
    with COPYING:
        return _mirror()


def _mirror():
    try:
        target = _second_dir()
        if not target:
            return 0
        target.mkdir(exist_ok=True)
        _, keep = auto_settings()
        keep = max(1, keep)
        copied, recent = 0, auto_list()[-keep:]
        for f in recent:
            goal = target / f.name
            if goal.exists() and goal.stat().st_size == f.stat().st_size:
                continue
            temp = target / (f.name + ".partial")
            try:
                shutil.copyfile(f, temp)
                with open(temp, "rb+") as done:
                    os.fsync(done.fileno())
                with zipfile.ZipFile(temp) as z:
                    if z.testzip():
                        raise OSError("arhiva copiată este stricată")
                temp.replace(goal)
            finally:
                temp.unlink(missing_ok=True)
            copied += 1
        there, names = sorted(target.glob("hflab-auto-*.zip")), {f.name for f in recent}
        older = [f for f in there if f.name not in names]  # numele conține data; cele de pe discul acesta rămân
        for old in older[:max(0, len(there) - keep)]:
            old.unlink(missing_ok=True)
        AUTO["second"] = ""
        if copied:
            prefs.put("auto_second_last", time.strftime("%d.%m.%Y %H:%M"))
        return copied
    except (OSError, zipfile.BadZipFile) as error:
        AUTO["second"] = str(getattr(error, "strerror", None) or error)[:200]
        return 0


def second_status():
    chosen = prefs.get("auto_second")
    if not chosen:
        return "⚠️ Arhivele stau doar pe discul acesta. Alege un al doilea disc, ca să nu le pierzi dacă se strică."
    last = prefs.get("auto_second_last")
    last = f"ultima copie acolo: {last}" if last else "încă nicio copie acolo"
    if AUTO["second"]:
        return f"❌ Nu am putut copia în `{chosen}`: {AUTO['second']} · {last}"
    try:
        target = _second_dir()
        if target:
            return f"✅ Al doilea disc este conectat · {last} · {len(list(target.glob('hflab-auto-*.zip')))} arhive în `{target}`"
    except OSError:
        pass
    return f"⚠️ Discul cu `{chosen}` nu este conectat · {last}. Copiez singur după ce îl conectezi."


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
                elif INTERVALS.get(auto_settings()[0]):
                    mirror()  # discul a fost conectat între timp
            except Exception as e:  # un backup ratat nu are voie să oprească aplicația
                AUTO["error"] = str(e)[:200]
            time.sleep(check_every)
    AUTO["thread"] = threading.Thread(target=loop, name="hflab-backup", daemon=True)
    AUTO["thread"].start()
