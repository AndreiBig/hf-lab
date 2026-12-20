"""Modele de pe HDD extern / alte foldere: navigare, copie pe SSD, verificare, ștergere."""
import gc
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
import gradio as gr
import httpx
import psutil
from huggingface_hub import HfApi, hf_hub_download
import app_manager
import library
import hf_apps
from huggingface_hub.utils import GatedRepoError, RepositoryNotFoundError, HfHubHTTPError

from hflab.core import *  # noqa: F401,F403
import hflab.engine as _engine
import hflab.local as _local
import hflab.servers as _servers


# ----------------------------------------------------------------------------- HDD extern / alte foldere
HDD_READ = 120e6  # ~120 MB/s: viteză tipică de citire a unui HDD extern pe USB


def mem_limits():
    vram = 0
    if cuda_ok():
        try:
            vram = torch_mod().cuda.get_device_properties(0).total_memory
        except Exception:
            pass
    return vram, psutil.virtual_memory().total


def fit_label(size, vram, ram):
    if vram and size < vram * 0.85:
        return "🟢 încape în VRAM"
    if size < (vram * 0.85 + ram * 0.75):
        return "🟡 VRAM + RAM (mai lent)" if vram else "🟡 în RAM"
    return "🔴 mai mare decât memoria"


def browse_table(path):
    """Scanează folderul și întoarce (rânduri, alegeri pentru dropdown, mesaj)."""
    path = (path or "").strip()
    if not path or not Path(path).is_dir():
        return [], gr.update(choices=[], value=None), f"❌ Folderul `{path}` nu există (HDD-ul e conectat?)."
    t0 = time.time()
    ms = library.scan(path)
    vram, ram = mem_limits()
    rows, choices = [], []
    for m in ms:
        load_s = m["size"] / HDD_READ
        rows.append([m["category"], m["name"], m["format"] + (f" {m['quant']}" if m["quant"] else ""),
                     library.human(m["size"]) + (f" ({m['parts']} părți)" if m["parts"] > 1 else ""),
                     "👁️ da" if m["mmproj"] else "—", fit_label(m["size"], vram, ram),
                     f"~{load_s / 60:.0f} min" if load_s >= 90 else f"~{load_s:.0f} s"])
        choices.append((f"{m['category']} / {m['name']} · {library.human(m['size'])}", m["path"]))
    try:
        free = shutil.disk_usage(path).free
        disk = f" · spațiu liber pe disc: **{human(free)}**"
    except OSError:
        disk = ""
    msg = (f"Găsite **{len(ms)}** modele în `{path}` ({time.time() - t0:.1f}s){disk}. "
           "Timpul de încărcare e estimat pentru un HDD pe USB (~120 MB/s); a doua oară e mai rapid "
           "dacă modelul a rămas în memoria cache.")
    if not ms:
        msg = f"Niciun model (GGUF / Transformers / Diffusers) în `{path}` și subfolderele lui.{disk}"
    return rows, gr.update(choices=choices, value=choices[0][1] if choices else None), msg


def browse_go(path):
    path = str(Path((path or "").strip() or "/").expanduser())
    return (path, gr.update(choices=library.subfolders(path), value=None), *browse_table(path))


def browse_up(path):
    return browse_go(str(Path(path or "/").parent))


def browse_into(path, sub):
    if not sub:
        return (gr.update(),) * 6
    return browse_go(str(Path(path) / sub))


def libraries_md():
    libs = library.libraries()
    if not libs:
        return "_Nicio bibliotecă salvată. Adaugă un folder ca modelele lui să apară mereu în 🧪 Testare._"
    lines = []
    for lib in libs:
        ok = Path(lib).is_dir()
        lines.append(f"- {'✅' if ok else '⚠️ deconectat'} `{lib}`")
    return "**Biblioteci salvate** (modelele de aici apar în 🧪 Testare și la 🔌 Servere locale):\n" + "\n".join(lines)


def lib_add(path):
    msg = library.add_library(path)
    return msg, libraries_md(), gr.update(choices=library.drives()), gr.update(choices=_local.local_choices())


def lib_remove(path):
    msg = library.remove_library(path)
    return msg, libraries_md(), gr.update(choices=library.drives()), gr.update(choices=_local.local_choices())


def hdd_to_testare(path):
    if not path:
        return "Alege un model din listă.", gr.update(), gr.update()
    choices = _local.local_choices()
    if path not in [v for _, v in choices]:
        m = next((x for x in library.scan(Path(path).parent, 0) if x["path"] == path), None)
        choices.append((library.label(m, str(Path(path).parent.parent)) if m else path, path))
    p = Path(path)
    size = sum(f.stat().st_size for f in p.parent.glob(library.SHARD.sub("-*.gguf", p.name))) if \
        library.SHARD.search(p.name) else (p.stat().st_size if p.is_file() else 0)
    vram, ram = mem_limits()
    warn = ""
    if size > ram * 0.8:
        warn = (f"\n\n⚠️ Modelul are {human(size)}, mai mult decât RAM-ul ({human(ram)}): în 🧪 Testare (CPU) va fi "
                "foarte lent. Mai bine **🦙 Pornește cu llama.cpp** (folosește și placa video).")
    task = _engine.on_pick_local(path)
    return (f"✅ Ales în 🧪 Testare: `{p.name}`. Mergi în tab-ul 🧪 Testare și apasă ▶️ Încarcă modelul. "
            f"Prima încărcare de pe HDD durează ~{max(1, size / HDD_READ / 60):.0f} min.{warn}",
            gr.update(choices=choices, value=path), task)


def _bar(progress, label):
    t0 = time.time()

    def cb(done, total, fname):
        sp = done / max(time.time() - t0, 1e-3)
        progress(done / total if total else 0,
                 desc=f"{label} {fname} · {human(done)} / {human(total)} · {human(sp)}/s")
    return cb


def hdd_copy_ssd(path, progress=gr.Progress()):
    if not path:
        return "Alege un model din listă.", gr.update()
    if not _engine.on_slow_disk(path):
        return "Modelul e deja pe discul intern (SSD).", gr.update()
    dest = MODELS_DIR / SSD_CACHE
    dest.mkdir(exist_ok=True)
    t0 = time.time()
    try:
        new = library.copy_model(path, dest, _bar(progress, "Copiez"))
    except Exception as e:
        return f"❌ {e}", gr.update()
    rel = str(Path(new).relative_to(MODELS_DIR))
    return (f"⚡ Copiat pe SSD în {time.time() - t0:.0f}s → `{rel}`. Am ales copia în 🧪 Testare: se încarcă de "
            f"câteva ori mai repede. Când termini, golește copiile cu 🧹.",
            gr.update(choices=_local.local_choices(), value=rel))


def ssd_cache_info():
    d = MODELS_DIR / SSD_CACHE
    if not d.exists():
        return "Nicio copie pe SSD."
    size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    n = len([x for x in d.iterdir() if x.is_dir()])
    return f"Copii pe SSD: **{n}** modele, **{human(size)}** în `{d}`."


def ssd_cache_clear():
    d = MODELS_DIR / SSD_CACHE
    if MODEL.get("path") and d.exists() and Path(MODEL["path"]).resolve().is_relative_to(d.resolve()):
        _engine.unload_model()
    size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0
    if d.exists():
        shutil.rmtree(d)
    return f"🧹 Am șters copiile de pe SSD ({human(size)}). Originalele de pe HDD rămân.", \
        gr.update(choices=_local.local_choices())


def hdd_verify(path, progress=gr.Progress()):
    if not path:
        return "Alege un model din listă.", gr.update(visible=False)
    t0 = time.time()
    ok, rows, source = library.verify_model(path, api(), _bar(progress, "Verific"))
    head = ("✅ Model întreg" if ok else "❌ Probleme găsite") + f" · {time.time() - t0:.0f}s"
    head += f" · sume de control din {source}" if source else \
        " · nu există sume de control (am verificat doar antetul GGUF și părțile)"
    return head, gr.update(value=rows, visible=True)


HDD_DEL = {"path": None, "t": 0}


def hdd_delete(path, folder):
    """Prima apăsare arată ce se șterge; a doua (în 15 s) șterge definitiv."""
    keep = (gr.update(),) * 5
    if not path:
        return ("Alege un model din listă.", *keep)
    try:
        targets, size, what = library.delete_plan(path)
    except ValueError as e:
        return (f"❌ {e}", *keep)
    if HDD_DEL["path"] != path or time.time() - HDD_DEL["t"] > 15:
        HDD_DEL.update(path=path, t=time.time())
        return (f"⚠️ Se va șterge **definitiv** {what}: **{human(size)}**, de pe `{targets[0].parent}`. "
                "Nu se poate recupera. Apasă din nou 🗑️ Șterge de pe disc în 15 secunde ca să confirmi.", *keep)
    HDD_DEL.update(path=None, t=0)
    # eliberează modelul dacă e folosit
    if MODEL.get("path") and any(Path(MODEL["path"]).resolve().is_relative_to(t) for t in targets):
        _engine.unload_model()
    for p in app_manager._procs("llama.cpp"):
        try:
            if any(str(t) in " ".join(p.cmdline()) for t in targets):
                app_manager.stop("llama.cpp")
                time.sleep(1)
                break
        except Exception:
            pass
    try:
        size, what = library.delete_model(path)
    except Exception as e:
        return (f"❌ Ștergerea a eșuat: {e}", *keep)
    rows, pick, msg = browse_table(folder)
    return (f"🗑️ Șters {what} ({human(size)}).", rows, pick, msg, gr.update(choices=_local.local_choices()),
            gr.update(choices=_servers.mgr_model_choices()))


def hdd_llamacpp(path):
    if not path or not path.endswith(".gguf"):
        return "Alege un model GGUF din listă."
    if not app_manager.find("llama.cpp"):
        return "llama.cpp nu e instalat: instalează-l din 🔌 Servere locale → 🧩 Instalează / dezinstalează aplicații."
    if app_manager.server_running("llama.cpp"):
        app_manager.stop("llama.cpp")
        time.sleep(1)
    msg = app_manager.start("llama.cpp", path)
    mm = library.mmproj_for(path)
    size = Path(path).stat().st_size
    return (msg + f"\n\nÎncărcarea de pe HDD durează ~{max(1, size / HDD_READ / 60):.0f} min; urmărește starea în "
            "🔌 Servere locale (⏳ → 🟢). Apoi acolo: Aplicație **llama.cpp** → 🔗 Folosește pentru testare."
            + ("\n\n👁️ Am pornit și proiectorul de imagine (vision): modelul poate primi imagini." if mm else ""))
