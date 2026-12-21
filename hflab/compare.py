"""Două modele unul lângă altul."""
from html import escape
from hflab.chat import normalize_history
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
    out = [(f"GGUF · {_engine.short_name(v).replace('⚡ ', 'SSD · ')}", v) for l, v in _local.local_choices() if v.endswith(".gguf")]
    for label, url in hf_apps.SERVER_PRESETS.items():
        if url == "http://127.0.0.1:8080/v1":
            continue  # llama.cpp din Testare: folosim porturi proprii
        for m in hf_apps.server_models(url, timeout=0.5) or []:
            out.append((f"{label} · {m}", f"srv::{url}::{m}"))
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
            CMP[side]["selection"] = val
            msgs.append(f"**{side}:** ✅ {CMP[side]['name']} ({CMP[side]['device']})")
        except Exception as e:
            msgs.append(f"**{side}:** ❌ {friendly_error(e)[:300]}")
    return "  \n".join(msgs)


def portrait(side):
    """Folosește aceleași avatare ca în chat, cu referințe SVG proprii."""
    name = {"A": "milo", "B": "lyra"}[side]
    markup = (Path(__file__).parent / "web" / "chat-avatar.html").read_text()
    start = markup.index(f'<svg class="{name}"')
    svg = markup[start:markup.index("</svg>", start) + 6]
    prefix = f"cmp{side}{name}"
    svg = svg.replace(f'id="{name}', f'id="{prefix}').replace(f"#{name}", f"#{prefix}")
    return f'<div class="portrait face{side}">{svg}</div>'


def metrics(side, phase=None, elapsed=None, first=None, tokens=None, length=None, error=""):
    model = CMP[side]
    phase = phase or ("Pregătit" if model else "Neîncărcat")
    name = escape(model["name"]) if model else f"Model {side}"
    speed = None
    if tokens and tokens > 1 and first is not None and elapsed is not None and elapsed > first:
        speed = (tokens - 1) / (elapsed - first)
    values = [
        ("Durată", f"{elapsed:.1f} s" if elapsed is not None else "N/A"),
        ("Primul token", f"{first:.2f} s" if first is not None else "N/A"),
        ("Tokeni", str(tokens) if tokens is not None else "N/A"),
        ("tok/s", f"{speed:.1f}" if speed is not None else "N/A"),
    ]
    cells = "".join(f'<div><span>{label}</span><b>{value}</b></div>' for label, value in values)
    live = phase in ("Procesează", "Generează")
    warning = f'<div class="pairError">{escape(error)}</div>' if error else ""
    return (f'<div class="pairReading" data-live="{int(live)}" data-elapsed="{elapsed if elapsed is not None else ""}" '
            f'data-length="{length if length is not None else ""}" data-rate="{speed or ""}">'
            f'<div class="pairLine"><strong title="{name}">{name}</strong><span>{phase}</span></div>'
            f'<div class="pairNumbers">{cells}</div>{warning}</div>')


def reset_pair():
    return [], [], metrics("A"), metrics("B"), cmp_score()


def load_pair(a, b, ngl, nctx, threads, numa, progress=gr.Progress()):
    if not a or not b:
        raise gr.Error("Alege câte un model pentru fiecare panou.")
    result = cmp_load(a, b, ngl, nctx, threads, numa, progress)
    return "" if all(CMP.values()) else result, *reset_pair()


def stop_pair():
    for side in CMP:
        cmp_stop(side)
    return "Modelele au fost deconectate.", metrics("A"), metrics("B"), cmp_score()


def cmp_run(prompt, hist_a, hist_b, system_prompt, max_new, temperature, a=None, b=None):
    """Interogări succesive, cu cronometru separat și istoric propriu."""
    if not (prompt or "").strip():
        raise gr.Error("Scrie o întrebare pentru cele două modele.")
    if not all(CMP.values()):
        raise gr.Error("Încarcă întâi ambele modele.")
    if any("selection" in CMP[side] and CMP[side]["selection"] != selected
           for side, selected in (("A", a), ("B", b))):
        raise gr.Error("Selecția s-a schimbat. Apasă „Încarcă ambele” înainte să trimiți.")
    hists = {"A": normalize_history(hist_a), "B": normalize_history(hist_b)}
    stats = {side: metrics(side, "În așteptare") for side in CMP}
    question = {"role": "user", "content": prompt}
    for history in hists.values():
        history.append(question.copy())

    def frame():
        return list(hists["A"]), list(hists["B"]), stats["A"], stats["B"], ""

    for side, history in hists.items():
        msgs = [{"role": m["role"], "content": m["content"]} for m in history
                if isinstance(m.get("content"), str) and not m.get("metadata") and m["content"]]
        if system_prompt and system_prompt.strip():
            msgs.insert(0, {"role": "system", "content": system_prompt})
        info = {"reasoning": ""}
        stats[side] = metrics(side, "Procesează", elapsed=0)
        yield frame()
        start = time.perf_counter()
        first, out = None, ""
        try:
            history.append({"role": "assistant", "content": ""})
            for out, _, first in _engine.stream_generate(msgs, max_new, temperature, 0.95, info, model=CMP[side]):
                history[-1] = {"role": "assistant", "content": out or "Se pregătește răspunsul…"}
                stats[side] = metrics(side, "Generează", time.perf_counter() - start, first,
                                      info.get("completion_tokens"), len(out))
                yield frame()
            if not out:
                raise ValueError("Răspuns gol. Verifică limita de tokeni.")
            stats[side] = metrics(side, "Finalizat", time.perf_counter() - start, first,
                                  info.get("completion_tokens"), len(out))
        except Exception as exc:
            history.pop()
            stats[side] = metrics(side, "Eroare", time.perf_counter() - start, first,
                                  error=friendly_error(exc)[:400])
        yield frame()


def cmp_vote(choice, hist_a, hist_b):
    histories = [normalize_history(h or []) for h in (hist_a, hist_b)]
    if not all(CMP.values()) or any(len(h) < 2 or h[-1]["role"] != "assistant"
                                    or not h[-1]["content"] or h[-2]["role"] != "user" for h in histories):
        raise gr.Error("Poți vota după ce ambele modele au răspuns.")
    q = histories[0][-2]["content"]
    if histories[1][-2]["content"] != q:
        raise gr.Error("Ultimele răspunsuri nu corespund aceleiași întrebări.")
    with open(CMP_VOTES, "a") as f:
        f.write(json.dumps({"data": time.strftime("%Y-%m-%d %H:%M"), "A": CMP["A"]["name"], "B": CMP["B"]["name"],
                            "vot": choice, "intrebare": q[:200]}, ensure_ascii=False) + "\n")
    return cmp_score()


def cmp_score():
    """Scorul perechii curente din toate voturile salvate."""
    if not CMP["A"] or not CMP["B"] or not CMP_VOTES.exists():
        return "Preferințele se salvează local pentru fiecare pereche de modele."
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
