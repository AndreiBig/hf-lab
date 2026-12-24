"""Bucăți comune pentru lucrările lungi (lot, clasament, coada de noapte): cine folosește placa, încărcare, un răspuns."""
import re
import threading
import time

from . import dialog, engine as _engine
from .core import CHAT_TASKS, MODEL

NOW = {"who": "", "night": None}  # night = id-ul firului cozii, cât timp rulează
_LOCK = threading.Lock()


def in_night():
    return NOW["night"] == threading.get_ident()


def claim(who):
    """Rezervă modelul pentru o lucrare. True = trebuie eliberat cu release(); False = face parte din coada de noapte."""
    with _LOCK:
        if in_night():
            return False
        if NOW["who"]:
            raise RuntimeError(f"Acum rulează {NOW['who']}. Așteaptă să termine sau oprește.")
        NOW["who"] = who
        return True


def release(mine=True):
    if mine:
        NOW["who"] = ""


def blocked():
    """Mesaj dacă modelele sunt folosite de coada de noapte, altfel gol."""
    if NOW["night"] and not in_night():
        return "Coada de noapte folosește acum modelele. O găsești în Teste → Coada de noapte, unde o poți opri."
    return ""


def load(name, settings):
    """Încarcă modelul și întoarce secundele; settings = (motor, straturi, context, thread-uri, numa)."""
    engine, ngl, nctx, threads, numa = settings
    t0 = time.time()
    res = _engine.load_model(name, _engine.on_pick_local(name), "auto", ngl, threads, nctx, engine, numa,
                             progress=lambda *a, **k: None)
    if not MODEL["kind"] or MODEL["task"] not in CHAT_TASKS:
        _engine.unload_model()
        raise RuntimeError(str(res[0]).lstrip("❌ ")[:300])
    return time.time() - t0


def ask(content, max_new=800, temperature=0.2, system="", stop=None):
    """(răspuns fără „gândire”, tokeni pe secundă) de la modelul încărcat."""
    info = {}
    if MODEL["kind"] == "openai":
        info["body"] = dialog.no_think(MODEL["obj"]["url"], MODEL.get("owned"))
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    text, n, ttft, t0 = "", None, None, time.time()
    gen = _engine.stream_generate(msgs, max_new, temperature, 0.95, info)
    for text, n, ttft in gen:
        if stop is not None and stop.is_set():
            gen.close()
            break
    spent = time.time() - t0 - (ttft or 0)
    text = re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()
    return text, (n / spent if n and n > 1 and spent > 0 else 0.0)
