"""Descărcări cu progres, Stop/Resume și coadă."""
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
import hflab.local as _local
import hflab.search as _search


DL = {"status": "idle", "repo": None, "gguf": None, "files": [], "total": 0, "done": 0, "file": "",
      "msg": "", "stop": threading.Event(), "thread": None, "speed": 0.0, "seq": 0, "dest": "", "queue": []}


def _dl_worker(repo_id, gguf_files, dest=""):
    import httpx
    from huggingface_hub import hf_hub_url
    DL.update(status="running", msg="Pregătesc lista de fișiere…", done=0, total=0, speed=0.0)
    try:
        info = api().model_info(repo_id, files_metadata=True)
        files, variant, note = _search.download_plan(info, gguf_files)
        sizes = {s.rfilename: (s.size or 0) for s in (info.siblings or [])}
        target = local_dir_for(repo_id, dest)
        DL.update(files=files, total=sum(sizes.get(f, 0) for f in files), note=note)
        target.mkdir(parents=True, exist_ok=True)
        have = sum((target / f).stat().st_size for f in files if (target / f).exists())
        have += sum((target / (f + ".part")).stat().st_size for f in files if (target / (f + ".part")).exists())
        need, free = DL["total"] - have, shutil.disk_usage(target).free
        if need > free - 1e9:
            raise RuntimeError(f"Nu e loc pe disc: trebuie {human(need)}, sunt libere {human(free)} în `{target.parent}`.")
        headers = {"Authorization": f"Bearer {STATE['token']}"} if STATE["token"] else {}
        t_last, b_last = time.time(), 0
        for i, f in enumerate(files):
            dest = target / f
            dest.parent.mkdir(parents=True, exist_ok=True)
            expect = sizes.get(f, 0)
            if dest.exists() and (not expect or dest.stat().st_size == expect):
                DL["done"] += dest.stat().st_size
                continue
            part = dest.with_name(dest.name + ".part")
            offset = part.stat().st_size if part.exists() else 0
            DL["done"] += offset
            DL["file"] = f"{f} ({i + 1}/{len(files)})"
            h = dict(headers, **({"Range": f"bytes={offset}-"} if offset else {}))
            with httpx.stream("GET", hf_hub_url(repo_id, f), headers=h, follow_redirects=True,
                              timeout=httpx.Timeout(60, connect=15)) as r:
                if r.status_code == 200 and offset:  # serverul nu acceptă Range → o luăm de la capăt
                    DL["done"] -= offset
                    offset = 0
                elif r.status_code not in (200, 206):
                    r.read()
                    raise RuntimeError(f"HTTP {r.status_code} la {f}: {r.text[:200]}")
                with open(part, "ab" if offset else "wb") as out:
                    for chunk in r.iter_bytes(1024 * 1024):
                        out.write(chunk)
                        DL["done"] += len(chunk)
                        now = time.time()
                        if now - t_last >= 1:
                            DL["speed"] = (DL["done"] - b_last) / (now - t_last)
                            t_last, b_last = now, DL["done"]
                        if DL["stop"].is_set():
                            DL.update(status="stopped", msg="⏸️ Oprit. Apasă ▶️ Resume ca să continui de unde a rămas.")
                            return
            part.replace(dest)
        if any(f.endswith(".safetensors") for f in files):  # fără duplicate .bin vechi
            for old in target.rglob("pytorch_model*.bin"):
                old.unlink(missing_ok=True)
        meta = {"repo_id": repo_id, "pipeline_tag": info.pipeline_tag, "variant": variant,
                "library": info.library_name, "downloaded": time.strftime("%Y-%m-%d %H:%M")}
        (target / META_FILE).write_text(json.dumps(meta, indent=2))
        DL.update(status="done", file="", msg=f"✅ Descărcat **{repo_id}** ({human(DL['total'])}) → `{target}`")
        DL["seq"] += 1
        if DL["queue"]:  # următorul din coadă
            nxt = DL["queue"].pop(0)
            threading.Timer(1.0, start_download, args=nxt).start()
    except Exception as e:
        DL.update(status="error", msg=f"❌ {friendly_error(e)} — poți încerca ▶️ Resume.")


def start_download(repo_id, gguf_files, dest=None):
    repo_id = (repo_id or "").strip()
    dest = (dest or "").strip()
    if dest and not Path(dest).is_dir():
        return f"❌ Destinația `{dest}` nu există (HDD-ul e conectat?)."
    if not repo_id:
        return "Alege întâi un model."
    if DL["status"] == "running":
        item = (repo_id, list(gguf_files or []), dest)
        if repo_id == DL["repo"] or item in DL["queue"]:
            return f"**{repo_id}** se descarcă deja sau e în coadă."
        DL["queue"].append(item)
        return f"➕ Adăugat în coadă: **{repo_id}** (poziția {len(DL['queue'])}). Pornește singur după cel curent."
    DL["stop"].clear()
    DL.update(repo=repo_id, gguf=list(gguf_files or []), dest=dest)
    cfg = library.load_config()
    cfg["download_dest"] = dest
    if dest and not any(Path(dest) == Path(l) or Path(dest).is_relative_to(l) for l in library.libraries()):
        cfg.setdefault("libraries", []).append(str(Path(dest).resolve()))  # ca modelul să apară în Testare
    library.save_config(cfg)
    DL["thread"] = threading.Thread(target=_dl_worker, args=(repo_id, DL["gguf"], dest), daemon=True)
    DL["thread"].start()
    return f"⏳ Pornit: **{repo_id}** → `{local_dir_for(repo_id, dest)}`"


def clear_queue():
    n = len(DL["queue"])
    DL["queue"].clear()
    return f"Coada golită ({n} modele scoase)." if n else "Coada era goală."


def stop_download():
    if DL["status"] != "running":
        return "Nu rulează nicio descărcare."
    DL["stop"].set()
    return "Se oprește…"


def resume_download():
    if DL["status"] == "running":
        return "Descărcarea rulează deja."
    if not DL["repo"]:
        return "Nu e nimic de reluat. (Fișierele .part rămase se reiau automat la ⬇️ Descarcă.)"
    return start_download(DL["repo"], DL["gguf"], DL["dest"])


def download_progress(seen=0):
    """Apelat de un timer la fiecare secundă: bara 0–100% + text; anunță lista de modele la final."""
    total, done = DL["total"], DL["done"]
    pct = min(100.0, done * 100 / total) if total else (100.0 if DL["status"] == "done" else 0.0)
    color = {"running": "#f97316", "done": "#22c55e", "stopped": "#eab308", "error": "#ef4444"}.get(
        DL["status"], "#6b7280")
    if DL["status"] == "running" and total:
        eta = (total - done) / DL["speed"] if DL["speed"] > 0 else 0
        line = (f"{human(done)} / {human(total)} · {human(DL['speed'])}/s · rămas ~{int(eta // 60)}m {int(eta % 60)}s"
                f"<br><small>{DL['file']}</small>")
    else:
        line = DL["msg"] or ("Nicio descărcare în curs." if DL["status"] == "idle" else "")
        line = re.sub(r"`([^`]+)`", r"<code>\1</code>", re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", line))
    if DL["status"] == "idle":
        html = f"<div style='opacity:.7'>{line}</div>"
    else:
        html = (f"<div style='font-weight:600;margin-bottom:4px'>{DL['repo']} — {pct:.1f}%</div>"
                f"<div style='background:#374151;border-radius:6px;height:18px;overflow:hidden'>"
                f"<div style='width:{pct:.1f}%;background:{color};height:100%;transition:width .5s'></div></div>"
                f"<div style='margin-top:4px;font-size:.9em'>{line}</div>")
    if DL["queue"]:
        html += ("<div style='margin-top:6px;font-size:.9em'>⏭️ În coadă: " +
                 ", ".join(f"<b>{r}</b>" for r, _, _ in DL["queue"]) + "</div>")
    refresh = gr.update()
    if seen != DL["seq"]:
        refresh = gr.update(choices=_local.local_choices())
    return html, refresh, DL["seq"]


def last_download_value():
    """Valoarea din lista de modele (Testare) pentru ultimul repo descărcat; GGUF are prioritate."""
    if not DL.get("repo"):
        return None
    d = local_dir_for(DL["repo"], DL.get("dest") or "").resolve()
    hits = []
    for _, v in _local.local_choices():
        p = Path(v) if Path(v).is_absolute() else MODELS_DIR / v
        try:
            p = p.resolve()
        except OSError:
            continue
        if p == d or d in p.parents:
            hits.append(v)
    hits.sort(key=lambda v: (not str(v).lower().endswith(".gguf"), str(v)))
    return hits[0] if hits else None
