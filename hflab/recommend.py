"""Recomandări: modele GGUF populare, de la autori de încredere, care merg bine pe acest calculator."""
import math
import re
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


MOE_ARCH = ("qwen2moe", "qwen3moe", "qwen35moe", "gpt-oss", "glm4moe", "deepseek2", "llama4", "granitemoe",
            "olmoe", "hunyuan-moe", "ernie4_5-moe", "bailingmoe", "dots1", "smallthinker", "grovemoe")
# parametri activi pe token pentru MoE fără „A3B” în nume
MOE_ACTIVE = {"gpt-oss-20b": 3.6e9, "gpt-oss-120b": 5.1e9}
BIG_CAT = "Mari (placă + RAM)"


def active_params(m_id, arch, total):
    """Parametri folosiți la fiecare token: la MoE doar o parte (ex. Qwen3-30B-A3B → 3B), altfel toți."""
    name = m_id.split("/")[-1].lower()
    a = re.search(r"(?:^|[-_])a(\d+(?:\.\d+)?)b(?:$|[-_.])", name)
    if a:
        return float(a.group(1)) * 1e9
    for k, v in MOE_ACTIVE.items():
        if k in name:
            return v
    if arch.startswith(MOE_ARCH) or "moe" in arch:
        return total / 8  # estimare grosieră: de obicei 1/8–1/10 din experți sunt activi
    return total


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
        active = active_params(m.id, arch, params)
        cat = category(m)
        if not on_gpu and active < params / 2:
            # MoE care nu încape pe placă: rulează bine cu experții în RAM (puțini parametri activi pe token)
            if active > 25e9:
                continue  # prea mulți parametri activi: sub ~3 cuvinte/s din RAM
            cat, fit = BIG_CAT, "🟡 placă + RAM (MoE, merge bine)"
        elif not on_gpu and active * 0.61 > 8e9:
            continue  # model dens mare, în mare parte pe procesor: sub ~2 cuvinte/s, nu îl recomandăm
        # preferă: încape pe placă, recent, popular
        pop = (m.downloads or 0) * (1.0 if age < 400 else 0.3)
        # la modelele mari: întâi cele mai mari care încap (calitate), apoi popularitatea
        score = (True, round(math.log2(params)), pop) if cat == BIG_CAT else (on_gpu, 0, pop)
        cands.append((cat, score, m, size, fit, age, active))
    out = []
    for cat in ("Conversație", "Cod", "Raționament", "Imagini + text", BIG_CAT):
        rows = sorted((c for c in cands if c[0] == cat), key=lambda c: c[1], reverse=True)
        # o singură variantă per model de bază (același nume de la autori diferiți)
        base_seen, buckets = set(), {}
        n = 0
        for _, _, m, size, fit, age, active in rows:
            base = re.sub(r"-(gguf|mtp)", "", m.id.split("/")[-1].lower())
            if base in base_seen:
                continue
            base_seen.add(base)
            if cat == BIG_CAT:  # cel mult 2 modele de aceeași mărime, ca lista să arate mai multe variante
                bucket = round(math.log2((m.gguf or {}).get("total", 1)))
                if buckets.get(bucket, 0) >= 2:
                    continue
                buckets[bucket] = buckets.get(bucket, 0) + 1
            p = (m.gguf or {}).get("total", 0)
            pstr = f"{p / 1e9:.1f}B" + (f" ({active / 1e9:.1f}B activi)" if active < p / 2 else "")
            row = [cat, m.id, pstr, human(size), fit, f"{m.downloads or 0:,}".replace(",", "."),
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
           "estimată pentru varianta Q4_K_M. „Mari (placă + RAM)” = modele MoE care nu încap pe placă, dar merg "
           "bine cu restul în RAM: la fiecare cuvânt lucrează doar o parte din model. "
           "Alege un rând ca să vezi fișierele și să descarci.")
    return [r for r, _ in rec], msg
