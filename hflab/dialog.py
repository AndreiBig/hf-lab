"""Dialog AI: două modele, fiecare cu un rol, vorbesc între ele; tu poți interveni ca moderator.

Ce se păstrează între discuții:
- caiete pe roluri (caiete_roluri.json): ce a reținut fiecare rol; primite la începutul discuției următoare;
- discuțiile (dialoguri/*.json), cu 👍/👎 pe replici;
- date de antrenare (date_antrenare/*.jsonl): doar replicile cu 👍, în formatul „messages” folosit la antrenare (LoRA).
"""
import json
import re
import threading
import time
import uuid

import gradio as gr

import hf_apps
from hflab.core import BASE, MODELS_DIR, friendly_error
import hflab.compare as _compare
import hflab.engine as _engine
import hflab.websearch as _web

DIALOG_DIR = BASE / "dialoguri"
NOTES_FILE = BASE / "caiete_roluri.json"
DATA_DIR = BASE / "date_antrenare"
PORTS = {"A": 8083, "B": 8084}  # separat de Testare (8080) și Compară (8081/8082)
SIDES = ("A", "B")
LENGTHS = {"scurtă": (240, "în 1–3 propoziții"), "medie": (500, "în cel mult un paragraf"),
           "lungă": (1000, "detaliat, dar fără să te repeți")}
MAX_NOTES = 40
DONE = "[GATA]"
MIN_BEFORE_DONE = 4  # „scop atins” contează abia după câteva replici (modelele mici îl scriu prea devreme)
EMBED = re.compile(r"embed|\bbge|minilm|\be5[-_]|rerank", re.I)

TEMPLATES = {
    "Profesor / Elev": (("Profesor", "Explici răbdător, cu exemple simple, și verifici dacă elevul a înțeles."),
                        ("Elev", "Ești curios, pui întrebări și spui sincer ce nu înțelegi.")),
    "Dezbatere": (("Optimist", "Susții ideea și aduci argumente pentru ea."),
                  ("Sceptic", "Cauți punctele slabe și aduci contraargumente, politicos.")),
    "Interviu": (("Reporter", "Pui întrebări bune, una câte una, și ceri detalii."),
                 ("Expert", "Răspunzi precis, ca un specialist, cu exemple concrete.")),
    "Cod + recenzie": (("Programator", "Scrii cod corect și îl explici pe scurt. Ții cont de observații."),
                       ("Recenzent", "Verifici codul: greșeli, cazuri uitate, securitate. Propui îmbunătățiri concrete.")),
    "Brainstorming": (("Inventator", "Propui idei noi și neobișnuite."),
                      ("Inginer", "Alegi ideile realizabile și spui cum s-ar face.")),
}

# discuția curentă (aplicația are un singur utilizator)
RUN = {"stop": threading.Event(), "running": False, "id": None}
PART = {"A": None, "B": None}  # {"url", "model", "name", "owned"}


# ----------------------------------------------------------------------------- modele
def model_choices():
    out = []
    if _engine.MODEL.get("kind") == "openai" and _engine.MODEL.get("owned"):
        o = _engine.MODEL["obj"]
        out.append((f"Modelul din Testare · {_engine.MODEL['name']}", f"srv::{o['url']}::{o['model']}"))
    out += _compare.cmp_choices()
    # modelele de embedding (bge, nomic-embed, e5…) nu pot conversa
    return [c for c in out if not EMBED.search(c[1].rsplit("::", 1)[-1])]


def default_pair(choices):
    """A și B diferite, de preferat servere pornite (Ollama…); arbitrul = cel mai mare model pornit."""
    vals = [v for _, v in choices]
    srv = [v for v in vals if v.startswith("srv::")]
    order = srv + [v for v in vals if v not in srv]
    a = order[0] if order else None
    b = order[1] if len(order) > 1 else a
    return a, b, (max(srv, key=model_size) if srv else None)


def model_size(value):
    """Mărimea (miliarde de parametri) din nume: „qwen3.5:9b” → 9; necunoscută → 0."""
    name = value.rsplit("::", 1)[-1].lower()
    m = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*b(?![a-z])", name)
    return max((float(x) for x in m), default=0.0)


def _stop_side(side):
    import os
    import signal
    import app_manager
    p = app_manager.SERVERS.pop(f"llama.cpp:{PORTS[side]}", None)
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(10)
        except Exception:
            pass
    PART[side] = None


def check_selection(a, b):
    for side, selection in (("A", a), ("B", b)):
        if not PART.get(side) or not selection or PART[side].get("selection") != selection:
            raise gr.Error("Apasă „Pregătește modelele” pentru selecția curentă.", print_exception=False)


def load_models(a, b, progress=gr.Progress()):
    """Pregătește cele două modele: serverele (Ollama, Testare…) se folosesc direct, GGUF-urile pornesc pe 8083/8084."""
    if RUN["running"]:
        raise gr.Error("Oprește discuția înainte de a schimba modelele.", print_exception=False)
    if not a or not b:
        raise gr.Error("Alege ambele modele.", print_exception=False)
    msgs = []
    for side, val in (("A", a), ("B", b)):
        if PART.get(side) and PART[side].get("selection") == val:
            msgs.append(f"**{side}:** ✅ {PART[side]['name']} (deja pregătit)")
            continue
        _stop_side(side)
        try:
            if val.startswith("srv::"):
                _, url, m = val.split("::", 2)
                PART[side] = {"url": url, "model": m, "name": m.split("/")[-1], "owned": False}
            else:
                progress(0.1 if side == "A" else 0.55, desc=f"Încarc {side}: {_engine.short_name(val)}…")
                url, m, _ = _engine.start_llama_server(MODELS_DIR / val, -1, 8192, 0, False, None, port=PORTS[side])
                PART[side] = {"url": url, "model": m, "name": _engine.short_name(val), "owned": True}
            PART[side]["selection"] = val
            msgs.append(f"**{side}:** ✅ {PART[side]['name']}")
        except Exception as e:
            PART[side] = None
            msgs.append(f"**{side}:** ❌ {friendly_error(e)[:300]}")
    return "  \n".join(msgs)


def unload_models():
    if RUN["running"]:
        raise gr.Error("Oprește întâi discuția.", print_exception=False)
    for side in SIDES:
        _stop_side(side)
    return "Modelele din Dialog AI au fost deconectate."


# ----------------------------------------------------------------------------- caiete pe roluri
def _role_key(name):
    return re.sub(r"\s+", " ", (name or "").strip()).lower()


def notes_load():
    try:
        return json.loads(NOTES_FILE.read_text())
    except (OSError, ValueError):
        return {}


def notes_save(d):
    NOTES_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1))


def notes_for(role):
    return notes_load().get(_role_key(role), {}).get("items", [])


def notes_add(role, items, src="dialog"):
    d = notes_load()
    key = _role_key(role)
    entry = d.setdefault(key, {"name": role.strip(), "items": []})
    known = {re.sub(r"\W+", " ", i["text"].lower()).strip() for i in entry["items"]}
    added = []
    for t in items:
        t = re.sub(r"\s+", " ", t).strip().rstrip(".")
        k = re.sub(r"\W+", " ", t.lower()).strip()
        if len(t) < 4 or k in known:
            continue
        known.add(k)
        entry["items"].append({"text": t, "on": True, "src": src, "added": time.strftime("%Y-%m-%d %H:%M")})
        added.append(t)
    entry["items"] = entry["items"][-MAX_NOTES:]
    notes_save(d)
    return added


def notes_block(role):
    items = [i["text"] for i in notes_for(role) if i.get("on", True)]
    if not items:
        return ""
    return "Caietul tău (ce ai reținut din discuțiile anterioare în acest rol):\n" + "\n".join(f"- {t}" for t in items)


def notes_roles():
    return [(v.get("name") or k, k) for k, v in sorted(notes_load().items())]


def notes_table(key):
    return [[bool(i.get("on", True)), i["text"], i.get("added", "")] for i in notes_load().get(key or "", {}).get("items", [])]


def notes_save_table(key, rows):
    d = notes_load()
    if not key or key not in d:
        raise gr.Error("Alege un caiet.", print_exception=False)
    rows = rows.values.tolist() if hasattr(rows, "values") else list(rows or [])
    old = d[key]["items"]
    new = []
    for idx, row in enumerate(rows):
        on, text = (list(row) + [True, ""])[:2]
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            continue
        base = old[idx] if idx < len(old) else {"src": "manual", "added": time.strftime("%Y-%m-%d %H:%M")}
        new.append({**base, "text": text, "on": bool(on) and str(on).lower() not in ("false", "0", "")})
    d[key]["items"] = new
    notes_save(d)
    return len(new)


LEARN_PROMPT = ("Discuția s-a încheiat. Ce ai învățat din ea, util pentru discuții viitoare în rolul tău "
                "(fapte, decizii, greșeli de evitat, ce a funcționat)? Maximum 5, câte unul pe rând, fiecare o "
                "propoziție scurtă, fără numerotare și fără alt text. Dacă nu e nimic nou, scrie doar: NIMIC")


def parse_lines(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"„”').strip()
        if not line or line.upper().startswith("NIMIC") or len(line) > 220 or line.endswith(":"):
            continue
        out.append(line)
    return out[:5]


# ----------------------------------------------------------------------------- discuția
def speaker(d, t):
    return {"user": "Moderator", "web": "Căutare pe internet", "summary": "Rezumat"}.get(t["who"]) or d[t["who"]]["role"]


def by_name(d, t):
    return "moderator" if t.get("by") == "user" else d[t["by"]]["role"]


def web_on(d):
    return (d or {}).get("web") == "internet"


def new_dialog(cfg):
    return {"id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8], "created": time.strftime("%Y-%m-%d %H:%M"),
            **cfg, "turns": []}


def save_dialog(d):
    DIALOG_DIR.mkdir(exist_ok=True)
    d["saved"] = time.strftime("%Y-%m-%d %H:%M")
    (DIALOG_DIR / f"{d['id']}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))


def load_dialog(did):
    try:
        return json.loads((DIALOG_DIR / f"{did}.json").read_text())
    except (OSError, ValueError, TypeError):
        return None


def dialog_choices():
    if not DIALOG_DIR.exists():
        return []
    out = []
    for f in sorted(DIALOG_DIR.glob("*.json"), reverse=True)[:200]:
        d = load_dialog(f.stem)
        if d:
            title = (d.get("subject") or "Dialog").strip().replace("\n", " ")
            title = title[:50] + ("…" if len(title) > 50 else "")
            out.append((f"{title} · {d['A']['role']} / {d['B']['role']} · {d.get('saved', '')}", f.stem))
    return out


def system_for(d, side, with_notes=True):
    me, other = d[side], d["B" if side == "A" else "A"]
    words = LENGTHS.get(d.get("length"), LENGTHS["medie"])[1]
    parts = [f"Ești {me['role']}. {me.get('persona', '').strip()}".strip(),
             f"Vorbești cu {other['role']}" + (f" ({other['persona'].strip()})" if other.get("persona") else "") + ".",
             f"Subiectul discuției: {d.get('subject', '').strip()}",
             f"Răspunde doar ca {me['role']}, {words}, în limba subiectului. Nu scrie replicile lui {other['role']} "
             "și nu repeta ce s-a spus deja; du discuția mai departe."]
    if d.get("goal"):
        parts.append(f"Scopul comun: {d['goal'].strip()}")
        if d.get("stop_on_goal", True):
            parts.append(f"Abia după ce scopul comun e atins complet și ați căzut de acord amândoi, scrie rezultatul "
                         f"final explicit și încheie replica cu {DONE}. Nu scrie {DONE} la început sau ca să grăbești "
                         "discuția.")
    parts.append(_web.INSTRUCTION if web_on(d) else
                 "Nu ai acces la internet: folosește doar ce știi și ce s-a spus în discuție.")
    notes = notes_block(me["role"]) if with_notes else ""
    return "\n".join(parts) + (f"\n\n{notes}" if notes else "")


def messages_for(d, side, upto=None, with_notes=True):
    """Discuția văzută de `side`: replicile lui = assistant, ale celuilalt și ale moderatorului = user."""
    turns = d["turns"][:upto] if upto is not None else d["turns"]
    msgs = [{"role": "system", "content": system_for(d, side, with_notes)}]
    opener = f"Subiect: {d.get('subject', '').strip()}"
    pending = [opener]
    for t in turns:
        if t["who"] == side:
            if pending:
                msgs.append({"role": "user", "content": "\n\n".join(pending)})
                pending = []
            elif msgs[-1]["role"] == "assistant":
                msgs.append({"role": "user", "content": "(continuă)"})
            msgs.append({"role": "assistant", "content": t["text"]})
        elif t["who"] == "user":
            pending.append(f"[Moderator]: {t['text']}")
        elif t["who"] == "web":
            pending.append(f"[Căutare pe internet cerută de {by_name(d, t)}]\n{t['text']}")
        elif t["who"] == "summary":
            continue
        else:
            pending.append(f"{d[t['who']]['role']}: {t['text']}")
    if pending:
        msgs.append({"role": "user", "content": "\n\n".join(pending)})
    return msgs


def clean_reply(text, d, side):
    """Taie partea în care modelul începe să scrie și replica celuilalt (ex. „Sceptic: …”)."""
    other = d["B" if side == "A" else "A"]["role"]
    me = d[side]["role"]
    text = re.sub(rf"^\s*\**{re.escape(me)}\**\s*:\s*", "", text.strip(), flags=re.I)
    m = re.search(rf"\n\s*\**({re.escape(other)}|\[?moderator\]?)\**\s*:", text, flags=re.I)
    return (text[:m.start()] if m else text).strip()


def next_side(d):
    spoken = [t["who"] for t in d["turns"] if t["who"] in SIDES]
    if not spoken:
        return d.get("first", "A")
    return "B" if spoken[-1] == "A" else "A"


def to_chat(d, live=None):
    """Pentru gr.Chatbot: replicile modelelor în stânga (ca să aibă 👍/👎), moderatorul în dreapta; A 🔵, B 🟣."""
    out = []
    items = list(d["turns"]) + ([live] if live else [])
    for t in items:
        if t["who"] == "user":
            out.append({"role": "user", "content": f"**Tu (moderator):** {t['text']}"})
            continue
        if t["who"] == "summary":
            out.append({"role": "user", "content": f"📝 **Rezumat** ({t.get('model', '')})\n\n{t['text']}"})
            continue
        if t["who"] == "web":
            links = "\n".join(f"- [{x['title']}]({x['url']})" for x in t.get("results", [])[:5]) or t["text"]
            out.append({"role": "user", "content": f"🌐 **Căutare** pentru {by_name(d, t)}: „{t['query']}”\n\n{links}"})
            continue
        p = d[t["who"]]
        head = f"{'🔵' if t['who'] == 'A' else '🟣'} **{p['role']}** · {t.get('model', '')}"
        tail = f"\n\n<sub>{t['tps']} tok/s</sub>" if t.get("tps") else ""
        out.append({"role": "assistant", "content": f"{head}\n\n{t['text']}{tail}"})
    return out


def no_think(url, owned=False):
    """Fără „gândire” ascunsă: altfel modelele cu raționament își consumă replica pe gânduri."""
    if owned or ":8080/" in url or ":808" in url:
        return {"chat_template_kwargs": {"enable_thinking": False}}
    if ":11434" in url or ":8180/" in url:  # Ollama, Strata
        return {"reasoning_effort": "none"}
    return None


def _gen(side, msgs, max_tokens, temperature):
    p = PART[side]
    return hf_apps.stream_chat(p["url"], p["model"], msgs, max_tokens, temperature, 0.95, None,
                               no_think(p["url"], p.get("owned")))


def run(d, turns, max_tokens, temperature):
    """Generator: (chat, stare, d). Vorbesc pe rând, `turns` replici; se oprește la cerere."""
    if RUN["running"]:
        raise gr.Error("O discuție rulează deja. Oprește-o întâi.", print_exception=False)
    for side in SIDES:
        if not PART.get(side):
            raise gr.Error("Pregătește întâi modelele (butonul „Pregătește modelele”).", print_exception=False)
    RUN.update(running=True, id=d["id"])
    RUN["stop"].clear()
    status = ""
    try:
        if web_on(d) and not any(t["who"] == "web" for t in d["turns"]):
            yield from web_turn(d, "user", d.get("subject", "")[:150])
        for i in range(int(turns)):
            if RUN["stop"].is_set():
                status = "⏹ Oprit."
                break
            side = next_side(d)
            label = f"Vorbește {d[side]['role']} ({i + 1} / {int(turns)})…"
            searched = False
            while True:
                msgs = messages_for(d, side)
                live = {"who": side, "text": "", "model": PART[side]["name"]}
                t0, first, n = time.time(), None, 0
                yield to_chat(d, live), label, d
                gen = _gen(side, msgs, max_tokens, temperature)
                query = None
                for delta, usage, _think in gen:
                    if RUN["stop"].is_set():
                        gen.close()
                        break
                    if usage and usage.get("completion_tokens"):
                        n = usage["completion_tokens"]
                    if delta:
                        first = first or time.time()
                        live["text"] += delta
                        n = max(n, len(live["text"]) // 4)
                        # modelul cere o căutare: ne oprim la capătul rândului ca să nu inventeze rezultatele
                        if web_on(d) and not searched:
                            query = _web.asked(live["text"], complete=True)
                            if query:
                                gen.close()
                                break
                        yield to_chat(d, live), label, d
                if web_on(d) and not searched and not RUN["stop"].is_set():
                    query = query or _web.asked(live["text"])
                if query:
                    searched = True
                    yield from web_turn(d, side, query)
                    continue  # același model răspunde acum, cu rezultatele în față
                break
            text = clean_reply(_web.ASK.sub("", live["text"]) if web_on(d) else live["text"], d, side)
            spoken = sum(t["who"] in SIDES for t in d["turns"]) + 1
            goal_done = (bool(d.get("goal")) and d.get("stop_on_goal", True) and DONE in text.upper()
                         and spoken >= MIN_BEFORE_DONE)
            text = re.sub(re.escape(DONE), "", text, flags=re.I).strip()
            if text:
                gen_time = time.time() - (first or t0)
                d["turns"].append({"who": side, "text": text, "model": PART[side]["name"], "rate": 0,
                                   "tps": round(n / gen_time, 1) if n and gen_time > 0 else None,
                                   "time": time.strftime("%H:%M:%S")})
                save_dialog(d)
            yield to_chat(d), status or f"{len([t for t in d['turns'] if t['who'] in SIDES])} replici", d
            if goal_done:
                status = f"🎯 {d[side]['role']} a anunțat că scopul e atins: discuția s-a oprit."
                break
        else:
            status = "✅ Gata. Poți continua cu încă o rundă sau poți actualiza caietele."
    except Exception as e:
        status = f"❌ {friendly_error(e)}"
    finally:
        RUN["running"] = False
        save_dialog(d)
    yield to_chat(d), status, d


def web_turn(d, by, query):
    """Caută pe internet și pune rezultatele în discuție (le văd ambele modele). by = A, B sau user."""
    who = "moderator" if by == "user" else d[by]["role"]
    yield to_chat(d), f"🌐 Caută pe internet pentru {who}: „{query}”…", d
    try:
        found, res = _web.research(query)
    except RuntimeError as e:
        found, res = f"Căutarea „{query}” nu a mers: {e}. Răspunde cu ce știi.", []
    d["turns"].append({"who": "web", "by": by, "query": query, "text": found, "results": res,
                       "time": time.strftime("%H:%M:%S")})
    save_dialog(d)
    yield to_chat(d), f"🌐 {len(res)} rezultate pentru „{query}”", d


SUMMARY_PROMPT = ("Fă un rezumat al discuției de mai jos, în limba ei: ideile principale, ce s-a decis sau la ce "
                  "concluzie s-a ajuns, și ce a rămas nerezolvat. Cel mult 8 puncte scurte.\n\n{text}")


def summarize(d, judge_model=None, progress=gr.Progress()):
    """Rezumatul discuției, făcut de arbitru (dacă e ales) sau de modelul A."""
    if not d or not any(t["who"] in SIDES for t in d["turns"]):
        raise gr.Error("Discuția e goală.", print_exception=False)
    if judge_model and judge_model.startswith("srv::"):
        _, url, m = judge_model.split("::", 2)
        name = m.split("/")[-1]
    elif PART.get("A"):
        url, m, name = PART["A"]["url"], PART["A"]["model"], PART["A"]["name"]
    else:
        raise gr.Error("Pregătește modelele sau alege un arbitru.", print_exception=False)
    text = "\n\n".join(f"{speaker(d, t)}: {t['text'][:1500]}" for t in d["turns"] if t["who"] in SIDES + ("user",))
    progress(0.3, desc="Scriu rezumatul…")
    out = ""
    for delta, _, _ in hf_apps.stream_chat(url, m, [{"role": "user", "content": SUMMARY_PROMPT.format(text=text[-24000:])}],
                                           700, 0.3, 1.0, None, no_think(url)):
        out += delta or ""
    out = out.strip()
    if not out:
        raise gr.Error("Modelul nu a scris rezumatul.", print_exception=False)
    d["turns"] = [t for t in d["turns"] if t["who"] != "summary"] + [
        {"who": "summary", "text": out, "model": name, "time": time.strftime("%H:%M:%S")}]
    save_dialog(d)
    return to_chat(d), "📝 Rezumat gata.", d


def request_stop():
    RUN["stop"].set()
    return "Se oprește după cuvântul curent…"


def moderate(d, text, web=None):
    text = (text or "").strip()
    if not d:
        raise gr.Error("Pornește întâi o discuție.", print_exception=False)
    if web:
        d["web"] = web
    if not text:
        raise gr.Error("Scrie mesajul.", print_exception=False)
    q = _web.asked(text)
    if q:
        if not web_on(d):
            raise gr.Error("Internetul e oprit pentru discuția asta. Alege „🌐 Pot căuta pe internet”.",
                           print_exception=False)
        for chat, _st, d in web_turn(d, "user", q):
            pass
        return chat, "", d
    d["turns"].append({"who": "user", "text": text, "time": time.strftime("%H:%M:%S")})
    save_dialog(d)
    return to_chat(d), "", d


def rate(d, chat_index, liked):
    """👍/👎 din chat → replica corespunzătoare (indexul din chat = indexul replicii)."""
    if not d or chat_index is None or chat_index >= len(d["turns"]):
        return d, ""
    t = d["turns"][chat_index]
    if t["who"] not in SIDES:
        return d, "Se notează doar replicile modelelor."
    t["rate"] = 1 if liked else -1
    save_dialog(d)
    n = dataset_write()
    return d, f"{'👍' if liked else '👎'} notat · {n} exemple bune în datele de antrenare"


# ----------------------------------------------------------------------------- învățare
def learn(d, progress=gr.Progress()):
    """Fiecare model își scrie în caiet ce a reținut din discuție."""
    if not d or not any(t["who"] in SIDES for t in d["turns"]):
        raise gr.Error("Discuția e goală.", print_exception=False)
    out = []
    for side in SIDES:
        if not PART.get(side):
            continue
        progress(0.2 if side == "A" else 0.6, desc=f"{d[side]['role']} își scrie caietul…")
        msgs = messages_for(d, side, with_notes=True) + [{"role": "user", "content": LEARN_PROMPT}]
        if msgs[-2]["role"] == "user":  # două mesaje user la rând: le unim
            msgs[-2:] = [{"role": "user", "content": msgs[-2]["content"] + "\n\n" + LEARN_PROMPT}]
        text = ""
        try:
            for delta, _, _ in _gen(side, msgs, 300 + 1200, 0.3):
                text += delta or ""
        except Exception as e:
            out.append(f"**{d[side]['role']}:** ❌ {friendly_error(e)[:200]}")
            continue
        added = notes_add(d[side]["role"], parse_lines(text))
        out.append(f"**{d[side]['role']}:** " + ("; ".join(f"„{a}”" for a in added) if added else "nimic nou"))
    return "📓 Caiete actualizate  \n" + "  \n".join(out)


JUDGE_PROMPT = ("Notează replica de mai jos de la 1 la 10 după: corectitudine, utilitate, cât de bine răspunde "
                "discuției și dacă rămâne în rol. Răspunde doar cu numărul.\n\nContextul (ultimele replici):\n{ctx}\n\n"
                "Replica lui {role}:\n{text}")


def judge(d, judge_model, progress=gr.Progress()):
    """Un al treilea model notează replicile nenotate: ≥7 → 👍, ≤4 → 👎."""
    if not d:
        raise gr.Error("Nu e nicio discuție.", print_exception=False)
    if not judge_model or not judge_model.startswith("srv::"):
        raise gr.Error("Alege un model-arbitru pornit (Ollama sau modelul din Testare).", print_exception=False)
    _, url, m = judge_model.split("::", 2)
    todo = [i for i, t in enumerate(d["turns"]) if t["who"] in SIDES and not t.get("rate")]
    if not todo:
        return d, "Toate replicile sunt deja notate."
    good = bad = 0
    for k, i in enumerate(todo):
        progress(k / len(todo), desc=f"Arbitrul notează replica {k + 1} / {len(todo)}…")
        t = d["turns"][i]
        ctx = "\n".join(f"{speaker(d, x)}: {x['text'][:600]}"
                        for x in d["turns"][max(0, i - 4):i]) or "(începutul discuției)"
        prompt = JUDGE_PROMPT.format(ctx=ctx, role=d[t["who"]]["role"], text=t["text"][:2000])
        text = ""
        try:
            for delta, _, _ in hf_apps.stream_chat(url, m, [{"role": "user", "content": prompt}], 1200, 0.0, 1.0,
                                                    None, no_think(url)):
                text += delta or ""
        except Exception as e:
            return d, f"❌ Arbitrul nu răspunde: {friendly_error(e)[:200]}"
        nums = re.findall(r"\b(10|[1-9])\b", text)
        if not nums:
            continue
        score = int(nums[-1])
        t["judge"] = score
        if score >= 7:
            t["rate"], good = 1, good + 1
        elif score <= 4:
            t["rate"], bad = -1, bad + 1
    save_dialog(d)
    n = dataset_write()
    return d, f"⚖️ Arbitrul a notat {len(todo)} replici: {good} 👍, {bad} 👎 · {n} exemple bune în datele de antrenare"


def dataset_write():
    """Rescrie date_antrenare/ din toate discuțiile: doar replicile cu 👍, fără caiete în instrucțiuni.

    Un fișier pe rol (rol_<nume>.jsonl) + toate.jsonl. Întoarce numărul de exemple."""
    DATA_DIR.mkdir(exist_ok=True)
    per_role, total = {}, []
    for f in sorted(DIALOG_DIR.glob("*.json")) if DIALOG_DIR.exists() else []:
        d = load_dialog(f.stem)
        if not d:
            continue
        for i, t in enumerate(d["turns"]):
            if t["who"] not in SIDES or t.get("rate") != 1:
                continue
            ex = {"messages": messages_for(d, t["who"], upto=i, with_notes=False)
                  + [{"role": "assistant", "content": t["text"]}],
                  "meta": {"dialog": d["id"], "role": d[t["who"]]["role"], "model": t.get("model")}}
            per_role.setdefault(d[t["who"]]["role"], []).append(ex)
            total.append(ex)
    for old in DATA_DIR.glob("rol_*.jsonl"):
        old.unlink()
    for role, exs in per_role.items():
        slug = re.sub(r"[^\w-]+", "_", role.lower()).strip("_") or "rol"
        (DATA_DIR / f"rol_{slug}.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in exs))
    (DATA_DIR / "toate.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in total))
    return len(total)


def dataset_info():
    if not (DATA_DIR / "toate.jsonl").exists():
        dataset_write()
    lines = [f"**{len((DATA_DIR / 'toate.jsonl').read_text().splitlines())} exemple** în `date_antrenare/toate.jsonl`"]
    for f in sorted(DATA_DIR.glob("rol_*.jsonl")):
        lines.append(f"- `{f.name}`: {len(f.read_text().splitlines())}")
    return "  \n".join(lines) + "\n\nDoar replicile cu 👍 ajung aici. Le vom folosi în tabul de antrenare (LoRA)."


def export_md(d):
    if not d or not d["turns"]:
        raise gr.Error("Discuția e goală.", print_exception=False)
    lines = [f"# Dialog AI — {d['A']['role']} și {d['B']['role']}", "", f"**Subiect:** {d.get('subject', '')}", ""]
    for t in d["turns"]:
        if t["who"] == "user":
            lines.append(f"> **Moderator:** {t['text']}\n")
        elif t["who"] == "summary":
            lines.append(f"## Rezumat\n\n{t['text']}\n")
        elif t["who"] == "web":
            lines.append(f"> 🌐 **Căutare** ({by_name(d, t)}): „{t['query']}”\n"
                         + "".join(f">\n> - [{x['title']}]({x['url']})" for x in t.get("results", [])) + "\n")
        else:
            mark = {1: " 👍", -1: " 👎"}.get(t.get("rate"), "")
            lines.append(f"**{d[t['who']]['role']}** ({t.get('model', '')}){mark}:\n\n{t['text']}\n")
    DIALOG_DIR.mkdir(exist_ok=True)
    out = DIALOG_DIR / f"{d['id']}.md"
    out.write_text("\n".join(lines))
    return str(out)
