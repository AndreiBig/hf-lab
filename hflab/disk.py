"""Curățenie pe disc: ce ocupă modelele, care sunt dubluri și când au fost folosite. Șterge doar un rând confirmat."""
import os
import shutil
import time
from html import escape
from pathlib import Path

import httpx

import app_manager as manager
import library
from . import downloads, engine, local, loading, lora, ollama, usage
from .core import MODEL, MODELS_DIR, human

PLACES = {"local": "HF Lab", "ollama": "Ollama", "strata": "Strata", "extern": "HDD extern"}


def same_file(a, b):
    """Aceeași mărime și același început, mijloc și sfârșit: practic același model."""
    a, b = Path(a), Path(b)
    try:
        size = a.stat().st_size
        if size != b.stat().st_size:
            return False
        if a.samefile(b):
            return False  # o legătură, nu o copie
        with open(a, "rb") as x, open(b, "rb") as y:
            for at in (0, size // 2, max(0, size - 65536)):
                x.seek(at)
                y.seek(at)
                if x.read(65536) != y.read(65536):
                    return False
        return True
    except OSError:
        return False


def _ollama_rows():
    try:
        models = httpx.get(ollama.api_url() + "/api/tags", timeout=2).json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return []
    blobs = {name: sizes for _, name, _, sizes in ollama.manifests()}  # ce se eliberează cu adevărat
    known = {m["name"]: m for m in ollama.list_models()}
    rows = []
    for m in models:
        name = m["name"]
        mine = blobs.get(name, {})
        others = {d for n, b in blobs.items() if n != name for d in b}
        size = m.get("size") or 0
        frees = sum(s for d, s in mine.items() if d not in others) if mine else size
        short = name.removeprefix("hf.co/")
        link = ollama._slug(short, known.get(short, {}).get("quant", ""))
        rows.append(dict(id="ollama::" + name, place="ollama", name=short, size=size, frees=frees, file=known.get(short, {}).get("file"),
                         used=usage.last_used(MODELS_DIR / ollama.LINK_DIR / link / f"{link}.gguf")))
    return rows


def rows():
    """Toate modelele de pe calculator, cele mai mari întâi."""
    out = _ollama_rows()
    for _, value in local.local_choices():
        path = MODELS_DIR / value
        if value.startswith(ollama.LINK_DIR + "/"):
            continue
        size = engine.model_size(path)
        out.append(dict(id=value, place="extern" if Path(value).is_absolute() else "local", size=size, frees=size,
                        name=engine.short_name(value), file=path if path.suffix.lower() == ".gguf" else None,
                        used=usage.last_used(path)))
    data = manager.STRATA_DATA / "Strata-data"
    for family in sorted((data / "models").glob("*")) if (data / "models").is_dir() else []:
        packs = list((data / "packs").glob(family.name + "-*"))
        size = sum(engine.model_size(p) for p in (family, *packs))
        used = [usage.last_used(f"strata::{fam}::{s}") for fam, s, *_ in manager.STRATA_MODELS if fam == family.name]
        out.append(dict(id="strata::" + family.name, place="strata", name=family.name, size=size, frees=size, file=None,
                        used=max((u for u in used if u), default=None)))
    for i, row in enumerate(out):
        row["twin"] = next((x["name"] + " din " + PLACES[x["place"]] for j, x in enumerate(out) if i != j and row["file"]
                            and x["file"] and same_file(row["file"], x["file"])), None)
    return sorted(out, key=lambda r: -r["size"])


def html():
    items = rows()
    total = {p: sum(r["frees"] for r in items if r["place"] == p) for p in PLACES}
    free = shutil.disk_usage(MODELS_DIR).free
    tiles = "".join(f"<span><b>{human(v)}</b>{PLACES[p]}</span>" for p, v in total.items() if v)
    lines = []
    for r in items:
        notes = [f"folosit ultima dată: {r['used']}" if r["used"] else "folosire neînregistrată"]
        if r["frees"] < r["size"] * .95:
            notes.append(f"împarte fișiere cu alt model: eliberează doar {human(r['frees'])}")
        twin = f'<em>Dublură cu {escape(r["twin"])}</em>' if r["twin"] else ""
        action = ("<i>se șterge din Explorator HDD</i>" if r["place"] == "extern" else
                  f'<button type="button" data-op="wipe" data-id="{escape(r["id"])}" aria-label="Șterge {escape(r["name"])}"'
                  f' data-ask="Confirmă: definitiv, {human(r["frees"])}">Șterge</button>')
        lines.append(f'<li><div><strong>{escape(r["name"])}</strong><small>{PLACES[r["place"]]} · {" · ".join(notes)}</small>'
                     f'{twin}</div><b>{human(r["size"])}</b>{action}</li>')
    return (f'<div class="diskView"><div class="diskTotals">{tiles}<span><b>{human(free)}</b>Liber pe disc</span></div>'
            f'<ul>{"".join(lines) or "<li>Nu ai niciun model descărcat.</li>"}</ul></div>')


def _in_use(row):
    names = {n for n, _ in ollama.loaded()} if row["place"] == "ollama" else set()
    if row["id"].removeprefix("ollama::") in names:
        return "modelul e încărcat acum în Ollama"
    current = str(MODEL.get("path") or "")
    if current and row["file"] and Path(current).exists() and Path(current).resolve() == Path(row["file"]).resolve():
        return "modelul e încărcat acum în HF Lab"
    if row["file"] and any(_same(arg, row["file"]) for p in _servers() for arg in p.info["cmdline"] or []):
        return "un server folosește acum modelul"
    if row["place"] == "local":
        if current and Path(current) == MODELS_DIR / row["id"]:
            return "modelul e încărcat acum în HF Lab"
    if row["place"] == "strata":
        from . import interfaces
        if interfaces.strata_online() or manager.server_running("strata"):
            return "Strata rulează acum"
    if loading.STATE["state"] == "loading":
        return "se încarcă un model"
    if lora.running():
        return "rulează o antrenare"
    if downloads.DL["status"] == "running" or manager.JOB["status"] == "running":
        return "rulează o descărcare sau o instalare"
    return ""


def _same(arg, file):
    """Argumentul unui server duce la fișierul acesta (și printr-o legătură spre Ollama)?"""
    try:
        return arg.startswith("/") and Path(arg).resolve() == Path(file).resolve()
    except OSError:
        return False


def _servers():
    import psutil
    return [p for p in psutil.process_iter(["cmdline"]) if "llama-server" in " ".join(p.info["cmdline"] or [])]


def wipe(row_id):
    """Șterge definitiv un singur model din lista curentă. Întoarce (reușit?, mesaj)."""
    row = next((r for r in rows() if r["id"] == row_id and r["place"] != "extern"), None)
    if not row:
        return False, "Modelul nu mai este în listă."
    why = _in_use(row)
    if why:
        return False, f"Nu am șters nimic: {why}."
    if row["place"] == "ollama":
        r = httpx.request("DELETE", ollama.api_url() + "/api/delete", json={"model": row_id.removeprefix("ollama::")}, timeout=60)
        if r.status_code != 200:
            return False, f"Ollama nu a șters modelul: {r.text[:200]}"
        ollama.sync_links(force=True)
    elif row["place"] == "strata":
        data = manager.STRATA_DATA / "Strata-data"
        for path in (data / "models" / row["name"], *(data / "packs").glob(row["name"] + "-*")):
            shutil.rmtree(path)
    else:
        _wipe_local(MODELS_DIR / row_id)
    return True, f"Șters: {row['name']}. Eliberat {human(row['frees'])}."


def _wipe_local(path):
    root = MODELS_DIR.resolve()
    if path.is_symlink() or path.resolve() == root or root not in path.resolve().parents:
        raise ValueError("cale în afara folderului de modele")
    folder = MODELS_DIR / path.relative_to(MODELS_DIR).parts[0]
    if path.is_dir():
        shutil.rmtree(path)
        return
    for part in path.parent.glob(library.SHARD.sub("-*-of-*.gguf", path.name)) if library.SHARD.search(path.name) else [path]:
        part.unlink()
    # fără alte modele în folder: dispar și fișierele ajutătoare (mmproj, README)
    if folder.is_dir() and not any("mmproj" not in f.name.lower() for f in folder.rglob("*.gguf")) \
            and not any(folder.rglob("*.safetensors")):
        shutil.rmtree(folder)


# ----------------------------------------------------------------------------- HF Lab → Ollama
def ollama_name(value):
    """„gemma-4-12b-it-Q8_0.gguf” → „gemma-4-12b-it:q8_0”."""
    stem = Path(value).name.removesuffix(".gguf")
    q = library.QUANT.search(stem)
    base = (stem[:q.start()] if q else stem).strip("-_. ").lower()
    clean = "".join(c if c.isalnum() or c in "._-" else "-" for c in base)
    return f"{clean}:{q.group(0).lower() if q else 'latest'}"


def send_to_ollama(value):
    """Copiază un GGUF în Ollama; generator de mesaje pentru interfață."""
    from . import interfaces
    if value not in {v for _, v in local.local_choices()} or not interfaces.fits("ollama", value):
        yield "⚠️ Modelul nu poate fi trimis în Ollama."
        return
    path, name = MODELS_DIR / value, ollama_name(value)
    try:
        names = [m["name"] for m in httpx.get(ollama.api_url() + "/api/tags", timeout=2).json().get("models", [])]
    except (httpx.HTTPError, ValueError):
        yield "⚠️ Ollama nu răspunde. Pornește-l din Interfețe."
        return
    twin = next((m["name"] for m in ollama.list_models() if same_file(path, m["file"])), None)
    if twin or name in names:
        yield f"Modelul e deja în Ollama: **{twin or name}**."
        return
    size = engine.model_size(path)
    folders = ollama.models_dirs()
    free = min((shutil.disk_usage(d).free for d in folders), default=shutil.disk_usage("/").free)
    if free < size * 1.05 + 2 * 2 ** 30:
        yield f"⚠️ Nu e loc pe disc: copia are {human(size)}, liberi sunt {human(free)}."
        return
    job_dir = manager.APPS_DIR / "ollama-import"
    job_dir.mkdir(parents=True, exist_ok=True)
    recipe = job_dir / "Modelfile"
    mmproj = library.mmproj_for(str(path))
    recipe.write_text(f"FROM {path}\n" + (f"FROM {mmproj}\n" if mmproj else ""))
    env = dict(os.environ, OLLAMA_HOST=ollama.api_url().removeprefix("http://"))
    started = manager.start_job("ollama", "Copiere model", lambda: manager.run(["ollama", "create", name, "-f", str(recipe)], env=env))
    if not started.startswith("⏳"):
        yield "⚠️ " + started
        return
    seq = manager.JOB["seq"]
    while manager.JOB["seq"] == seq:
        yield f"⏳ Copiez **{name}** în Ollama ({human(size)})…"
        time.sleep(1)
    if manager.JOB["status"] != "done":
        yield "❌ Ollama nu a acceptat modelul: " + (manager.JOB["log"] or [""])[-1]
        return
    ollama.set_context()
    ollama.sync_links(force=True)
    yield f"✅ **{name}** e acum în Ollama și apare și în Open WebUI."
