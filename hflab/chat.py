"""Chat cu imagini, gândire, istoric salvat și export."""
import gc
import json
import mimetypes
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from .confirmation import confirmed
from .media import prepare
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
import hflab.memory as _memory
import hflab.usage as _usage
import hflab.sources as _sources
import hflab.websearch as _websearch


CHATS_DIR = BASE / "chats"
LAST = {}  # cererea ultimului răspuns tăiat, ca „Continuă răspunsul” să aibă și documentele, internetul și imaginile
CUT_NOTE = " · ✂️ oprit la limita de tokeni: apasă „Continuă răspunsul”"
CONTINUE = ("Răspunsul tău s-a oprit la limita de lungime. Continuă exact de la ultimul caracter, în aceeași limbă și același "
            "format. Nu repeta nimic, nu te scuza și nu adăuga introducere.")


def image_data_uri(path, max_side=1536):
    """Imagine → data URI JPEG (micșorată), cum o așteaptă serverele compatibile OpenAI."""
    import base64
    import io
    from PIL import Image
    from PIL import ImageOps
    if isinstance(path, Image.Image):
        im = path  # colajul video este deja orientat
    else:
        with Image.open(path) as source:
            im = ImageOps.exif_transpose(source)
    im = im.convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


last_rate = None
generating = 0


def normalize_history(history):
    """Gradio 6 trimite liste de blocuri, istoricul local păstrează text și căi."""
    result = []
    for msg in history or []:
        content = msg["content"]
        if not isinstance(content, list):
            result.append(msg)
            continue
        for part in content:
            if part.get("type") == "text":
                value = part["text"]
            elif part.get("type") == "file":
                value = {"path": part["file"]["path"]}
            else:
                raise gr.Error("Format de mesaj necunoscut.")
            result.append({**msg, "content": value})
    return result


STOP = threading.Event()
SUMMARY_TAG = "[Rezumatul discuției de până acum]"


def request_stop():
    """Butonul ⏹ din caseta de mesaj: oprește generarea; răspunsul parțial rămâne și se salvează."""
    STOP.set()


def ctx_size():
    return int(MODEL.get("ctx") or 0) or 4096


def est_tokens(msgs):
    """Estimare rapidă (~3 caractere pe token în română/engleză, ~600 pe imagine)."""
    n = 0
    for m in msgs:
        c = m.get("content")
        if isinstance(c, list):
            n += sum(600 if x.get("type") in ("image_url", "input_audio") else len(x.get("text", "")) // 3 for x in c)
        else:
            n += len(str(c or "")) // 3
        n += 4
    return n


def complete(messages, max_new=400):
    """Un răspuns întreg (fără streaming în UI), pentru rezumat și propuneri de memorie.

    La llama.cpp oprim „gândirea” (Qwen3, Gemma 4…); oricum lăsăm loc în plus, pentru modelele care gândesc tot."""
    info = {"reasoning": ""}
    if MODEL.get("owned") == "llama.cpp":
        info["body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    out = ""
    for out, _, _ in _engine.stream_generate(messages, int(max_new) + 1536, 0.3, 0.9, info):
        pass
    return out.strip()


def thinking_body(think):
    """(câmpuri pentru cerere, notă): „Gândire: Nu” oprește raționamentul, unde interfața permite; „Da” lasă modelul cum e."""
    if think:
        return None, ""
    if MODEL["kind"] == "hf-chat":
        return {"chat_template_kwargs": {"enable_thinking": False}}, ""
    if MODEL["kind"] != "openai":
        return None, ""
    from hflab.dialog import no_think
    body = no_think(MODEL["obj"]["url"], MODEL.get("owned"))
    return body, "" if body else " · acest server nu lasă oprirea gândirii de aici"


def compact(api_hist, system, content, max_new):
    """Conversație prea lungă pentru contextul modelului: rezumă mesajele vechi, păstrează ultimele 2 schimburi.

    Întoarce (api_hist, notă). Rezumatul intră ca o pereche user/assistant (merge cu orice șablon de chat)."""
    budget = ctx_size() - min(int(max_new), ctx_size() // 4) - 256  # o limită mare nu trebuie să scoată conversația
    msgs = [{"role": "system", "content": system}] + api_hist + [{"role": "user", "content": content}]
    if est_tokens(msgs) <= budget * 0.9 or len(api_hist) < 6:
        return api_hist, ""
    old, keep = api_hist[:-4], api_hist[-4:]
    transcript = "\n".join(f"{'Utilizator' if m['role'] == 'user' else 'Asistent'}: {m['content']}"
                           for m in old if isinstance(m.get("content"), str))
    transcript = transcript[-max(2000, int(budget * 2)):]
    try:
        summary = complete([{"role": "user", "content": transcript + "\n\nRezumă discuția de mai sus în cel mult "
                             "200 de cuvinte: ce a cerut utilizatorul, fapte și decizii, cod sau valori importante. "
                             "Scrie în limba discuției, fără introducere."}], 400)
    except Exception:
        summary = ""
    if not summary:  # rezumatul a eșuat: renunțăm la cele mai vechi mesaje
        return keep, " · ✂️ am scos mesajele cele mai vechi (contextul era plin)"
    return ([{"role": "user", "content": f"{SUMMARY_TAG}\n{summary}"},
             {"role": "assistant", "content": "Bine, țin cont de rezumat."}] + keep,
            " · 📝 mesajele vechi au fost rezumate (contextul era plin)")


def api_from_history(history):
    """Mesajele pentru model reconstruite din ce se vede în chat (fără gândire, surse și imagini vechi)."""
    return [{"role": m["role"], "content": _sources.strip(m["content"]) if m["role"] == "assistant" else m["content"]} for m in normalize_history(history)
            if isinstance(m["content"], str) and not m.get("metadata") and m["content"]]


def chat_fn(message, history, api_hist, chat_id, system_prompt, max_new, temperature, top_p, use_memory=True,
            web="local", kb="", think=True):
    """message = {"text", "files"} din MultimodalTextbox. api_hist = mesajele trimise modelului (cu imagini)."""
    history, api_hist = normalize_history(history), list(api_hist or [])
    if isinstance(message, str):
        message = {"text": message, "files": []}
    text = ((message or {}).get("text") or "").strip()
    files = [f if isinstance(f, str) else f.get("path") for f in (message or {}).get("files") or []]
    empty = {"text": "", "files": []}
    if MODEL["task"] not in CHAT_TASKS:
        yield history, message, "Încarcă întâi un model de tip text-generation.", api_hist, chat_id
        return
    if not text and not files:
        yield history, empty, "", api_hist, chat_id
        return
    note = ""
    from . import attach as _attach
    papers = [f for f in files if _attach.is_doc(f)]
    files = [f for f in files if f not in papers]
    try:
        papers = [_attach.keep(f) for f in papers]
        for m in history:  # pagina trimite înapoi copii temporare; le legăm de cele păstrate
            if isinstance(m["content"], dict) and _attach.is_doc(m["content"].get("path")) and Path(m["content"]["path"]).exists():
                m["content"] = {"path": _attach.keep(m["content"]["path"])}
        for paper in papers:
            _attach.pages(paper)
    except (ValueError, OSError) as exc:
        yield history, message, f"⚠️ {exc}", api_hist, chat_id
        return
    if papers and not text:
        text = "Rezumă documentul: despre ce este și ce e important." if len(papers) == 1 else "Rezumă pe scurt fiecare document."
    content = text
    if files:
        if MODEL["kind"] != "openai":
            yield history, message, "Alege un model cu suport vizual sau audio și proiector mmproj ori un server compatibil.", api_hist, chat_id
            return
        try:
            parts, label = prepare(files, image_data_uri)
        except (ValueError, OSError, TypeError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) else "Verifică formatul și reatașează fișierul."
            yield history, message, f"Atașament invalid. {detail}", api_hist, chat_id
            return
        capability = "audio" if label == "audio" else "vision"
        if MODEL.get(capability) is False:
            required = "audio" if capability == "audio" else "vizual"
            yield history, message, f"Modelul încărcat nu are suport {required}. Alege alt model.", api_hist, chat_id
            return
        if not text:
            text = ("Transcrie înregistrarea." if label == "audio" else
                    "Descrie evoluția clipului pe baza cadrelor în ordine." if label.startswith("video")
                    else "Descrie ce vezi.")
        note = " · " + label
        if label == "audio" and MODEL.get("owned") == "llama.cpp":
            note += " · Verifică numerele și numele în înregistrarea originală."
        prompt = text
        if label.startswith("video"):
            prompt = f"Cadre video numerotate în ordine cronologică, de la stânga la dreapta, rând cu rând.\n{text}"
        content = [{"type": "text", "text": prompt}] + parts
    before_upload = len(history)
    previous_api = api_hist
    for f in papers + files:
        history.append({"role": "user", "content": {"path": f}})
    papers = [p for p in _attach.in_history(history) if Path(p).exists()]  # și cele trimise mai devreme în conversație
    if text:
        history.append({"role": "user", "content": text})
    remembered = _memory.remember_request(text)
    if remembered and _memory.add(remembered, src="chat"):
        note += f" · 🧠 am reținut: „{remembered}” (vezi ⚙️ Setări → Memorie)"
    system = _memory.with_memory(system_prompt, use_memory)
    online = web == "internet"
    if online:
        system = f"{system}\n\n{_websearch.INSTRUCTION}\nAzi este {time.strftime('%d.%m.%Y')}.".strip()
    history.append({"role": "assistant", "content": ""})
    t0 = time.time()
    n, ttft, info = None, None, {"reasoning": ""}
    info["body"], said = thinking_body(think)
    note += said
    if files and MODEL.get("owned") == "llama.cpp":
        info["body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    global generating, last_rate
    generating += 1
    think_idx = None
    STOP.clear()
    try:
        yield history, empty, "Pregătesc răspunsul…", api_hist, chat_id
        space = ctx_size() - min(int(max_new), ctx_size() // 4) - 400
        sheets = 0
        if papers:  # locul documentelor: tot textul lor, dar cel mult ~60% din context
            sheets = min(sum(len(t) for p in papers for _, t in _attach.pages(p)) + 400 * len(papers), int(space * 1.5))
        api_hist, cnote = compact(api_hist, system, text + " " * sheets if papers else content, max_new)
        note += cnote
        ask, found = content, []
        if papers:
            left = (space - est_tokens([{"content": system}, *api_hist, {"content": content}])) * 2.5
            extra, said = _attach.context(papers, text, int(max(1500, left)))
            note += said
            ask = [{"type": "text", "text": extra}] + content if files else f"{extra}\n\n{content}"
        if kb and text:
            yield history, empty, f"Caut în documente („{kb}”)…", api_hist, chat_id
            previous = next((m["content"] for m in reversed(api_hist) if m["role"] == "user" and isinstance(m["content"], str)), "")
            extra, names = _sources.documents(text, kb, previous)
            found += [names] if names else []
            ask = [{"type": "text", "text": extra}] + ask if files else f"{extra}\n\nÎntrebare: {ask}"
        query = _websearch.asked(text) if online else None  # „caută: …” scris de tine: caut direct
        if query:
            yield history, empty, f"🌐 Caut pe internet: „{query}”…", api_hist, chat_id
            extra, links, said = _sources.web_prompt(query)
            found += [links] if links else []
            note += said
            ask = [{"type": "text", "text": extra}] + ask if files else f"{extra}\n\nÎntrebarea mea: {ask}"
        msgs = ([{"role": "system", "content": system}] if system else []) + api_hist + [{"role": "user", "content": ask}]
        may_search = online and not query
        if online and MODEL["kind"] == "openai":  # răspuns direct: altfel „gândirea” consumă tokenii înainte să caute
            info["body"] = thinking_body(False)[0]
        started = time.time()
        gen = _engine.stream_generate(msgs, max_new, temperature, top_p, info)
        while True:
            try:
                out, n, ttft = next(gen)
            except StopIteration:
                wanted = _websearch.asked(history[-1]["content"]) if may_search else None
                if not wanted:
                    break
                out = history[-1]["content"]
            else:
                wanted = _websearch.asked(out, complete=True) if may_search else None
            if STOP.is_set():
                gen.close()
                note += " · ⏹ oprit"
                break
            if wanted:  # modelul a cerut o căutare: i-o dau și răspunde din nou
                gen.close()
                may_search = False
                history[-1]["content"] = ""
                yield history, empty, f"🌐 Caut pe internet: „{wanted}”…", api_hist, chat_id
                extra, links, said = _sources.web_prompt(wanted)
                found += [links] if links else []
                note += said
                msgs += [{"role": "assistant", "content": f"CAUTĂ: {wanted}"}, {"role": "user", "content": extra}]
                started, n, ttft = time.time(), None, None
                gen = _engine.stream_generate(msgs, max_new, temperature, top_p, info)
                continue
            if info["reasoning"] and think_idx is None:  # mesaj separat, pliabil, pentru „gândire”
                think_idx = len(history) - 1
                history.insert(think_idx, {"role": "assistant", "content": "",
                                           "metadata": {"title": "Gândire", "status": "pending"}})
            if think_idx is not None:
                history[think_idx]["content"] = info["reasoning"]
            history[-1]["content"] = out
            state = "gândește" if info["reasoning"] and not out else "generez"
            yield history, empty, f"{state}… {time.time() - t0:.1f}s", api_hist, chat_id
        if think_idx is not None:
            history[think_idx]["metadata"] = {"title": "Gândire", "status": "done",
                                              "duration": round(ttft and (time.time() - t0) or 0, 1)}
        if files and not history[-1]["content"].strip():
            if STOP.is_set():
                reason = "Generare oprită."
            elif label == "audio" and not info["reasoning"]:
                reason = ("Modelul nu a returnat text. Ascultă înregistrarea, verifică dacă vocea se aude "
                          "și încearcă un fragment mai clar.")
            else:
                reason = "Modelul nu a trimis un răspuns. Mărește limita de tokeni sau încearcă un fragment mai scurt."
            yield history[:before_upload], message, reason, previous_api, chat_id
            return
        reply = history[-1]["content"]
        cut = not STOP.is_set() and (info.get("finish") == "length" or bool(info["reasoning"] and not reply.strip()))
        if cut and not reply.strip():
            note += " · ⚠️ modelul a gândit până la limita de tokeni: apasă „Continuă răspunsul” și îl scrie direct, fără gândire"
        elif cut:
            note += CUT_NOTE
        LAST.clear()
        if cut:
            LAST.update(reply=reply, msgs=msgs, found=found)
        if found and reply.strip():
            history[-1]["content"] = reply + _sources.SOURCES + " · ".join(found)
        api_hist += [{"role": "user", "content": content if not files else
                      [c for c in content if c["type"] == "text"] + [{"type": "text", "text": f"[{label}]"}]},
                     {"role": "assistant", "content": reply}]
        # imaginile rămân doar în tura curentă (economisim context); textul rămâne în istoric
        summary = api_hist[0]["content"] if api_hist and str(api_hist[0]["content"]).startswith(SUMMARY_TAG) else ""
        chat_id = save_chat(chat_id, history, system_prompt, use_memory=bool(use_memory), summary=summary, cut=cut,
                            params={"max_new": max_new, "temperature": temperature, "top_p": top_p})
        elapsed = time.time() - started - (ttft or 0)
        LAST.update({"id": chat_id} if cut else {})
        last_rate = round(n / elapsed, 1) if n and elapsed > 0 else None
        _usage.note_speed(last_rate, n)
        used = est_tokens(msgs) + len(reply) // 3 if papers else est_tokens([{"role": "system", "content": system}] + api_hist)
        ctx_note = f" · context ~{used:,} / {ctx_size():,}".replace(",", ".")
        yield history, empty, _engine.stats_line(n, ttft, time.time() - started) + ctx_note + note, api_hist, chat_id
    except Exception as e:
        if files and not history[-1]["content"]:
            yield history[:before_upload], message, f"❌ {friendly_error(e)}", previous_api, chat_id
        else:
            yield history, empty, f"❌ {friendly_error(e)}", api_hist, chat_id
    finally:
        generating -= 1


def can_continue(chat_id):
    """Ultimul răspuns din conversație a fost tăiat de limita de tokeni?"""
    return bool(chat_id and _read(chat_id).get("cut"))


def continues_natively():
    """llama.cpp și Ollama continuă ultimul mesaj chiar de la jumătatea cuvântului; celorlalte servere le cerem în cuvinte."""
    return MODEL.get("owned") == "llama.cpp" or (MODEL["kind"] == "openai" and ":11434" in MODEL["obj"]["url"])


def whole_words(text):
    """(textul fără ultimul cuvânt început, spațiul de după el): modelul îl rescrie întreg."""
    kept = re.sub(r"\S+$", "", text)
    if not kept.strip():
        return text, ""
    return kept.rstrip(), kept[len(kept.rstrip()):]


def join_reply(old, new, space=""):
    """Lipește continuarea, fără bucata pe care modelul o repetă de la final."""
    if old.count("```") % 2:  # eram într-un bloc de cod: modelul îl deschide uneori din nou
        new = re.sub(r"^\s*```[\w+-]*\n", "", new)
    for size in range(min(len(old), len(new), 400), 11, -1):
        if old.endswith(new[:size]):
            return old + new[size:]
    return old + (space if new and not new[0].isspace() else "") + new


def continue_reply(history, api_hist, chat_id, system_prompt, max_new, temperature, top_p, use_memory=True, web="local",
                   kb="", think=True):
    """Continuă în același mesaj răspunsul tăiat de limita de tokeni (fără gândire: ea a fost deja făcută)."""
    global generating, last_rate
    history, api_hist = normalize_history(history), list(api_hist or [])
    if MODEL["task"] not in CHAT_TASKS:
        raise gr.Error("Încarcă întâi un model de chat.", print_exception=False)
    if not can_continue(chat_id) or not history or history[-1]["role"] != "assistant" or history[-1].get("metadata"):
        raise gr.Error("Ultimul răspuns nu a fost tăiat, nu am ce continua.", print_exception=False)
    shown, mark, links = str(history[-1]["content"] or "").partition(_sources.SOURCES)
    head = api_hist[:-1] if api_hist and api_hist[-1]["role"] == "assistant" else api_hist
    system = _memory.with_memory(system_prompt, use_memory)
    msgs = ([{"role": "system", "content": system}] if system else []) + head
    if LAST.get("id") == chat_id and LAST.get("reply") == shown:  # cererea întreagă, cu documente, internet și imagini
        msgs = LAST["msgs"]
        links = links or " · ".join(LAST["found"])
    if est_tokens(msgs) + len(shown) // 3 > ctx_size() - 128:
        raise gr.Error("Contextul modelului este plin. Mărește „Context” și încarcă din nou modelul, apoi continuă.",
                       print_exception=False)
    info = {"reasoning": "", "body": thinking_body(False)[0]}
    ask, native = msgs, continues_natively()
    base, space = (shown, "") if native else whole_words(shown)
    if shown.strip():
        ask = msgs + [{"role": "assistant", "content": base}]
        if not native:
            ask = ask + [{"role": "user", "content": CONTINUE}]

    def joined(text):
        if not text:
            return shown
        return shown + text if native else join_reply(base, text, space)
    generating += 1
    STOP.clear()
    t0, n, ttft, new = time.time(), None, None, ""
    try:
        yield history, gr.skip(), "Continui răspunsul…", api_hist, chat_id
        gen = _engine.stream_generate(ask, max_new, temperature, top_p, info)
        for new, n, ttft in gen:
            if STOP.is_set():
                gen.close()
                break
            history[-1]["content"] = joined(new)
            yield history, gr.skip(), f"continui… {time.time() - t0:.1f}s", api_hist, chat_id
        reply = joined(new)
        cut = info.get("finish") == "length" or STOP.is_set()
        history[-1]["content"] = reply + (_sources.SOURCES + links if links and reply.strip() else "")
        api_hist = head + [{"role": "assistant", "content": reply}]
        LAST.clear()
        if cut:
            LAST.update(id=chat_id, reply=reply, msgs=msgs, found=[links] if links else [])
        save_chat(chat_id, history, system_prompt, cut=cut)
        took = time.time() - t0
        last_rate = round(n / (took - (ttft or 0)), 1) if n and took > (ttft or 0) else None
        _usage.note_speed(last_rate, n)
        note = " · ⏹ oprit" if STOP.is_set() else CUT_NOTE if cut else ""
        yield history, gr.skip(), _engine.stats_line(n, ttft, took) + note, api_hist, chat_id
    except Exception as e:
        history[-1]["content"] = shown + mark + links if mark else shown
        yield history, gr.skip(), f"❌ {friendly_error(e)}", api_hist, chat_id
    finally:
        generating -= 1


# ----------------------------------------------------------------------------- istoric conversații
def first_text(history):
    return next((h["content"] for h in normalize_history(history)
                 if h["role"] == "user" and isinstance(h["content"], str) and h["content"].strip()), "")


def auto_title(text, limit=48):
    t = re.sub(r"\s+", " ", text or "").strip()
    return (t[:limit].rsplit(" ", 1)[0] + "…") if len(t) > limit else (t or "Conversație")


def _read(chat_id):
    try:
        return json.loads((CHATS_DIR / f"{chat_id}.json").read_text())
    except (OSError, ValueError, TypeError):
        return {}


def save_chat(chat_id, history, system_prompt, **extra):
    history = normalize_history(history)
    CHATS_DIR.mkdir(exist_ok=True)
    if not chat_id:
        first = first_text(history) or "chat"
        slug = re.sub(r"[^\w-]+", "-", first.lower())[:40].strip("-") or "chat"
        chat_id = time.strftime("%Y%m%d-%H%M%S-") + slug + "-" + uuid.uuid4().hex[:12]
    old = _read(chat_id)
    data = {"title": old.get("title") or auto_title(first_text(history)),
            "created": old.get("created") or time.strftime("%Y-%m-%d %H:%M:%S"),
            **{k: old[k] for k in ("use_memory", "summary", "params") if k in old}, **extra,
            "model": MODEL["name"], "device": MODEL["device"], "system": system_prompt,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "messages": [{"role": h["role"], "content": h["content"] if isinstance(h["content"], str)
                          else {"path": str((h["content"] or {}).get("path", ""))},
                          **({"metadata": h["metadata"]} if h.get("metadata") else {})} for h in history]}
    (CHATS_DIR / f"{chat_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return chat_id


def chat_list():
    if not CHATS_DIR.exists():
        return []
    out = []
    for f in sorted(CHATS_DIR.glob("*.json"), reverse=True)[:200]:
        try:
            d = json.loads(f.read_text())
            n = sum(1 for m in d["messages"] if m["role"] == "user")
            out.append((f"{d.get('saved', '')[:16]} · {(d.get('model') or '?').replace('⚡ ', 'SSD · ')} · {f.stem[16:] or 'chat'} ({n} mesaje)",
                        f.stem))
        except Exception:
            pass
    return out


def chat_open(chat_id):
    """Încarcă o conversație salvată (doar textul ajunge înapoi la model)."""
    if not chat_id:
        raise gr.Error("Alege o conversație.")
    try:
        d = json.loads((CHATS_DIR / f"{chat_id}.json").read_text())
    except (OSError, ValueError):
        raise gr.Error("Conversația nu mai este disponibilă. Actualizează lista.") from None
    for msg in d["messages"]:
        if (msg.get("metadata") or {}).get("title") == "💭 Gândire":
            msg["metadata"]["title"] = "Gândire"
    history = [m for m in d["messages"] if not isinstance(m["content"], dict) or Path(m["content"]["path"]).exists()]
    api = api_from_history(d["messages"])
    return history, api, d.get("system", ""), chat_id, f"📂 Deschis: {d.get('saved')} · model: {d.get('model')}"


def chat_export(chat_id, history, system_prompt):
    history = normalize_history(history)
    if not history:
        return gr.update(value=None, visible=False), "Nimic de exportat."
    chat_id = chat_id or save_chat(None, history, system_prompt)
    lines = [f"# Conversație HF Lab — {MODEL['name'] or ''}", "", f"_System:_ {system_prompt}", ""]
    for h in history:
        c = h["content"]
        if isinstance(c, dict):
            name = Path(c.get("path", "")).name
            kind = (mimetypes.guess_type(name)[0] or "").split("/")[0]
            title = {"audio": "Audio", "video": "Video", "image": "Imagine"}.get(kind, "Fișier")
            lines.append(f"**Tu:** {title} · `{name}`\n")
        elif h.get("metadata"):
            lines.append("<details><summary>Gândire</summary>\n\n" + c + "\n\n</details>\n")
        else:
            lines.append(f"**{'Tu' if h['role'] == 'user' else 'Model'}:** {c}\n")
    out = CHATS_DIR / f"{chat_id}.md"
    out.write_text("\n".join(lines))
    return gr.update(value=str(out), visible=True), f"📤 Exportat `{out.name}`"


def delete_from_archive(selected, active):
    if not selected:
        raise gr.Error("Alege conversația pe care vrei să o ștergi.")
    pick, status = chat_delete(selected)
    reset = ([], [], None) if selected == active else (gr.skip(), gr.skip(), active)
    return pick, status, *reset, gr.update(value=None, visible=False)


def chat_delete(chat_id):
    if chat_id:
        for ext in (".json", ".md"):
            f = CHATS_DIR / f"{chat_id}{ext}"
            if f.exists():
                f.unlink()
        from . import attach
        attach.clean()
    return gr.update(choices=chat_list(), value=None), "🗑️ Conversație ștearsă."


def regenerate(history, api, system, maximum, temperature, top_p, use_memory=True, web="local", kb="", think=True):
    """Ramifică ultima întrebare într-o conversație separată."""
    if (not api or len(api) < 2 or api[-1]["role"] != "assistant"
            or api[-2]["role"] != "user" or not isinstance(api[-2]["content"], str)):
        raise gr.Error("Regenerarea necesită o întrebare text.")
    history = normalize_history(history)
    index = max(i for i, m in enumerate(history) if m["role"] == "user")
    yield from chat_fn(api[-2]["content"], history[:index], api[:-2], None, system, maximum, temperature, top_p,
                       use_memory, web, kb, think)


# ----------------------------------------------------------------------------- lista din stânga (ca la Claude / ChatGPT)
ZILE = ["lun", "mar", "mie", "joi", "vin", "sâm", "dum"]


def when(saved, now=None):
    """„azi 14:20”, „ieri 09:05”, „joi 18.12”, „12.11.2026”."""
    import datetime as dt
    try:
        t = dt.datetime.strptime(saved[:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return ""
    now = now or dt.datetime.now()
    days = (now.date() - t.date()).days
    if days == 0:
        return f"azi {t:%H:%M}"
    if days == 1:
        return f"ieri {t:%H:%M}"
    if days < 7:
        return f"{ZILE[t.weekday()]} {t:%d.%m}"
    return f"{t:%d.%m.%Y}"


def sidebar_choices(query=""):
    """[(„Titlu · azi 14:20”, id)] cele mai recente întâi; `query` caută în titlu și în mesaje."""
    if not CHATS_DIR.exists():
        return []
    q = (query or "").strip().lower()
    items = []
    for f in CHATS_DIR.glob("*.json"):
        d = _read(f.stem)
        if not d:
            continue
        title = d.get("title") or auto_title(first_text(d.get("messages")))
        if q and q not in title.lower() and not any(
                isinstance(m.get("content"), str) and q in m["content"].lower() for m in d.get("messages", [])):
            continue
        items.append((d.get("saved", ""), f"{title} · {when(d.get('saved'))}", f.stem))
    return [(label, cid) for _, label, cid in sorted(items, reverse=True)[:300]]


def sidebar_open(chat_id):
    """Deschide o conversație din listă: chat, mesaje pentru model, instrucțiuni, id, stare, titlu, memorie."""
    history, api, system, chat_id, status = chat_open(chat_id)
    d = _read(chat_id)
    if d.get("summary") and len(api) > 4:  # conversația fusese rezumată: modelul primește rezumatul + finalul
        api = [{"role": "user", "content": d["summary"]},
               {"role": "assistant", "content": "Bine, țin cont de rezumat."}] + api[-4:]
    return history, api, system, chat_id, status, d.get("title", ""), d.get("use_memory", True)


def chat_rename(chat_id, title):
    title = re.sub(r"\s+", " ", title or "").strip()[:80]
    if not chat_id:
        raise gr.Error("Deschide întâi o conversație din listă.", print_exception=False)
    if not title:
        raise gr.Error("Scrie un nume.", print_exception=False)
    d = _read(chat_id)
    if not d:
        raise gr.Error("Conversația nu mai există.", print_exception=False)
    d["title"] = title
    (CHATS_DIR / f"{chat_id}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    return gr.update(choices=sidebar_choices(), value=chat_id), "✏️ Redenumită."




def sidebar_delete(chat_id, query, session):
    """Al doilea clic în 15 s confirmă ștergerea (nu se poate anula)."""
    if not chat_id:
        raise gr.Error("Alege conversația din listă.", print_exception=False)
    if not confirmed(session, chat_id):
        title = _read(chat_id).get("title", "")
        return gr.update(), f"⚠️ Apasă din nou „Șterge” în 15 s ca să ștergi definitiv „{title}”.", \
            gr.skip(), gr.skip(), gr.skip()
    chat_delete(chat_id)
    return gr.update(choices=sidebar_choices(query), value=None), "🗑️ Conversație ștearsă.", [], [], None


def _last_user_index(history):
    return max((i for i, m in enumerate(history) if m["role"] == "user" and isinstance(m["content"], str)),
               default=None)


def retry_inplace(history, api_hist, chat_id, system, max_new, temperature, top_p, use_memory=True, web="local", kb="",
                  think=True):
    """↻ pe ultimul răspuns: îl generează din nou în aceeași conversație."""
    history = normalize_history(history)
    i = _last_user_index(history)
    if i is None:
        raise gr.Error("Nu am o întrebare de regenerat.", print_exception=False)
    text = history[i]["content"]
    start = i
    while start > 0 and history[start - 1]["role"] == "user" and isinstance(history[start - 1]["content"], dict):
        start -= 1  # imaginile trimise cu întrebarea
    files = [history[k]["content"]["path"] for k in range(start, i)]
    yield from chat_fn({"text": text, "files": files}, history[:start], api_from_history(history[:start]), chat_id,
                       system, max_new, temperature, top_p, use_memory, web, kb, think)


def _edited(value):
    """Textul dintr-un mesaj modificat (Gradio îl trimite ca text, bloc sau listă de blocuri)."""
    if isinstance(value, dict):
        value = value.get("text", "")
    if isinstance(value, list):
        value = " ".join(p.get("text", "") for p in value if isinstance(p, dict))
    return value if isinstance(value, str) else ""


def correct_reply(history, api_hist, chat_id, system, idx, text, previous):
    """Răspuns corectat de utilizator: rămâne în conversație și devine exemplu de antrenare."""
    import hflab.corrections as _corrections
    at = max((i for i in range(idx) if history[i]["role"] == "user" and isinstance(history[i]["content"], str)), default=None)
    if at is None or history[idx].get("metadata"):
        raise gr.Error("Poți corecta doar răspunsurile la o întrebare scrisă.", print_exception=False)
    if not (text or "").strip():
        raise gr.Error("Răspunsul corectat este gol.", print_exception=False)
    if at and isinstance(history[at - 1]["content"], dict) and history[at - 1]["role"] == "user":
        raise gr.Error("Răspunsurile despre fișiere atașate nu pot fi folosite la antrenare.", print_exception=False)
    old = previous or history[idx]["content"]
    history[idx] = {**history[idx], "content": text}
    chat_id = save_chat(chat_id, history, system)
    note = _corrections.record(chat_id, history[at]["content"], old, text, MODEL.get("name") or _read(chat_id).get("model"))
    head = api_hist[:2] if api_hist and str(api_hist[0].get("content", "")).startswith(SUMMARY_TAG) else []
    api = api_from_history(history)
    return history, gr.skip(), note, head + (api[-4:] if head else api), chat_id


def edit_message(history, api_hist, chat_id, system, max_new, temperature, top_p, use_memory, web, kb,
                 think, evt: gr.EditData):
    """✎ pe un mesaj al tău: conversația continuă de la el (ce era după dispare). Pe un răspuns: îl corectezi."""
    history = normalize_history(history)
    idx = evt.index if isinstance(evt.index, int) else (evt.index or [0])[0]
    if idx >= len(history):
        raise gr.Error("Mesajul nu mai există.", print_exception=False)
    text = _edited(evt.value)
    if history[idx]["role"] == "assistant":
        yield correct_reply(history, list(api_hist or []), chat_id, system, idx, text,
                            _edited(getattr(evt, "previous_value", None)))
        return
    yield from chat_fn(text, history[:idx], api_from_history(history[:idx]), chat_id, system, max_new, temperature,
                       top_p, use_memory, web, kb, think)


def propose_memory(api_hist):
    if MODEL["task"] not in CHAT_TASKS:
        raise gr.Error("Încarcă întâi un model de chat.", print_exception=False)
    if not api_hist:
        raise gr.Error("Conversația e goală.", print_exception=False)
    try:
        found = _memory.propose_from(api_hist, lambda msgs: complete(msgs, 300))
    except Exception as e:
        raise gr.Error(f"Modelul nu a putut propune: {friendly_error(e)}", print_exception=False) from None
    if not found:
        return "🧠 Modelul nu a găsit nimic nou de reținut."
    return (f"🧠 {len(found)} propuneri de memorie: " + "; ".join(f"„{p}”" for p in found)
            + ". Le aprobi în ⚙️ Setări → Memorie.")
