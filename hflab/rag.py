"""📚 Documente: un model care răspunde doar din documentele tale (RAG local, nimic nu pleacă din calculator).

Cum funcționează:
1. Documentele (PDF, Word, text, Markdown, HTML, CSV) se împart în fragmente de ~600 de caractere.
2. Fiecare fragment primește un „embedding” (vector de sens), calculat local: Ollama `bge-m3` dacă există,
   altfel `intfloat/multilingual-e5-small` prin transformers (descărcat o singură dată, ~470 MB).
3. La o întrebare se caută fragmentele potrivite (după sens + după cuvinte exacte, BM25) și doar ele sunt date
   modelului, cu instrucțiunea să nu folosească nimic altceva și să citeze sursele [1], [2]…
4. Dacă nu se găsește nimic relevant, răspunsul e „Nu găsesc…”, fără să mai întrebăm modelul (nu inventează).
"""
import csv
import html as _html
import io
import json
import math
import re
import shutil
import time
import unicodedata
from collections import Counter
from pathlib import Path

import httpx
import numpy as np

from hflab.core import *  # noqa: F401,F403
import hflab.engine as _engine

KB_DIR = BASE / "documente"
EXTS = {".pdf", ".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".csv", ".json", ".py", ".rst", ".log"}
CHUNK, OVERLAP = 600, 100
NOT_FOUND = "Nu găsesc această informație în documente."

SYSTEM = (
    "Ești un asistent care răspunde EXCLUSIV pe baza fragmentelor din documentele utilizatorului, date mai jos.\n"
    "Reguli:\n"
    "1. Folosește doar informațiile din fragmente. Nu adăuga cunoștințe proprii, presupuneri sau exemple inventate.\n"
    f"2. Dacă fragmentele nu conțin răspunsul, răspunde exact: „{NOT_FOUND}”\n"
    "3. După fiecare afirmație pune numărul fragmentului sursă în paranteze drepte, de exemplu [2].\n"
    "4. Răspunde în limba întrebării, clar și la obiect."
)


# ----------------------------------------------------------------------------- citire documente
def _clean(t):
    t = t.replace("\x00", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def read_document(path):
    """[(pagină sau None, text)] din fișier."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        r = PdfReader(str(p))
        return [(i + 1, _clean(pg.extract_text() or "")) for i, pg in enumerate(r.pages)]
    if ext == ".docx":
        import docx
        d = docx.Document(str(p))
        parts = [para.text for para in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return [(None, _clean("\n".join(parts)))]
    raw = p.read_bytes()
    for enc in ("utf-8", "cp1250", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if ext in (".html", ".htm"):
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>|</tr>", "\n", text)
        text = _html.unescape(re.sub(r"<[^>]+>", " ", text))
    elif ext == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        head = rows[0] if rows else []
        text = "\n".join("; ".join(f"{h}: {v}" for h, v in zip(head, r)) if head else "; ".join(r) for r in rows[1:])
    return [(None, _clean(text))]


def split_text(text, size=CHUNK, overlap=OVERLAP):
    """Fragmente de ~size caractere, tăiate la paragrafe/propoziții, cu suprapunere."""
    paras = [x.strip() for x in re.split(r"\n\s*\n", text) if x.strip()]
    pieces = []
    for para in paras:  # paragrafele prea lungi se taie la propoziții
        if len(para) <= size:
            pieces.append(para)
            continue
        sent = re.split(r"(?<=[.!?;])\s+", para)
        cur = ""
        for s_ in sent:
            while len(s_) > size:  # propoziție uriașă (tabele, liste fără punct)
                pieces.append((cur + " " + s_[:size]).strip())
                s_, cur = s_[size:], ""
            if len(cur) + len(s_) + 1 > size:
                pieces.append(cur.strip())
                cur = ""
            cur += " " + s_
        if cur.strip():
            pieces.append(cur.strip())
    chunks, cur = [], ""
    for pc in pieces:
        if cur and len(cur) + len(pc) + 2 > size:
            chunks.append(cur)
            tail = cur[-overlap:]
            cur = tail[tail.find(" ") + 1:] if " " in tail else ""
        cur = (cur + "\n\n" + pc).strip()
    if cur:
        chunks.append(cur)
    return chunks


# ----------------------------------------------------------------------------- embeddings
class Embedder:
    """Vectori de sens, calculați local. `name` se salvează în bază: întrebările folosesc același model."""

    def __init__(self, name):
        self.name = name
        self._tok = self._model = None

    @staticmethod
    def best():
        """Ollama bge-m3 (multilingv, foarte bun) dacă e instalat, altfel multilingual-e5-small prin transformers."""
        try:
            import hflab.ollama as _oll
            r = httpx.get(_oll.api_url() + "/api/tags", timeout=2).json()
            names = [m["name"] for m in r.get("models", [])]
            for want in ("bge-m3", "nomic-embed-text", "mxbai-embed-large", "snowflake-arctic-embed"):
                hit = next((n for n in names if n.split(":")[0].endswith(want)), None)
                if hit:
                    return Embedder("ollama:" + hit)
        except Exception:
            pass
        return Embedder("hf:intfloat/multilingual-e5-small")

    def _hf(self):
        if self._model is None:
            from transformers import AutoModel, AutoTokenizer
            repo = self.name.split(":", 1)[1]
            self._tok = AutoTokenizer.from_pretrained(repo)
            self._model = AutoModel.from_pretrained(repo)
            if cuda_ok():
                self._model = self._model.to("cuda")
            self._model.eval()
        return self._tok, self._model

    def embed(self, texts, kind="passage", progress=None):
        texts = list(texts)
        out = []
        bs = 32
        for i in range(0, len(texts), bs):
            batch = texts[i:i + bs]
            if progress:
                progress(i / max(1, len(texts)), desc=f"Calculez sensul fragmentelor {i}/{len(texts)}…")
            if self.name.startswith("ollama:"):
                import hflab.ollama as _oll
                r = httpx.post(_oll.api_url() + "/api/embed", json={"model": self.name[7:], "input": batch,
                                                                     "keep_alive": "2m"}, timeout=300)
                r.raise_for_status()
                vecs = np.array(r.json()["embeddings"], dtype=np.float32)
            else:
                torch = torch_mod()
                tok, model = self._hf()
                pref = "query: " if kind == "query" else "passage: "
                enc = tok([pref + t for t in batch], padding=True, truncation=True, max_length=512,
                          return_tensors="pt").to(model.device)
                with torch.no_grad():
                    h = model(**enc).last_hidden_state
                m = enc["attention_mask"].unsqueeze(-1).float()
                vecs = ((h * m).sum(1) / m.sum(1)).float().cpu().numpy()
            vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12
            out.append(vecs)
        return np.vstack(out) if out else np.zeros((0, 1), dtype=np.float32)

    def threshold(self):
        """Similaritatea minimă (cosinus) sub care fragmentul nu e considerat relevant."""
        if "e5" in self.name:
            return 0.80
        return 0.36


# ----------------------------------------------------------------------------- căutare după cuvinte (BM25)
def _norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


STOP = set(_norm("""și sau dar că ce care cum cine unde când de la în din pe cu pentru prin spre fără este sunt
 era a al ai ale o un unei unui lui le li ne se nu mai foarte doar acest această aceste acel acea
 the and or of to in on for is are was be with that this what which who how""").split())


def tokens(t):
    return [w for w in re.findall(r"[a-z0-9]+", _norm(t)) if len(w) > 1 and w not in STOP]


def bm25(query, docs_tokens, k1=1.4, b=0.75):
    q = tokens(query)
    n = len(docs_tokens)
    if not q or not n:
        return np.zeros(n)
    avg = sum(len(d) for d in docs_tokens) / n
    df = Counter(w for d in docs_tokens for w in set(d))
    scores = np.zeros(n)
    for i, d in enumerate(docs_tokens):
        tf = Counter(d)
        for w in q:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                scores[i] += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(d) / avg))
    return scores


# ----------------------------------------------------------------------------- baze de cunoștințe
def safe_name(name):
    n = re.sub(r"[^\w .-]+", "", (name or "").strip(), flags=re.U)
    n = re.sub(r"\s+", " ", re.sub(r"\.{2,}", "", n)).strip(" .")
    return n[:60]


def kb_list():
    KB_DIR.mkdir(exist_ok=True)
    return sorted(d.name for d in KB_DIR.iterdir() if (d / "meta.json").exists())


class KB:
    _cache = {}

    def __init__(self, name):
        self.name = safe_name(name)
        if not self.name:
            raise ValueError("Numele bazei e gol.")
        self.dir = KB_DIR / self.name

    # --- stocare
    @property
    def meta(self):
        try:
            return json.loads((self.dir / "meta.json").read_text())
        except Exception:
            return {}

    def save_meta(self, m):
        (self.dir / "meta.json").write_text(json.dumps(m, indent=2, ensure_ascii=False))

    def create(self):
        (self.dir / "docs").mkdir(parents=True, exist_ok=True)
        if not (self.dir / "meta.json").exists():
            self.save_meta({"created": time.strftime("%Y-%m-%d %H:%M"), "embedder": Embedder.best().name, "docs": {}})
        return self

    def load(self):
        """(fragmente, vectori, tokeni) cu memorie cache până la următoarea modificare."""
        f, e = self.dir / "chunks.jsonl", self.dir / "emb.npy"
        if not f.exists():
            return [], np.zeros((0, 1), dtype=np.float32), []
        key = (self.name, f.stat().st_mtime, e.stat().st_mtime if e.exists() else 0)
        if KB._cache.get(self.name, (None,))[0] != key:
            chunks = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            emb = np.load(e) if e.exists() else np.zeros((0, 1), dtype=np.float32)
            KB._cache[self.name] = (key, chunks, emb, [tokens(c["text"]) for c in chunks])
        _, chunks, emb, toks = KB._cache[self.name]
        return chunks, emb, toks

    def _write(self, chunks, emb):
        with open(self.dir / "chunks.jsonl", "w") as f:
            for c in chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        np.save(self.dir / "emb.npy", emb.astype(np.float32))

    # --- adăugare / ștergere
    def add_files(self, paths, progress=None):
        self.create()
        meta = self.meta
        emb_model = Embedder(meta["embedder"])
        chunks, emb, _ = self.load()
        new_chunks, report = [], []
        for path in paths:
            p = Path(path)
            if p.suffix.lower() not in EXTS:
                report.append(f"⏭️ `{p.name}`: tip nesuportat")
                continue
            dest = self.dir / "docs" / p.name
            if p.resolve() != dest.resolve():
                shutil.copy2(p, dest)
            if p.name in meta["docs"]:  # înlocuiește versiunea veche
                keep = [i for i, c in enumerate(chunks) if c["doc"] != p.name]
                chunks = [chunks[i] for i in keep]
                emb = emb[keep] if len(emb) else emb
            try:
                pages = read_document(dest)
            except Exception as ex:
                report.append(f"❌ `{p.name}`: nu pot citi fișierul ({ex})")
                continue
            n0 = len(new_chunks)
            for page, text in pages:
                for t in split_text(text):
                    new_chunks.append({"doc": p.name, "page": page, "text": t})
            n = len(new_chunks) - n0
            if n == 0:
                report.append(f"⚠️ `{p.name}`: niciun text (PDF scanat? are nevoie de OCR)")
                continue
            meta["docs"][p.name] = {"added": time.strftime("%Y-%m-%d %H:%M"), "chunks": n,
                                    "pages": max((pg or 0) for pg, _ in pages) or None,
                                    "size": dest.stat().st_size}
            report.append(f"✅ `{p.name}`: {n} fragmente")
        if new_chunks:
            vecs = emb_model.embed([c["text"] for c in new_chunks], "passage", progress)
            emb = vecs if not len(emb) else np.vstack([emb, vecs])
            chunks = chunks + new_chunks
            self._write(chunks, emb)
        self.save_meta(meta)
        return report

    def remove_doc(self, doc):
        meta = self.meta
        chunks, emb, _ = self.load()
        keep = [i for i, c in enumerate(chunks) if c["doc"] != doc]
        self._write([chunks[i] for i in keep], emb[keep] if len(emb) else emb)
        meta["docs"].pop(doc, None)
        self.save_meta(meta)
        f = self.dir / "docs" / doc
        if f.exists() and f.parent == self.dir / "docs":
            f.unlink()

    def delete(self):
        if self.dir.parent == KB_DIR and self.dir.exists():
            shutil.rmtree(self.dir)
        KB._cache.pop(self.name, None)

    # --- căutare
    def search(self, query, k=6, document=None):
        """[(scor_sens, fragment)] cele mai potrivite fragmente: sens + cuvinte exacte (fuziune RRF)."""
        chunks, emb, toks = self.load()
        if document:
            indices = [i for i, chunk in enumerate(chunks) if chunk["doc"] == document]
            chunks = [chunks[i] for i in indices]
            emb = emb[indices]
            toks = [toks[i] for i in indices]
        if not chunks:
            return []
        emb_model = Embedder(self.meta["embedder"])
        q = emb_model.embed([query], "query")[0]
        dense = emb @ q
        lex = bm25(query, toks)
        rank_d = {i: r for r, i in enumerate(np.argsort(-dense)[:50])}
        rank_l = {i: r for r, i in enumerate(np.argsort(-lex)[:50]) if lex[i] > 0}
        fused = {i: 1 / (60 + rank_d.get(i, 1000)) + 1 / (60 + rank_l.get(i, 1000)) for i in set(rank_d) | set(rank_l)}
        best = sorted(fused, key=fused.get, reverse=True)[:k]
        thr = emb_model.threshold()
        lex_max = lex.max() if len(lex) else 0
        out = []
        for i in best:
            relevant = dense[i] >= thr or (lex_max > 0 and lex[i] >= 0.6 * lex_max and lex[i] > 1.5)
            out.append((float(dense[i]), bool(relevant), chunks[i]))
        return out


# ----------------------------------------------------------------------------- răspuns
def build_messages(question, hits, history=None):
    ctx = []
    for n, (_, _, c) in enumerate(hits, 1):
        where = c["doc"] + (f", pag. {c['page']}" if c.get("page") else "")
        ctx.append(f"[{n}] ({where})\n{c['text']}")
    msgs = [{"role": "system", "content": SYSTEM}]
    hist = [(q, a) for q, a in (history or []) if NOT_FOUND[:20] not in a]  # refuzurile nu ajută
    for q, a in hist[-3:]:  # puțin context pentru întrebări de continuare
        msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    msgs.append({"role": "user", "content": "Fragmente din documente:\n\n" + "\n\n".join(ctx) +
                 f"\n\nÎntrebare: {question}\n\nRăspunde doar din fragmentele de mai sus și citează-le [n]."})
    return msgs


def sources_md(hits):
    lines = []
    for n, (score, rel, c) in enumerate(hits, 1):
        where = c["doc"] + (f" · pag. {c['page']}" if c.get("page") else "")
        snippet = re.sub(r"\s+", " ", c["text"])[:220]
        lines.append(f"**[{n}]** {where} · potrivire {score:.2f}{'' if rel else ' (slabă)'}\n> {snippet}…")
    return "\n\n".join(lines)


def answer(question, kb_name, history, k=6, strict=True, max_new=1024, document=None):
    """Generator: (text_răspuns, surse_markdown). `history` = [(întrebare, răspuns)]."""
    kb = KB(kb_name)
    # întrebările scurte de continuare („și prețul?”) se caută împreună cu întrebarea anterioară
    query = question if len(question.split()) > 4 or not history else history[-1][0] + " " + question
    hits = kb.search(query, k, document)
    if not hits:
        yield ("Documentul selectat nu mai este disponibil." if document else "Baza este goală. Adaugă fișiere."), ""
        return
    relevant = [h for h in hits if h[1]]
    if strict and not relevant:
        yield NOT_FOUND + " (niciun fragment suficient de apropiat de întrebare)", sources_md(hits[:3])
        return
    use = relevant if strict else hits
    if MODEL.get("task") not in CHAT_TASKS:
        yield "Încarcă întâi un model de chat (din lista de deasupra sau din Testare).", sources_md(use)
        return
    msgs = build_messages(question, use, history)
    text = ""
    for text, _, _ in _engine.stream_generate(msgs, max_new, 0.1, 0.9):
        yield re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S).strip(), sources_md(use)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if text and NOT_FOUND[:20] not in text and not re.search(r"\[\d+\]", text):
        text += "\n\n⚠️ *Răspunsul nu citează nicio sursă; verifică-l în fragmentele de mai jos.*"
    yield text, sources_md(use)


# ----------------------------------------------------------------------------- funcții pentru interfață
import gradio as gr  # noqa: E402

_DEL = {"kb": None, "t": 0.0}


def docs_rows(kb_name):
    if not kb_name or kb_name not in kb_list():
        return []
    return [[d, m.get("pages") or "—", m.get("chunks", 0), human(m.get("size", 0)), m.get("added", "")]
            for d, m in sorted(KB(kb_name).meta.get("docs", {}).items())]


def kb_info(kb_name):
    if not kb_name or kb_name not in kb_list():
        return "Alege o bază sau creează una nouă."
    m = KB(kb_name).meta
    n = sum(d.get("chunks", 0) for d in m.get("docs", {}).values())
    emb = m.get("embedder", "").split(":", 1)[-1]
    return f"**{kb_name}** · {len(m.get('docs', {}))} documente · {n} fragmente · căutare cu `{emb}`"


def select_document(kb_name, evt: gr.EventData):
    from .document_view import library, scope_label
    rows = docs_rows(kb_name)
    doc = evt.doc or None
    if doc and not any(row[0] == doc for row in rows):
        raise gr.Error("Documentul nu mai este disponibil în baza selectată.")
    return library(kb_name, rows, doc), doc, scope_label(doc), []


def kb_refresh(kb_name):
    from .document_view import library, scope_label
    names = kb_list()
    kb_name = kb_name if kb_name in names else (names[0] if names else None)
    docs = docs_rows(kb_name)
    return (gr.update(choices=names, value=kb_name), docs, gr.update(choices=[r[0] for r in docs], value=None),
            kb_info(kb_name), library(kb_name, docs), None, scope_label(None))


def ui_create(name):
    n = safe_name(name)
    if not n:
        raise gr.Error("Scrie un nume pentru bază (litere, cifre, spații).", print_exception=False)
    KB(n).create()
    return (*kb_refresh(n), "", f"✅ Bază creată: **{n}**. Adaugă documente.")


def ui_add(kb_name, files, folder, progress=gr.Progress()):
    if not kb_name:
        raise gr.Error("Creează sau alege întâi o bază.", print_exception=False)
    paths = [f if isinstance(f, str) else getattr(f, "name", str(f)) for f in (files or [])]
    if folder and folder.strip():
        d = Path(folder.strip()).expanduser()
        if not d.is_dir():
            raise gr.Error(f"Folderul `{d}` nu există.", print_exception=False)
        paths += [str(p) for p in sorted(d.rglob("*")) if p.is_file() and p.suffix.lower() in EXTS]
    if not paths:
        raise gr.Error("Alege fișiere sau scrie un folder.", print_exception=False)
    t0 = time.time()
    try:
        report = KB(kb_name).add_files(paths, progress)
    except httpx.HTTPError as ex:
        raise gr.Error(f"Nu pot calcula sensul fragmentelor (Ollama): {ex}", print_exception=False)
    head = f"✅ Adăugat în {time.time() - t0:.0f}s." if any(r.startswith("✅") for r in report) else "⚠️ Nimic adăugat."
    return (*kb_refresh(kb_name), None, "", head + "\n\n" + "\n".join(f"- {r}" for r in report))


def ui_remove_doc(kb_name, doc):
    if not kb_name or not doc:
        raise gr.Error("Alege documentul de scos.", print_exception=False)
    KB(kb_name).remove_doc(doc)
    return (*kb_refresh(kb_name), f"🗑️ Scos `{doc}` din baza **{kb_name}**.")


def ui_delete_kb(kb_name):
    """Două apăsări în 15 s: șterge baza (copiile documentelor + index); originalele nu sunt atinse."""
    if not kb_name:
        raise gr.Error("Alege baza.", print_exception=False)
    if _DEL["kb"] != kb_name or time.time() - _DEL["t"] > 15:
        _DEL.update(kb=kb_name, t=time.time())
        return (*kb_refresh(kb_name), f"⚠️ Apasă din nou în 15 secunde ca să ștergi baza **{kb_name}** "
                                      "(copiile documentelor și indexul; fișierele tale originale rămân).")
    _DEL["kb"] = None
    KB(kb_name).delete()
    return (*kb_refresh(None), f"🗑️ Baza **{kb_name}** a fost ștearsă.")


def chat_models():
    out = []
    for label, v in _engine._local.local_choices():
        if str(v).lower().endswith(".gguf") or _engine.on_pick_local(v) in CHAT_TASKS:
            out.append((label, v))
    return out


def _history(messages):
    """[(întrebare, răspuns)] din conversația afișată (fără mesajele cu surse)."""
    pairs, q = [], None
    for m in messages or []:
        if m.get("metadata"):
            continue
        content = m.get("content")
        content = content if isinstance(content, str) else ""
        if m.get("role") == "user":
            q = content
        elif m.get("role") == "assistant" and q is not None:
            pairs.append((q, content))
            q = None
    return pairs


def ui_ask(question, messages, kb_name, k, strict, max_new, document=None):
    question = (question or "").strip()
    messages = list(messages or [])
    if not question:
        yield messages, ""
        return
    if not kb_name:
        raise gr.Error("Alege o bază de documente.", print_exception=False)
    hist = _history(messages)
    messages.append({"role": "user", "content": question})
    messages.append({"role": "assistant", "content": "🔎 Caut în documente…"})
    yield messages, ""
    src = ""
    for text, src in answer(question, kb_name, hist, int(k), bool(strict), int(max_new), document):
        messages[-1] = {"role": "assistant", "content": re.sub(r"\s*\[n\]", "", text) or "…"}
        yield messages, ""
    if src:
        messages.append({"role": "assistant", "content": src,
                         "metadata": {"title": "Surse folosite", "status": "done"}})
    yield messages, ""
