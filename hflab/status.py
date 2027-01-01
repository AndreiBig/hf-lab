"""Bara de stare de sus: model încărcat, memorie, descărcare, servere — vizibilă din orice tab."""
import html
import time

import httpx
import psutil

from hflab.core import *  # noqa: F401,F403
import hflab.compare as _compare
import hflab.downloads as _downloads
import hflab.engine as _engine
import hflab.gpu as _gpu
import hf_apps

_OLLAMA = {"t": 0.0, "models": []}


def gpu_mem():
    """(folosit, total) în octeți, sau None."""
    row = _gpu.query("memory.used,memory.total", timeout=3)
    values = [_gpu.number(x) for x in row[0]] if row else []
    return (values[0] * 1024 ** 2, values[1] * 1024 ** 2) if len(values) == 2 and None not in values and values[1] else None


def ollama_loaded(max_age=10):
    """Modelele pe care Ollama le ține în memorie (ocupă placa video). Verificat cel mult la 10 s."""
    if time.time() - _OLLAMA["t"] > max_age:
        _OLLAMA["t"] = time.time()
        try:
            r = httpx.get(hf_apps._ollama_url().removesuffix("/v1") + "/api/ps", timeout=0.5)
            _OLLAMA["models"] = [(m["name"], m.get("size_vram", 0)) for m in r.json().get("models", [])]
        except Exception:
            _OLLAMA["models"] = []
    return _OLLAMA["models"]


def _bar(frac):
    color = "#22c55e" if frac < 0.7 else "#eab308" if frac < 0.9 else "#ef4444"
    return (f"<span class='sb-bar'><span style='width:{min(frac, 1) * 100:.0f}%;background:{color}'></span></span>")


def _item(icon, text, title=""):
    return f"<span class='sb-item' title='{html.escape(title, quote=True)}'>{text}</span>"


def status_html():
    items = []
    # model
    if MODEL.get("kind"):
        name = html.escape(_engine.short_name(MODEL["name"]))
        where = "placa video" if MODEL.get("owned") or "cuda" in str(MODEL.get("device", "")) else "CPU"
        items.append(_item("🧪", f"<b>{name}</b> · {where}", MODEL.get("device", "")))
    else:
        items.append(_item("🧪", "<span class='sb-dim'>HF Lab · niciun model încărcat local</span>"))
    side = [s for s, v in _compare.CMP.items() if v]
    if side:
        items.append(_item("⚖️", f"comparație: {len(side)} model(e) pornite"))
    # memorie
    g = gpu_mem()
    if g:
        used, total = g
        items.append(_item("🎮", f"{_bar(used / total)} VRAM {used / 2 ** 30:.1f}/{total / 2 ** 30:.0f} GB", "memorie placă video"))
    elif _gpu.problem():
        items.append(_item("⚠️", f"⚠️ {html.escape(_gpu.problem())}", _gpu.problem()))
    vm = psutil.virtual_memory()
    items.append(_item("🧠", f"{_bar(vm.percent / 100)} RAM {(vm.total - vm.available) / 2 ** 30:.0f}/{vm.total / 2 ** 30:.0f} GB",
                       "memorie RAM"))
    # Ollama ține modele pe placă
    om = ollama_loaded()
    if om:
        names = ", ".join(html.escape(n) for n, _ in om)
        vram = sum(v for _, v in om)
        items.append(_item("🦙", f"Ollama ține în memorie: {names}" + (f" ({vram / 2 ** 30:.1f} GB)" if vram else ""),
                           "Ollama eliberează singur memoria după ~5 minute fără folosire"))
    # descărcare
    DL = _downloads.DL
    if DL["status"] == "running":
        pct = DL["done"] * 100 / DL["total"] if DL["total"] else 0
        items.append(_item("⬇️", f"{_bar(pct / 100)} {html.escape(str(DL['repo']))} {pct:.0f}%"
                           + (f" · +{len(DL['queue'])} în coadă" if DL["queue"] else "")))
    elif DL["status"] == "done" and DL.get("repo"):
        items.append(_item("✅", f"descărcat: {html.escape(str(DL['repo']))}"))
    return "<div class='hf-status'>" + "".join(items) + "</div>"


CSS = """
.hf-status { display:flex; flex-wrap:wrap; gap:6px 18px; align-items:center; padding:8px 12px; border-radius:10px;
  background: var(--block-background-fill); border:1px solid var(--border-color-primary); font-size:.9em; }
.sb-item { white-space:normal; min-width:0; max-width:100%; overflow-wrap:anywhere; line-height:1.45; display:inline-flex; align-items:center; gap:6px; }
.sb-dim { opacity:.65; }
.sb-item .lab-inline { white-space:normal; min-width:0; max-width:100%; overflow-wrap:anywhere; }
.sb-bar { flex-shrink:0; display:inline-block; width:54px; height:8px; border-radius:4px; background:var(--neutral-700, #374151);
  overflow:hidden; vertical-align:middle; }
.sb-bar > span { display:block; height:100%; }
"""
