"""Legătura cu Ollama: modelele lui folosite direct în HF Lab (fără copiere) și eliberarea plăcii video."""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import httpx

from hflab.core import *  # noqa: F401,F403
import hf_apps

LINK_DIR = "_ollama"  # models/_ollama/<model>/<model>.gguf → legături către fișierele lui Ollama
EMBED_FAMILIES = {"bert", "nomic-bert", "jina-bert", "xlm-roberta"}


# ----------------------------------------------------------------------------- API
def api_url():
    return hf_apps._ollama_url().removesuffix("/v1")


def loaded():
    """[(nume, octeți pe placă)] modelele pe care Ollama le ține acum în memorie."""
    try:
        r = httpx.get(api_url() + "/api/ps", timeout=1)
        return [(m["name"], m.get("size_vram", 0)) for m in r.json().get("models", [])]
    except Exception:
        return []


def unload(names=None):
    """Cere lui Ollama să scoată modelele din memorie (serviciul rămâne pornit, modelele rămân pe disc)."""
    names = names or [n for n, _ in loaded()]
    done = []
    for n in names:
        try:
            httpx.post(api_url() + "/api/generate", json={"model": n, "keep_alive": 0}, timeout=30)
            done.append(n)
        except Exception:
            pass
    return done


# ----------------------------------------------------------------------------- memorie placă video
def gpu_free():
    """Memoria liberă pe placa cea mai liberă (octeți), sau None fără NVIDIA."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout.split()
        return sum(float(x) for x in out) * 1024 ** 2 if out else None
    except Exception:
        return None


def make_room(size, enabled=True):
    """Înainte de încărcare: dacă modelul nu încape pe placă din cauza lui Ollama, îi cere să elibereze memoria.

    Întoarce un text scurt pentru mesajul de încărcare ("" dacă nu a fost nevoie)."""
    if not enabled:
        return ""
    free = gpu_free()
    need = size * 1.15 + 600 * 1024 ** 2  # model + context + rezervă
    if free is None or free >= need:
        return ""
    held = loaded()
    if not held:
        return ""
    names = unload()
    for _ in range(20):  # memoria se eliberează în 1–3 s
        time.sleep(0.5)
        if not loaded():
            break
    gb = sum(v for _, v in held) / 2 ** 30
    return f"eliberat {gb:.1f} GB de la Ollama ({', '.join(names)})"


# ----------------------------------------------------------------------------- modelele lui Ollama
def models_dirs():
    """Folderele în care Ollama își ține modelele (serviciul de sistem și instalarea per utilizator)."""
    dirs = []
    env = os.environ.get("OLLAMA_MODELS")
    if env:
        dirs.append(Path(env))
    for f in sorted(Path("/etc/systemd/system/ollama.service.d").glob("*.conf")) + [Path("/etc/systemd/system/ollama.service")]:
        try:
            m = re.search(r"OLLAMA_MODELS=([^\"\s]+)", f.read_text())
            if m:
                dirs.append(Path(m.group(1)))
        except OSError:
            pass
    dirs += [Path("/usr/share/ollama/.ollama/models"), Path.home() / ".ollama/models"]
    out = []
    for d in dirs:
        if (d / "manifests").is_dir() and d.resolve() not in [x.resolve() for x in out]:
            out.append(d)
    return out


def _blob(root, digest):
    return root / "blobs" / digest.replace(":", "-")


def _is_gguf(p):
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def list_models():
    """[{name, file, mmproj, quant, family, size}] modelele GGUF de chat ale lui Ollama, citite din manifeste."""
    out = []
    for root in models_dirs():
        for mf in (root / "manifests").rglob("*"):
            if not mf.is_file():
                continue
            try:
                man = json.loads(mf.read_text())
                cfg = json.loads(_blob(root, man["config"]["digest"]).read_text())
            except Exception:
                continue
            fam = cfg.get("model_family", "")
            if fam in EMBED_FAMILIES:
                continue  # modelele de embeddings nu sunt de chat
            layers = {l["mediaType"].rsplit(".", 1)[-1]: l for l in man.get("layers", [])}
            if "model" not in layers:
                continue
            f = _blob(root, layers["model"]["digest"])
            if not _is_gguf(f):
                continue  # formatele noi ale lui Ollama (nu GGUF) nu pot fi citite de llama.cpp
            rel = mf.relative_to(root / "manifests").parts  # registry/namespace/model/tag
            repo = "/".join(p for p in rel[1:-1] if p != "library")
            quant = cfg.get("file_type", "")
            quant = "" if quant in ("unknown", "") else quant
            if not quant and re.match(r"(?i)q\d|iq\d|f16|bf16", rel[-1]):
                quant = rel[-1].upper()
            name = f"{repo}:{rel[-1]}"
            out.append({"name": name, "file": f,
                        "mmproj": _blob(root, layers["projector"]["digest"]) if "projector" in layers else None,
                        "quant": quant, "family": fam, "size": f.stat().st_size})
    return out


def _slug(name, quant):
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", name.split("/")[-1].replace(":", "-")).strip("-")
    if quant and quant.lower() not in base.lower():
        base += "-" + quant
    return base


_SYNC = {"t": 0.0}


def sync_links(force=False, max_age=30):
    """Ține models/_ollama/ la zi: o legătură .gguf pentru fiecare model Ollama (nimic copiat, 0 spațiu)."""
    if not force and time.time() - _SYNC["t"] < max_age:
        return
    _SYNC["t"] = time.time()
    root = MODELS_DIR / LINK_DIR
    want = {}
    for m in list_models():
        slug = _slug(m["name"], m["quant"])
        want[slug] = m
    if not want and not root.exists():
        return
    root.mkdir(exist_ok=True)
    for d in root.iterdir():  # modele șterse din Ollama
        if d.is_dir() and d.name not in want:
            shutil.rmtree(d, ignore_errors=True)  # șterge doar legăturile, nu fișierele lui Ollama
    for slug, m in want.items():
        d = root / slug
        d.mkdir(exist_ok=True)
        for link, target in ((d / f"{slug}.gguf", m["file"]),
                             (d / f"mmproj-{slug}.gguf", m["mmproj"])):
            if target is None:
                continue
            if link.is_symlink() and Path(os.readlink(link)) == target:
                continue
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(target)
        (d / ".ollama.json").write_text(json.dumps({"ollama": m["name"], "family": m["family"]}))
