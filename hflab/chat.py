"""Chat cu imagini, gândire, istoric salvat și export."""
import gc
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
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


CHATS_DIR = BASE / "chats"


def image_data_uri(path, max_side=1536):
    """Imagine → data URI JPEG (micșorată), cum o așteaptă serverele compatibile OpenAI."""
    import base64
    import io
    from PIL import Image
    im = Image.open(path)
    im = im.convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def chat_fn(message, history, api_hist, chat_id, system_prompt, max_new, temperature, top_p):
    """message = {"text", "files"} din MultimodalTextbox. api_hist = mesajele trimise modelului (cu imagini)."""
    history, api_hist = list(history or []), list(api_hist or [])
    if isinstance(message, str):
        message = {"text": message, "files": []}
    text = (message or {}).get("text", "").strip()
    files = [f if isinstance(f, str) else f.get("path") for f in (message or {}).get("files") or []]
    empty = {"text": "", "files": []}
    if MODEL["task"] not in CHAT_TASKS:
        yield history, message, "Încarcă întâi un model de tip text-generation.", api_hist, chat_id
        return
    if not text and not files:
        yield history, empty, "", api_hist, chat_id
        return
    note = ""
    if files and MODEL["kind"] != "openai":
        note = " · ⚠️ imaginile sunt ignorate: modelul încărcat nu primește imagini (folosește motorul llama.cpp)"
        files = []
    elif files and not MODEL.get("vision") and MODEL.get("owned"):
        note = " · ⚠️ modelul nu are proiector de imagine (mmproj) în folder: probabil va ignora imaginea"
    content = text
    if files:
        content = [{"type": "text", "text": text or "Descrie imaginea."}] + \
                  [{"type": "image_url", "image_url": {"url": image_data_uri(f)}} for f in files]
    for f in files:
        history.append({"role": "user", "content": {"path": f}})
    if text:
        history.append({"role": "user", "content": text})
    msgs = ([{"role": "system", "content": system_prompt}] if system_prompt.strip() else []) + api_hist + \
        [{"role": "user", "content": content}]
    history.append({"role": "assistant", "content": ""})
    t0 = time.time()
    n, ttft, info = None, None, {"reasoning": ""}
    think_idx = None
    try:
        for out, n, ttft in _engine.stream_generate(msgs, max_new, temperature, top_p, info):
            if info["reasoning"] and think_idx is None:  # mesaj separat, pliabil, pentru „gândire”
                think_idx = len(history) - 1
                history.insert(think_idx, {"role": "assistant", "content": "",
                                           "metadata": {"title": "💭 Gândire", "status": "pending"}})
            if think_idx is not None:
                history[think_idx]["content"] = info["reasoning"]
            history[-1]["content"] = out
            state = "gândește" if info["reasoning"] and not out else "generez"
            yield history, empty, f"{state}… {time.time() - t0:.1f}s", api_hist, chat_id
        if think_idx is not None:
            history[think_idx]["metadata"] = {"title": "💭 Gândire", "status": "done",
                                              "duration": round(ttft and (time.time() - t0) or 0, 1)}
        api_hist += [{"role": "user", "content": content if not files else
                      [c for c in content if c["type"] == "text"] + [{"type": "text", "text": "[imagine]"}]},
                     {"role": "assistant", "content": history[-1]["content"]}]
        # imaginile rămân doar în tura curentă (economisim context); textul rămâne în istoric
        chat_id = save_chat(chat_id, history, system_prompt)
        yield history, empty, _engine.stats_line(n, ttft, time.time() - t0) + note, api_hist, chat_id
    except Exception as e:
        yield history, empty, f"❌ {friendly_error(e)}", api_hist, chat_id


# ----------------------------------------------------------------------------- istoric conversații
def save_chat(chat_id, history, system_prompt):
    CHATS_DIR.mkdir(exist_ok=True)
    if not chat_id:
        first = next((h["content"] for h in history if h["role"] == "user" and isinstance(h["content"], str)), "chat")
        slug = re.sub(r"[^\w-]+", "-", first.lower())[:40].strip("-") or "chat"
        chat_id = time.strftime("%Y%m%d-%H%M%S-") + slug
    data = {"model": MODEL["name"], "device": MODEL["device"], "system": system_prompt,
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
            out.append((f"{d.get('saved', '')[:16]} · {d.get('model') or '?'} · {f.stem[16:] or 'chat'} ({n} mesaje)",
                        f.stem))
        except Exception:
            pass
    return out


def chat_open(chat_id):
    """Încarcă o conversație salvată (doar textul ajunge înapoi la model)."""
    if not chat_id:
        return gr.update(), gr.update(), gr.update(), None, "Alege o conversație."
    d = json.loads((CHATS_DIR / f"{chat_id}.json").read_text())
    history = [m for m in d["messages"] if not isinstance(m["content"], dict) or Path(m["content"]["path"]).exists()]
    api = [{"role": m["role"], "content": m["content"]} for m in d["messages"]
           if isinstance(m["content"], str) and not m.get("metadata") and m["content"]]
    return history, api, d.get("system", ""), chat_id, f"📂 Deschis: {d.get('saved')} · model: {d.get('model')}"


def chat_export(chat_id, history, system_prompt):
    if not history:
        return gr.update(value=None, visible=False), "Nimic de exportat."
    chat_id = chat_id or save_chat(None, history, system_prompt)
    lines = [f"# Conversație HF Lab — {MODEL['name'] or ''}", "", f"_System:_ {system_prompt}", ""]
    for h in history:
        c = h["content"]
        if isinstance(c, dict):
            lines.append(f"**Tu:** 🖼️ `{Path(c.get('path', '')).name}`\n")
        elif h.get("metadata"):
            lines.append("<details><summary>💭 Gândire</summary>\n\n" + c + "\n\n</details>\n")
        else:
            lines.append(f"**{'Tu' if h['role'] == 'user' else 'Model'}:** {c}\n")
    out = CHATS_DIR / f"{chat_id}.md"
    out.write_text("\n".join(lines))
    return gr.update(value=str(out), visible=True), f"📤 Exportat `{out.name}`"


def chat_delete(chat_id):
    if chat_id:
        for ext in (".json", ".md"):
            f = CHATS_DIR / f"{chat_id}{ext}"
            if f.exists():
                f.unlink()
    return gr.update(choices=chat_list(), value=None), "🗑️ Conversație ștearsă."
