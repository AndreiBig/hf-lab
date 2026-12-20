"""Recomandări: modele GGUF populare, de la autori de încredere, care merg bine pe acest calculator."""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from hflab.core import *  # noqa: F401,F403
import hflab.local as _local

TRUSTED = ["ggml-org", "unsloth", "bartowski", "lmstudio-community", "Qwen", "google", "microsoft", "mistralai",
           "meta-llama", "ibm-granite", "deepseek-ai", "nvidia", "HuggingFaceTB", "allenai", "openai", "zai-org"]
BAD_WORDS = ("uncensored", "abliterated", "heretic", "nsfw", "erotic", "jailbreak", "roleplay")
ARCH_OK = ("llama", "qwen2", "qwen3", "qwen35", "gemma", "phi", "mistral", "granite", "glm", "deepseek", "olmo",
           "smollm", "gpt-oss", "nemotron", "exaone", "command", "falcon", "minicpm", "lfm", "seed", "hunyuan")
HEADERS = ["categorie", "model", "parametri", "Q4 ~mărime", "pe acest calculator", "descărcări", "actualizat"]
_CACHE = {"t": 0.0, "models": []}


def _fetch_author(author):
    from huggingface_hub import HfApi
    api = HfApi()
    out = []
    for tag in ("text-generation", "image-text-to-text"):
        try:
            out += list(api.list_models(author=author, filter="gguf", pipeline_tag=tag, sort="downloads", limit=40,
                                        expand=["gguf", "downloads", "lastModified", "tags", "pipeline_tag"]))
        except Exception:
            pass
    return out


def fetch(max_age=6 * 3600):
    """Modelele candidate (memorate 6 ore)."""
    if time.time() - _CACHE["t"] < max_age and _CACHE["models"]:
        return _CACHE["models"]
    with ThreadPoolExecutor(8) as ex:
        ms = [m for lst in ex.map(_fetch_author, TRUSTED) for m in lst]
    _CACHE.update(t=time.time(), models=ms)
    return ms


def category(m):
    i, tags = m.id.lower(), [t.lower() for t in (m.tags or [])]
    if m.pipeline_tag == "image-text-to-text" or "vision" in i or "-vl" in i:
        return "Imagini + text"
    if any(w in i for w in ("coder", "code", "devstral", "starcoder")):
        return "Cod"
    if any(w in i for w in ("thinking", "-r1", "reason", "qwq")) or "reasoning" in tags:
        return "Raționament"
    return "Conversație"


def estimate_q4(params):
    """Mărimea aproximativă a variantei Q4_K_M (~4,85 biți pe parametru)."""
    return params * 0.61 + 0.2e9


def recommend(per_cat=5, models=None):
    """[(rând tabel, repo)] cele mai descărcate modele care încap, pe categorii."""
    vram, ram = _local.mem_totals()
    now = datetime.now(timezone.utc)
    seen, cands = set(), []
    for m in models if models is not None else fetch():
        g = getattr(m, "gguf", None) or {}
        params, arch = g.get("total") or 0, (g.get("architecture") or "").lower()
        name = m.id.lower()
        if m.id in seen or not params or any(w in name for w in BAD_WORDS) or "-base" in name or "sft" in name:
            continue
        if not arch.startswith(ARCH_OK) or arch.startswith("qwen4exp"):
            continue
        seen.add(m.id)
        size = estimate_q4(params)
        fit = _local.fit_badge(size)
        if fit.startswith("🔴") or "prea mare" in fit:
            continue
        age = (now - m.last_modified).days if m.last_modified else 999
        on_gpu = bool(vram) and size * 1.15 < vram * 0.9
        # preferă: încape pe placă, recent, popular
        score = (on_gpu, (m.downloads or 0) * (1.0 if age < 400 else 0.3))
        cands.append((category(m), score, m, size, fit, age))
    out = []
    for cat in ("Conversație", "Cod", "Raționament", "Imagini + text"):
        rows = sorted((c for c in cands if c[0] == cat), key=lambda c: c[1], reverse=True)
        # o singură variantă per model de bază (același nume de la autori diferiți)
        base_seen = set()
        n = 0
        for _, _, m, size, fit, age in rows:
            base = m.id.split("/")[-1].lower().replace("-gguf", "")
            if base in base_seen:
                continue
            base_seen.add(base)
            p = (m.gguf or {}).get("total", 0)
            row = [cat, m.id, f"{p / 1e9:.1f}B", human(size), fit, f"{m.downloads or 0:,}".replace(",", "."),
                   m.last_modified.strftime("%Y-%m-%d") if m.last_modified else ""]
            out.append((row, m.id))
            n += 1
            if n >= per_cat:
                break
    return out


def ui_recommend():
    import gradio as gr
    try:
        rec = recommend()
    except Exception as e:
        raise gr.Error(f"Nu pot citi lista de pe Hugging Face: {e}", print_exception=False)
    vram, ram = _local.mem_totals()
    msg = (f"Pentru **{vram / 2 ** 30:.0f} GB** pe placa video și **{ram / 2 ** 30:.0f} GB** RAM. Mărimea e "
           "estimată pentru varianta Q4_K_M. Alege un rând ca să vezi fișierele și să descarci.")
    return [r for r, _ in rec], msg
