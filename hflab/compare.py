"""Două modele unul lângă altul."""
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


# ----------------------------------------------------------------------------- două modele unul lângă altul
CMP = {"A": None, "B": None}
CMP_PORTS = {"A": 8081, "B": 8082}
CMP_VOTES = BASE / "comparatii.jsonl"


def cmp_choices():
    out = [(f"📦 {_engine.short_name(v)}", v) for l, v in _local.local_choices() if v.endswith(".gguf")]
    for label, url in hf_apps.SERVER_PRESETS.items():
        if url == "http://127.0.0.1:8080/v1":
            continue  # llama.cpp din Testare: folosim porturi proprii
        for m in hf_apps.server_models(url, timeout=0.5) or []:
            out.append((f"🔌 {label}: {m}", f"srv::{url}::{m}"))
    return out


def cmp_stop(side):
    p = app_manager.SERVERS.pop(f"llama.cpp:{CMP_PORTS[side]}", None)
    if p and p.poll() is None:
        import signal
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(10)
        except Exception:
            pass
    CMP[side] = None


def cmp_load(a, b, ngl, nctx, threads, numa, progress=gr.Progress()):
    msgs = []
    for side, val in (("A", a), ("B", b)):
        cmp_stop(side)
        if not val:
            msgs.append(f"**{side}:** —")
            continue
        try:
            if val.startswith("srv::"):
                _, url, m = val.split("::", 2)
                CMP[side] = {"kind": "openai", "obj": {"url": url, "model": m, "key": None}, "name": m,
                             "device": url, "tok": None}
            else:
                path = MODELS_DIR / val
                progress(0.1 if side == "A" else 0.55, desc=f"Încarc {side}: {_engine.short_name(val)}…")
                url, m, mm = _engine.start_llama_server(path, ngl, nctx, threads, numa, None, port=CMP_PORTS[side])
                CMP[side] = {"kind": "openai", "obj": {"url": url, "model": m, "key": None}, "name": _engine.short_name(val),
                             "device": "llama.cpp" + (" · 👁️" if mm else ""), "tok": None}
            msgs.append(f"**{side}:** ✅ {CMP[side]['name']} ({CMP[side]['device']})")
        except Exception as e:
            msgs.append(f"**{side}:** ❌ {friendly_error(e)[:300]}")
    return "  \n".join(msgs)


def cmp_run(prompt, hist_a, hist_b, system_prompt, max_new, temperature):
    """Același mesaj la ambele modele, pe rând (ca vitezele să fie corecte)."""
    hist_a, hist_b = list(hist_a or []), list(hist_b or [])
    stats = {"A": "", "B": ""}
    if not prompt.strip():
        yield hist_a, hist_b, "", "", ""
        return
    if not CMP["A"] or not CMP["B"]:
        yield hist_a, hist_b, "Încarcă întâi ambele modele.", "", prompt
        return
    hists = {"A": hist_a, "B": hist_b}
    for side in ("A", "B"):
        h = hists[side]
        api = [{"role": m["role"], "content": m["content"]} for m in h
               if isinstance(m.get("content"), str) and not m.get("metadata")]
        msgs = ([{"role": "system", "content": system_prompt}] if system_prompt.strip() else []) + api + \
            [{"role": "user", "content": prompt}]
        h += [{"role": "user", "content": prompt}, {"role": "assistant", "content": ""}]
        t0, n, ttft, info = time.time(), 0, None, {"reasoning": ""}
        try:
            for out, n, ttft in _engine.stream_generate(msgs, max_new, temperature, 0.95, info, model=CMP[side]):
                h[-1]["content"] = out or ("💭 gândește… " + info["reasoning"][-200:])
                stats[side] = f"generez… {time.time() - t0:.1f}s"
                yield hist_a, hist_b, stats["A"], stats["B"], ""
            el = time.time() - t0
            gen = max(el - (ttft or 0), 1e-6)
            stats[side] = f"**{n} tokeni** · {el:.1f}s · primul token {ttft or 0:.2f}s · **{(n or 0) / gen:.1f} tok/s**"
        except Exception as e:
            stats[side] = f"❌ {friendly_error(e)}"
        yield hist_a, hist_b, stats["A"], stats["B"], ""


def cmp_vote(choice, hist_a):
    if not CMP["A"] or not CMP["B"] or not hist_a:
        return cmp_score()
    q = next((m["content"] for m in reversed(hist_a) if m["role"] == "user"), "")
    with open(CMP_VOTES, "a") as f:
        f.write(json.dumps({"data": time.strftime("%Y-%m-%d %H:%M"), "A": CMP["A"]["name"], "B": CMP["B"]["name"],
                            "vot": choice, "intrebare": q[:200]}, ensure_ascii=False) + "\n")
    return cmp_score()


def cmp_score():
    """Scorul perechii curente din toate voturile salvate."""
    if not CMP["A"] or not CMP["B"] or not CMP_VOTES.exists():
        return "Votează după fiecare răspuns: voturile se salvează în `comparatii.jsonl`."
    a, b = CMP["A"]["name"], CMP["B"]["name"]
    wa = wb = tie = 0
    for line in CMP_VOTES.read_text().splitlines():
        d = json.loads(line)
        pair = (d["A"], d["B"])
        if pair == (a, b):
            wa += d["vot"] == "A"; wb += d["vot"] == "B"; tie += d["vot"] == "="
        elif pair == (b, a):
            wa += d["vot"] == "B"; wb += d["vot"] == "A"; tie += d["vot"] == "="
    return f"Scor: **{a}** {wa} · egal {tie} · **{b}** {wb}"
