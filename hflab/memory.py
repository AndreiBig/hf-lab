"""Memorie: lucruri reținute despre utilizator, trimise modelului la fiecare conversație (ca la Claude / ChatGPT).

Se adaugă: scrise de mână în ⚙️ Setări, din chat („ține minte că…”), sau propuse de model și aprobate în Setări.
Fișier: memorie.json — {"items": [{"id", "text", "on", "src", "added"}], "pending": [...]}."""
import json
import re
import time
import uuid

from hflab.core import BASE

FILE = BASE / "memorie.json"
MAX_ITEMS = 60
SOURCES = {"manual": "scrisă de tine", "chat": "din chat", "model": "propusă de model"}
REMEMBER = re.compile(r"^\s*(?:te rog[, ]+)?(?:ține|tine|reține|retine|memorează|memoreaza)(?: minte)?"
                      r"(?: (?:că|ca|faptul că|faptul ca))?\s*[:,-]?\s*(.{3,300})$", re.I | re.S)


def load():
    try:
        d = json.loads(FILE.read_text())
        return {"items": list(d.get("items") or []), "pending": list(d.get("pending") or [])}
    except (OSError, ValueError):
        return {"items": [], "pending": []}


def save(d):
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1))


def _norm(t):
    return re.sub(r"\s+", " ", str(t or "")).strip().rstrip(".").strip()


def _known(d, text):
    t = _norm(text).lower()
    return any(_norm(i["text"]).lower() == t for i in d["items"] + d["pending"])


def add(text, src="manual", pending=False):
    """Adaugă un lucru reținut (sau o propunere). Întoarce textul adăugat sau "" dacă există / e gol."""
    text = _norm(text)
    if len(text) < 3:
        return ""
    d = load()
    if _known(d, text):
        return ""
    item = {"id": uuid.uuid4().hex[:10], "text": text, "on": True, "src": src,
            "added": time.strftime("%Y-%m-%d %H:%M")}
    d["pending" if pending else "items"].append(item)
    d["items"] = d["items"][-MAX_ITEMS:]
    save(d)
    return text


def remember_request(user_text):
    """„Ține minte că lucrez pe Linux Mint” → „lucrez pe Linux Mint” (sau None)."""
    m = REMEMBER.match(user_text or "")
    if not m:
        return None
    first = re.split(r"(?<=[.!?])\s+|\n", m.group(1).strip(), maxsplit=1)[0]  # doar prima propoziție
    return _norm(first) or None


def block():
    """Textul pus în instrucțiunile de sistem ("" dacă memoria e goală)."""
    items = [i["text"] for i in load()["items"] if i.get("on", True)]
    if not items:
        return ""
    return ("Ce știi despre utilizator (din conversațiile anterioare; folosește doar când e relevant, "
            "nu le enumera fără motiv):\n" + "\n".join(f"- {t}" for t in items))


def with_memory(system_prompt, use=True):
    mem = block() if use else ""
    return "\n\n".join(x for x in ((system_prompt or "").strip(), mem) if x)


PROPOSE_PROMPT = ("Din conversația de mai sus, scrie lucrurile durabile despre utilizator care merită ținute minte "
                  "pentru discuții viitoare: preferințe, calculatorul și programele lui, proiectele lui, cum vrea să "
                  "primească răspunsurile. Nu include lucruri temporare, întrebări de o singură dată sau date "
                  "sensibile (parole, conturi, sănătate). Maximum 5, câte unul pe rând, fiecare o propoziție scurtă "
                  "la persoana a treia (ex. „Lucrează pe Linux Mint”). Fără numerotare și fără alt text. "
                  "Dacă nu e nimic, scrie doar: NIMIC")


def parse_proposals(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"„”').strip()
        if not line or line.upper().startswith("NIMIC") or len(line) > 200 or line.endswith(":"):
            continue
        out.append(_norm(line))
    return out[:5]


def propose_from(api_hist, complete):
    """Cere modelului propuneri din conversație; le pune în așteptare (se aprobă în Setări)."""
    convo = [m for m in api_hist or [] if isinstance(m.get("content"), str) and m["content"].strip()]
    if not any(m["role"] == "user" for m in convo):
        return []
    added = []
    for p in parse_proposals(complete(convo[-12:] + [{"role": "user", "content": PROPOSE_PROMPT}])):
        if add(p, src="model", pending=True):
            added.append(p)
    return added


# ----------------------------------------------------------------------------- pentru ⚙️ Setări
def table():
    """Rânduri pentru tabelul din Setări: [folosită, ce reține, de unde, când]."""
    return [[bool(i.get("on", True)), i["text"], SOURCES.get(i.get("src"), ""), i.get("added", "")]
            for i in load()["items"]]


def pending_choices():
    return [(i["text"], i["id"]) for i in load()["pending"]]


def save_table(rows):
    """Salvează tabelul editat: bifa „folosită”, textul; rândurile golite se șterg."""
    d = load()
    rows = rows.values.tolist() if hasattr(rows, "values") else list(rows or [])
    old = d["items"]
    new, removed = [], 0
    for idx, row in enumerate(rows):
        on, text = (row + [True, ""])[:2] if isinstance(row, list) else (True, "")
        text = _norm(text)
        base = old[idx] if idx < len(old) else {"id": uuid.uuid4().hex[:10], "src": "manual",
                                                  "added": time.strftime("%Y-%m-%d %H:%M")}
        if not text:
            removed += 1
            continue
        new.append({**base, "text": text, "on": bool(on) and str(on).lower() not in ("false", "0", "")})
    removed += max(0, len(old) - len(rows))
    d["items"] = new
    save(d)
    return len(new), removed


def find(row):
    """Elementul salvat de pe rândul ales în tabel (după text, nu după poziție: tabelul poate fi sortat) sau None."""
    text = _norm(row[1]) if row and len(row) > 1 else ""
    return next((i for i in load()["items"] if text and _norm(i["text"]) == text), None)


def remove(key):
    """Șterge un singur rând. Întoarce textul lui sau "" dacă nu mai există."""
    d = load()
    gone = next((i for i in d["items"] if i["id"] == key), None)
    if not gone:
        return ""
    d["items"].remove(gone)
    save(d)
    return gone["text"]


def without(rows, text):
    """Tabelul din pagină fără rândul șters, cu modificările încă nesalvate ale celorlalte rânduri."""
    rows = rows.values.tolist() if hasattr(rows, "values") else list(rows or [])
    left = [r for r in rows if _norm(r[1]) != _norm(text)]
    return left if len(left) == len(rows) - 1 == len(load()["items"]) else table()


def resolve_pending(ids, keep):
    d = load()
    ids = set(ids or [])
    chosen = [i for i in d["pending"] if i["id"] in ids]
    d["pending"] = [i for i in d["pending"] if i["id"] not in ids]
    if keep:
        d["items"] += [{**i, "on": True} for i in chosen if not any(
            _norm(x["text"]).lower() == _norm(i["text"]).lower() for x in d["items"])]
    save(d)
    return len(chosen)


def clear_all():
    save({"items": [], "pending": []})
