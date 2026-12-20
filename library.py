"""Biblioteci de modele în afara folderului models/ (ex. HDD extern): navigare, scanare, salvare în config."""
import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "hflab_config.json"
SKIP = {"lost+found", ".Trash-1000", ".git", "__pycache__", ".cache", "System Volume Information", "$RECYCLE.BIN"}
SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
QUANT = re.compile(r"(UD-)?(IQ\d_[A-Z0-9_]+|Q\d_K(_[SML])?|Q\d_\d|Q\d_K_XL|F16|BF16|F32|MXFP4)", re.I)


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit not in ("B", "KB") else f"{n:.0f} {unit}"
        n /= 1024


# ----------------------------------------------------------------------------- config
def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except Exception:
        return {}


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def libraries():
    """Foldere salvate ca biblioteci (doar cele care există acum: un HDD scos nu strică nimic)."""
    return [p for p in load_config().get("libraries", [])]


def add_library(path):
    path = str(Path(path).expanduser().resolve())
    if not Path(path).is_dir():
        return f"❌ `{path}` nu e un folder."
    cfg = load_config()
    libs = cfg.setdefault("libraries", [])
    if path in libs:
        return f"`{path}` e deja în biblioteci."
    libs.append(path)
    save_config(cfg)
    return f"✅ Adăugat `{path}`: modelele de aici apar acum în 🧪 Testare și la serverele locale."


def remove_library(path):
    cfg = load_config()
    libs = cfg.get("libraries", [])
    path = str(Path(path).expanduser().resolve()) if path else path
    if path not in libs:
        return f"`{path}` nu e în biblioteci."
    libs.remove(path)
    save_config(cfg)
    return f"Scos `{path}` din biblioteci (fișierele rămân pe disc)."


def drives():
    """Discuri externe montate + biblioteci salvate, pentru alegere rapidă."""
    user = os.environ.get("USER") or Path.home().name
    out = []
    for base in (Path("/media") / user, Path("/run/media") / user, Path("/mnt")):
        try:
            out += [str(p) for p in sorted(base.iterdir()) if p.is_dir() and os.access(p, os.R_OK)]
        except OSError:
            pass
    for lib in libraries():
        if lib not in out:
            out.append(lib)
    out.append(str(Path.home()))
    return out


# ----------------------------------------------------------------------------- navigare
def subfolders(path):
    try:
        return sorted(p.name for p in Path(path).iterdir()
                      if p.is_dir() and p.name not in SKIP and not p.name.startswith(".") and os.access(p, os.R_OK))
    except OSError:
        return []


def _walk(root, max_depth=6):
    root = Path(root)
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        yield d, entries
        if depth < max_depth:
            for e in entries:
                if e.is_dir(follow_symlinks=False) and e.name not in SKIP and not e.name.startswith("."):
                    stack.append((Path(e.path), depth + 1))


def _gguf_kind(name):
    n = name.lower()
    return "mmproj" if "mmproj" in n else "model"


def scan(root, max_depth=6):
    """Găsește modele sub `root`. Întoarce listă de dict-uri, sortată după folder."""
    root = Path(root)
    models = []
    for d, entries in _walk(root, max_depth):
        files = {e.name: e for e in entries if e.is_file()}
        ggufs = [n for n in files if n.lower().endswith(".gguf")]
        if ggufs:
            mmproj = sorted((n for n in ggufs if _gguf_kind(n) == "mmproj"), key=lambda n: ("f16" not in n.lower(), n))
            groups = {}
            for n in ggufs:
                if _gguf_kind(n) == "mmproj":
                    continue
                m = SHARD.search(n)
                key = SHARD.sub(".gguf", n) if m else n
                groups.setdefault(key, []).append(n)
            for key, parts in groups.items():
                parts.sort()
                size = sum(files[p].stat().st_size for p in parts)
                q = QUANT.search(key)
                models.append(dict(
                    path=str(d / parts[0]), name=key[:-5], folder=str(d), format="GGUF",
                    quant=(q.group(0).upper() if q else ""), size=size,
                    parts=len(parts), mmproj=str(d / mmproj[0]) if mmproj else "",
                    task="text-generation"))
            continue
        if "model_index.json" in files or "config.json" in files:
            size = 0
            for sd, sub in _walk(d, 3):
                size += sum(e.stat().st_size for e in sub if e.is_file())
            task = "text-to-image" if "model_index.json" in files else ""
            models.append(dict(path=str(d), name=d.name, folder=str(d.parent),
                               format="Diffusers" if task else "Transformers", quant="", size=size, parts=1,
                               mmproj="", task=task))
    for m in models:
        rel = Path(m["folder"]).relative_to(root) if Path(m["folder"]).is_relative_to(root) else Path(m["folder"])
        # categoria = folderul care conține folderul modelului (ex. modele/general)
        m["category"] = str(rel.parent) if len(rel.parts) > 1 else (rel.parts[0] if rel.parts else "—")
    models.sort(key=lambda m: (m["category"], m["name"].lower()))
    return models


def mmproj_for(gguf_path):
    """Proiectorul de imagine (vision) din același folder, dacă există."""
    p = Path(gguf_path)
    if not p.name.lower().endswith(".gguf"):
        return ""
    try:
        c = sorted((x for x in p.parent.glob("*.gguf") if "mmproj" in x.name.lower()),
                   key=lambda x: ("f16" not in x.name.lower(), x.name))
    except OSError:
        return ""
    return str(c[0]) if c else ""


def library_models():
    """Toate modelele din bibliotecile salvate și montate acum (pentru listele din Testare și servere)."""
    out = []
    for lib in libraries():
        if Path(lib).is_dir():
            for m in scan(lib):
                m["library"] = lib
                out.append(m)
    return out


def label(m, lib=None):
    lib = lib or m.get("library") or m["folder"]
    rel = Path(m["path"]).relative_to(lib) if Path(m["path"]).is_relative_to(lib) else Path(m["path"])
    return f"💽 {Path(lib).name}/{rel} · {human(m['size'])}"


# ----------------------------------------------------------------------------- ștergere
def _allowed_roots():
    user = os.environ.get("USER") or Path.home().name
    roots = [Path(p).resolve() for p in libraries() if Path(p).is_dir()]
    for base in (Path("/media") / user, Path("/run/media") / user, Path("/mnt")):
        if base.is_dir():
            roots += [p.resolve() for p in base.iterdir() if p.is_dir()]
    return roots


def delete_plan(path):
    """Ce s-ar șterge pentru modelul `path`: (listă de căi, mărime totală, descriere) sau ridică ValueError."""
    p = Path(path).resolve()
    if not p.exists():
        raise ValueError(f"`{path}` nu mai există.")
    roots = _allowed_roots()
    if not any(p != r and p.is_relative_to(r) for r in roots):
        raise ValueError("Șterg doar modele de pe discuri externe sau din bibliotecile salvate.")
    if p in roots or any(p == Path(l).resolve() for l in libraries()):
        raise ValueError("Nu șterg un disc sau o bibliotecă întreagă.")
    if p.is_file() and p.name.lower().endswith(".gguf"):
        folder = p.parent
        others = [m for m in scan(folder, 0) if Path(m["path"]).resolve() != p]
        if not others and folder not in roots and not any(folder == Path(l).resolve() for l in libraries()):
            extra = ", inclusiv proiectorul de imagine (mmproj)" if mmproj_for(p) else ""
            targets, what = [folder], f"tot folderul `{folder.name}` (modelul + fișierele lui{extra})"
        else:
            m = SHARD.search(p.name)
            targets = sorted(folder.glob(SHARD.sub("-*-of-*.gguf", p.name))) if m else [p]
            what = f"{len(targets)} fișier(e) GGUF din `{folder.name}` (celelalte modele din folder rămân)"
    elif p.is_dir():
        targets, what = [p], f"folderul `{p.name}`"
    else:
        raise ValueError("Nu recunosc acest model.")
    size = 0
    for t in targets:
        size += t.stat().st_size if t.is_file() else sum(f.stat().st_size for f in t.rglob("*") if f.is_file())
    return targets, size, what


def delete_model(path):
    import shutil
    targets, size, what = delete_plan(path)
    for t in targets:
        if t.is_dir():
            shutil.rmtree(t)
        else:
            t.unlink()
            part = t.with_name(t.name + ".part")
            if part.exists():
                part.unlink()
    return size, what


# ----------------------------------------------------------------------------- copie pe SSD + integritate
def model_files(path):
    """Fișierele care alcătuiesc modelul: GGUF (+ părți + mmproj) sau tot folderul."""
    p = Path(path)
    if p.is_file() and p.name.lower().endswith(".gguf"):
        files = sorted(p.parent.glob(SHARD.sub("-*-of-*.gguf", p.name))) if SHARD.search(p.name) else [p]
        mm = mmproj_for(p)
        return files + ([Path(mm)] if mm else []), p.parent.parent  # păstrăm numele folderului modelului
    if p.is_dir():
        return [f for f in sorted(p.rglob("*")) if f.is_file() and not f.name.endswith(".part")], p.parent
    return [], p.parent


def copy_model(path, dest_root, progress=None, chunk=16 * 1024 * 1024):
    """Copiază modelul în dest_root/<folderul modelului>/… . Întoarce calea modelului copiat."""
    import shutil
    files, base = model_files(path)
    if not files:
        raise ValueError("Nu găsesc fișierele modelului.")
    total = sum(f.stat().st_size for f in files)
    free = shutil.disk_usage(dest_root).free
    if total > free - 2e9:
        raise ValueError(f"Nu e loc pe SSD: trebuie {human(total)}, sunt libere {human(free)}.")
    done = 0
    for f in files:
        dst = Path(dest_root) / f.relative_to(base)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and dst.stat().st_size == f.stat().st_size:
            done += f.stat().st_size
            continue
        tmp = dst.with_name(dst.name + ".part")
        with open(f, "rb") as src, open(tmp, "wb") as out:
            while True:
                b = src.read(chunk)
                if not b:
                    break
                out.write(b)
                done += len(b)
                if progress:
                    progress(done, total, f.name)
        tmp.rename(dst)
    return str(Path(dest_root) / Path(path).relative_to(base))


def sha256_file(f, progress=None, offset=0, total=0, chunk=16 * 1024 * 1024):
    import hashlib
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
            offset += len(b)
            if progress:
                progress(offset, total, Path(f).name)
    return h.hexdigest(), offset


def expected_hashes(path, hf_api=None):
    """Sume SHA256 așteptate: din SHA256SUMS.txt / *.sha256 din folder sau de pe Hugging Face (.hflab.json)."""
    files, base = model_files(path)
    folder = Path(path) if Path(path).is_dir() else Path(path).parent
    exp, source = {}, ""
    for sums in list(folder.glob("SHA256SUMS*")) + list(folder.glob("*.sha256")):
        for line in sums.read_text(errors="replace").splitlines():
            m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line.strip())
            if m:
                exp[Path(m.group(2)).name] = m.group(1).lower()
        source = sums.name
    meta = folder / ".hflab.json"
    if not exp and meta.exists() and hf_api is not None:
        try:
            repo = json.loads(meta.read_text()).get("repo_id")
            info = hf_api.model_info(repo, files_metadata=True)
            for sb in info.siblings or []:
                lfs = getattr(sb, "lfs", None)
                sha = (lfs.get("sha256") if isinstance(lfs, dict) else getattr(lfs, "sha256", None)) if lfs else None
                if sha:
                    exp[Path(sb.rfilename).name] = sha
            source = f"Hugging Face ({repo})"
        except Exception:
            pass
    return exp, source


def gguf_header_ok(f):
    try:
        with open(f, "rb") as fh:
            return fh.read(4) == b"GGUF"
    except OSError:
        return False


def verify_model(path, hf_api=None, progress=None):
    """Întoarce (ok, rânduri [fișier, mărime, rezultat], sursă)."""
    files, _ = model_files(path)
    exp, source = expected_hashes(path, hf_api)
    big = [f for f in files if f.stat().st_size > 1e6 or f.name in exp]
    total = sum(f.stat().st_size for f in big if f.name in exp)
    rows, ok, done = [], True, 0
    for f in big:
        size = human(f.stat().st_size)
        if f.name in exp:
            got, done = sha256_file(f, progress, done, total)
            good = got == exp[f.name]
            ok &= good
            rows.append([f.name, size, "✅ SHA256 corect" if good else "❌ SHA256 diferit (fișier stricat)"])
        elif f.suffix.lower() == ".gguf":
            good = gguf_header_ok(f)
            ok &= good
            rows.append([f.name, size, "✅ antet GGUF valid (fără sumă de control)" if good else "❌ antet GGUF invalid"])
    shards = [f for f in files if SHARD.search(f.name)]
    if shards:
        n = int(SHARD.search(shards[0].name).group(2))
        if len(shards) != n:
            ok = False
            rows.append(["părți", "", f"❌ lipsesc părți: {len(shards)} din {n}"])
    return ok, rows, source
