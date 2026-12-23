"""Exemple de antrenare din documente: modelul încărcat scrie întrebări și răspunsuri din fragmentele bazei, aplicația
verifică dacă răspunsul se sprijină pe text, iar utilizatorul aprobă. Doar cele aprobate ajung în Antrenare."""
import json
import re
import threading
import unicodedata

import gradio as gr

from . import engine as _engine, lora, rag
from .confirmation import confirmed
from .core import CHAT_TASKS, MODEL

STORE = lora.DATA_DIR / "propuneri_documente.json"
OUTPUT = lora.DATA_DIR / "din_documente.jsonl"
HEADERS = ["bun", "nr", "întrebare", "răspuns", "sprijin", "document"]
RUN = {"running": False, "stop": False, "done": 0, "total": 0, "doc": ""}
LOCK = threading.RLock()
SHOWN = 200
VIEWS = [("De verificat", "pending"), ("Aprobate", "approved")]

PROMPT = """Text din „{doc}”:
\"\"\"
{text}
\"\"\"

Scrie {count} întrebări pe care le-ar pune cineva care nu a văzut textul, fiecare cu răspunsul ei complet.
Folosește doar informații din text. Întrebarea trebuie să se înțeleagă singură: numește lucrul despre care e vorba și nu pomeni „textul” sau „documentul”.
Scrie în limba textului, exact așa:
Întrebare: …
Răspuns: …"""
_MARK = re.compile(r"^[\s>#*_\-\d.)]*(întrebarea?|intrebarea?|question|răspuns(?:ul)?|raspuns(?:ul)?|answer)\b[\s*_\d]*[:.)][\s*_]*", re.I | re.M)
_VAGUE = re.compile(r"\b(text(ul|ului)?|document(ul|ului)?|fragment(ul|ului)?|pasaj(ul|ului)?)\b[^?]{0,20}\b(de mai sus|dat|menționat|acesta)\b"
                    r"|\b(în|din|conform|potrivit) (acest )?(text|document|fragment|pasaj)(ul|ului)?\b", re.I)


# ----------------------------------------------------------------------------- propuneri
def load():
    try:
        items = json.loads(STORE.read_text())
        return [i for i in items if isinstance(i, dict) and {"nr", "q", "a", "state"} <= set(i)]
    except (OSError, ValueError, TypeError):
        return []


def _save(items):
    """Scrie propunerile și refă fișierul de antrenare doar din cele aprobate."""
    STORE.parent.mkdir(parents=True, exist_ok=True)
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(items, ensure_ascii=False, indent=1))
    temp.replace(STORE)
    good = [i for i in items if i["state"] == "approved"]
    if good:
        OUTPUT.write_text("".join(json.dumps({"messages": [{"role": "user", "content": i["q"]},
                                                           {"role": "assistant", "content": i["a"]}],
                                              "sursa": i.get("doc", "")}, ensure_ascii=False) + "\n" for i in good))
    else:
        OUTPUT.unlink(missing_ok=True)


def _key(text):
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


def parse(text):
    """Perechile (întrebare, răspuns) din textul modelului; ce e incomplet sau neclar se ignoră."""
    text = re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S)
    marks = list(_MARK.finditer(text))
    out, question = [], None
    for i, mark in enumerate(marks):
        body = text[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        body = re.sub(r"\n\s*(?:[-*_]{3,}|\d+[.)])\s*$", "", body.strip()).strip().strip("*").strip()
        if mark[1].lower()[0] in "îiq":
            question = body
        elif question:
            if len(question) >= 8 and "…" not in (question, body) and len(body) >= 2 and not _VAGUE.search(question):
                out.append((question, body))
            question = None
    return out


def _stems(text):
    plain = "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if not unicodedata.combining(c))
    return {w if w.isdigit() else w[:5] for w in re.findall(r"\d+|[^\W\d_]{4,}", plain)}


def support(answer, source):
    """Cât din răspuns se regăsește în fragment: „bun”, „parțial” sau „slab”. Un număr inventat înseamnă „slab”."""
    words, known = _stems(answer), _stems(source)
    if not words or any(w.isdigit() and w not in known for w in words):
        return "slab" if words else "parțial"
    share = len(words & known) / len(words)
    return "bun" if share >= .7 else "parțial" if share >= .4 else "slab"


def pick(chunks, count):
    """Fragmente cu destul text, luate uniform din tot documentul."""
    chunks = [c for c in chunks if len(c.get("text", "")) >= 200] or [c for c in chunks if len(c.get("text", "")) >= 60]
    if len(chunks) <= count:
        return chunks
    return [chunks[int(i * len(chunks) / count)] for i in range(count)]


def add(pairs, chunk):
    with LOCK:
        items = load()
        seen = {_key(i["q"]) for i in items}
        told = [_stems(i["a"]) for i in items]
        nr = max((i["nr"] for i in items), default=0)
        fresh = 0
        for question, answer in pairs:
            words = _stems(answer)  # aceeași informație, întrebată cu alte cuvinte, nu ajută antrenarea
            if _key(question) in seen or (len(words) >= 3 and words in told):
                continue
            told.append(words)
            seen.add(_key(question))
            nr, fresh = nr + 1, fresh + 1
            items.append({"nr": nr, "q": question, "a": answer, "doc": chunk["doc"], "page": chunk.get("page"),
                          "support": support(answer, chunk["text"]), "state": "pending"})
        if fresh:
            _save(items)
        return fresh


def busy():
    from . import face_run
    return "se scriu deja exemple din documente" if RUN["running"] else face_run._busy()


def generate(kb_name, document, passages, per_passage):
    """Generator de mesaje; propunerile se salvează după fiecare fragment, deci oprirea nu pierde nimic."""
    if not kb_name or kb_name not in rag.kb_list():
        yield "⚠️ Alege întâi o bază de documente."
        return
    if MODEL.get("task") not in CHAT_TASKS:
        yield "⚠️ Încarcă întâi un model de chat (sus, la „Surse locale”)."
        return
    why = busy()
    if why:
        yield f"⚠️ Așteaptă puțin: {why}."
        return
    chunks = [c for c in rag.KB(kb_name).load()[0] if not document or c["doc"] == document]
    chosen = pick(chunks, int(passages))
    if not chosen:
        yield "⚠️ Nu am găsit destul text în documentele alese."
        return
    RUN.update(running=True, stop=False, done=0, total=len(chosen), doc=document or kb_name)
    total = failed = 0
    try:
        for index, chunk in enumerate(chosen):
            if RUN["stop"]:
                break
            RUN["done"] = index
            yield f"⏳ Fragmentul {index + 1} din {len(chosen)} · `{chunk['doc']}` · {total} exemple noi"
            info = {}
            if MODEL.get("owned") == "llama.cpp":
                info["body"] = {"chat_template_kwargs": {"enable_thinking": False}}
            text = ""
            try:
                prompt = PROMPT.format(doc=chunk["doc"], text=chunk["text"][:4000], count=int(per_passage))
                for text, _, _ in _engine.stream_generate([{"role": "user", "content": prompt}],
                                                          300 * int(per_passage) + 200, .3, .9, info):
                    if RUN["stop"] and MODEL.get("kind") == "openai":
                        break
                total += add(parse(text)[:int(per_passage)], chunk)
            except Exception as error:  # noqa: BLE001 — modelul poate fi scos din memorie între timp
                failed += 1
                if failed >= 2:
                    yield f"❌ M-am oprit: {str(error)[:200]} · {total} exemple noi salvate"
                    return
        stopped = " (oprit)" if RUN["stop"] else ""
        yield (f"✅ {total} exemple noi{stopped}. Citește-le și bifează-le pe cele bune." if total else
               f"⚠️ Niciun exemplu nou{stopped}: modelul nu a scris întrebări clare sau existau deja. Încearcă un model mai mare.")
    finally:
        RUN["running"] = False


def stop():
    if not RUN["running"]:
        return "Nu rulează nimic."
    RUN["stop"] = True
    return "⏹ Se oprește după fragmentul curent…"


# ----------------------------------------------------------------------------- tabel
def rows(view="pending"):
    order = {"bun": 0, "parțial": 1, "slab": 2}
    items = sorted((i for i in load() if i["state"] == view), key=lambda i: (order.get(i.get("support"), 1), i["nr"]))
    return [[view == "approved", i["nr"], i["q"], i["a"], i.get("support", ""),
             i.get("doc", "") + (f" · pag. {i['page']}" if i.get("page") else "")] for i in items[:SHOWN]]


def summary():
    items = load()
    good = sum(i["state"] == "approved" for i in items)
    left = len(items) - good
    more = f" · se văd primele {SHOWN}" if left > SHOWN else ""
    return f"**{good} aprobate** · {left} de verificat{more}"


def _table(value):
    value = value.values.tolist() if hasattr(value, "values") else list(value or [])
    out = {}
    for row in value:
        try:
            out[int(row[1])] = (str(row[0]).lower() == "true", str(row[2] or "").strip(), str(row[3] or "").strip())
        except (ValueError, TypeError, IndexError):
            continue
    return out


def keep(value):
    """Bifate = aprobate, nebifate = de verificat; textele corectate se păstrează. Se potrivesc după „nr”, nu după poziție."""
    changes = _table(value)
    with LOCK:
        items = load()
        for item in items:
            if item["nr"] in changes:
                ticked, question, answer = changes[item["nr"]]
                item["q"], item["a"] = question or item["q"], answer or item["a"]
                item["state"] = "approved" if ticked else "pending"
        _save(items)
    return summary()


def drop(value):
    """Șterge rândurile nebifate din tabelul afișat."""
    gone = {nr for nr, (ticked, *_) in _table(value).items() if not ticked}
    with LOCK:
        items = load()
        _save([i for i in items if i["nr"] not in gone])
    return len(gone)


def tick_good(value):
    value = value.values.tolist() if hasattr(value, "values") else list(value or [])
    return [[row[4] == "bun" or str(row[0]).lower() == "true", *row[1:]] for row in value]


# ----------------------------------------------------------------------------- interfața (tabul Documente)
def build(kb_pick, doc_scope, tabs, training_selection):
    with gr.Column(elem_classes=["opsPanel", "opsArea", "benchPanel"], elem_id="docTrain"):
        gr.HTML("<h3>Exemple de antrenare din documente</h3>"
                "<p>Modelul încărcat scrie întrebări și răspunsuri din baza aleasă. Doar cele aprobate de tine ajung în Antrenare. "
                "Un model de 7–9B scrie exemple mult mai bune decât unul mic.</p>")
        with gr.Row():
            passages = gr.Slider(2, 60, value=10, step=1, label="Fragmente folosite")
            each = gr.Slider(1, 4, value=2, step=1, label="Întrebări pe fragment")
        with gr.Row():
            go = gr.Button("Scrie exemple", variant="primary", min_width=150)
            halt = gr.Button("Oprește", min_width=110)
        message = gr.Markdown()
        with gr.Row():
            view = gr.Radio(VIEWS, value="pending", show_label=False, container=False, scale=3)
            info = gr.Markdown(summary())
        table = gr.Dataframe(rows(), headers=HEADERS, datatype=["bool", "number", "str", "str", "str", "str"],
                             column_count=(6, "fixed"), static_columns=[1, 4, 5], interactive=True, wrap=True, max_height=460,
                             column_widths=["70px", "60px", "max(210px, 24%)", "max(290px, 36%)", "90px", "150px"],
                             show_label=False)
        with gr.Row():
            tick = gr.Button("Bifează sprijinul bun", min_width=170)
            save = gr.Button("Salvează alegerea", variant="primary", min_width=160)
            remove = gr.Button("Șterge nebifatele", min_width=150)
            train = gr.Button("Antrenează cu cele aprobate", min_width=200)
        with gr.Accordion("Ce înseamnă „sprijin în text” și cât ajută", open=False):
            gr.Markdown("„Bun” = cuvintele și numerele din răspuns se regăsesc în fragment; „slab” = probabil inventat. "
                        "Este o verificare automată simplă, deci citește tot înainte să aprobi.\n\n"
                        "Antrenarea fixează mai ales stilul și temele. Pentru date exacte (prețuri, termene, articole), "
                        "conversația cu surse de mai sus rămâne mai sigură. Țintește cel puțin 50–100 de exemple bune.")
    asked = gr.State({})
    shown = [table, info]

    def show(which):
        return rows(which), summary()
    view.change(show, view, shown, show_progress="hidden")
    go.click(generate, [kb_pick, doc_scope, passages, each], message, concurrency_id="doc_train", concurrency_limit=1).then(
        lambda: (gr.update(value="pending"), *show("pending")), None, [view, *shown], show_progress="hidden")
    halt.click(stop, None, message, show_progress="hidden")
    tick.click(tick_good, table, table, show_progress="hidden")

    def do_save(value, which):
        keep(value)
        return *show(which), "✅ Salvat."
    save.click(do_save, [table, view], [*shown, message], show_progress="hidden")

    def do_drop(value, which, session):
        count = sum(not ticked for ticked, *_ in _table(value).values())
        if not count:
            return *[gr.skip()] * 2, "Toate rândurile sunt bifate; nu am ce șterge.", session
        if not confirmed(session, (which, count)):
            return *[gr.skip()] * 2, f"⚠️ Apasă din nou ca să ștergi definitiv {count} exemple nebifate.", session
        return *_drop_and_keep(value, which), f"🗑️ Am șters {count} exemple.", session

    def _drop_and_keep(value, which):
        ticked = {nr for nr, (on, *_) in _table(value).items() if on}
        drop(value)
        return [[r[1] in ticked or r[0], *r[1:]] for r in rows(which)], summary()
    remove.click(do_drop, [table, view, asked], [*shown, message, asked], show_progress="hidden")

    def do_train(value):
        keep(value)
        if not lora.count(OUTPUT):
            raise gr.Error("Nu ai încă exemple aprobate: bifează-le pe cele bune.", print_exception=False)
        return str(OUTPUT), summary(), gr.Tabs(selected="antrenare")
    train.click(do_train, table, [training_selection, info, tabs], show_progress="hidden")
    return lambda which: show(which), view, shown
