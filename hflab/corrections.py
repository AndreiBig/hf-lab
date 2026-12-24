"""Corecturi din chat: un răspuns modificat de tine devine exemplu de antrenare."""
import hashlib
import json
import threading
import time

import gradio as gr

from . import lora, sources
from .confirmation import confirmed

STORE = lora.DATA_DIR / "corecturi.json"
OUTPUT = lora.DATA_DIR / "din_corecturi.jsonl"
LOCK = threading.RLock()


def load():
    try:
        return [i for i in json.loads(STORE.read_text()) if isinstance(i, dict) and {"id", "q", "a", "old"} <= set(i)]
    except (OSError, ValueError, TypeError):
        return []


def _save(items):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(items, ensure_ascii=False, indent=1))
    temp.replace(STORE)
    if items:
        OUTPUT.write_text("".join(json.dumps({"messages": [{"role": "user", "content": i["q"]},
                                                           {"role": "assistant", "content": i["a"]}], "sursa": "corectură"},
                                             ensure_ascii=False) + "\n" for i in items))
    else:
        OUTPUT.unlink(missing_ok=True)


def record(chat_id, question, old, new, model=""):
    """Reține corectura. Dacă revii la textul modelului, exemplul dispare. Întoarce mesajul pentru pagină."""
    old, new = sources.strip(old).strip(), sources.strip(new).strip()
    key = hashlib.sha1(f"{chat_id}\n{question}".encode()).hexdigest()[:12]
    with LOCK:
        items = load()
        before = next((i for i in items if i["id"] == key), None)
        original = before["old"] if before else old
        items = [i for i in items if i["id"] != key]
        if not new or new == original:
            _save(items)
            return "Răspunsul este cel al modelului; nu rămâne ca exemplu de antrenare."
        items.append({"id": key, "q": question, "a": new, "old": original, "model": model or "", "date": time.strftime("%Y-%m-%d %H:%M")})
        _save(items)
    return f"✏️ Corectura este salvată ca exemplu de antrenare ({len(items)} în total, în Antrenare → „Corecturi din chat”)."


def choices():
    return [(f"{i['q'][:70]} → {i['a'][:90]}", i["id"]) for i in reversed(load())]


def summary():
    n = len(load())
    return (f"**{n} {'corectură' if n == 1 else 'corecturi'}.** Le alegi la „Date de antrenare” ca `din_corecturi.jsonl`." if n else
            "Încă nicio corectură. În Testare / Chat AI apasă creionul de lângă un răspuns greșit și scrie varianta bună.")


def remove(ids, session):
    ids = set(ids or [])
    if not ids:
        raise gr.Error("Bifează corecturile pe care vrei să le scoți.", print_exception=False)
    if not confirmed(session, tuple(sorted(ids))):
        return gr.skip(), f"⚠️ Apasă din nou în 15 s ca să scoți definitiv {len(ids)} corecturi."
    with LOCK:
        _save([i for i in load() if i["id"] not in ids])
    return gr.update(choices=choices(), value=[]), summary()
