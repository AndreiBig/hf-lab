"""Small, session-local companion to the main conversation."""
from html import escape
import time

import gradio as gr

from . import chat, engine, rag, work
from .core import CHAT_TASKS, MODEL


def mini_reply(prompt, state):
    text = (prompt or "").strip()
    if not text:
        raise gr.Error("Scrie o întrebare.")
    if not MODEL.get("kind") or MODEL.get("task") not in CHAT_TASKS:
        raise gr.Error("Încarcă un model de conversație din Modele instalate.")
    if chat.generating or work.blocked():
        raise gr.Error("Modelul este ocupat. Încearcă după încheierea generării.")
    name = MODEL.get("name")
    history = state.get("messages", [])[-8:] if state and state.get("name") == name else []
    messages = [*history, {"role": "user", "content": text}]

    def render(answer):
        return "".join(f'<p class="nx-{m["role"]}">{escape(m["content"])}</p>'
                       for m in [*messages, {"role": "assistant", "content": answer}])

    chat.generating += 1
    try:
        yield render("Generez…"), "", gr.skip()
        answer, last = "", 0
        for answer, _, _ in engine.stream_generate(messages, 384, 0, .9, {"body": chat.thinking_body(False)[0]}):
            if time.monotonic() - last > .12 and answer:
                last = time.monotonic()
                yield render(answer), gr.skip(), gr.skip()
        if not answer.strip():
            yield render("Modelul nu a returnat text."), text, gr.skip()
            return
        yield render(answer) + '<span data-finished hidden></span>', gr.skip(), {"name": name, "messages": [
            *messages, {"role": "assistant", "content": answer}]}
    except Exception as exc:
        yield render(chat.friendly_error(exc)), text, gr.skip()
    finally:
        chat.generating -= 1


def companion():
    with gr.Column(elem_id="nxChat", min_width=0):
        gr.HTML('<div class="nxChatTop"><b>Chat rapid</b><button type="button" data-nx="closeChat" aria-label="Închide chatul">Închide</button></div>')
        pick = gr.Dropdown(rag.chat_models(), label="Model de conversație", filterable=True)
        load = gr.Button("Încarcă în Testare", elem_id="nxQuickLoad", size="sm")
        state = gr.State({})
        output = gr.HTML('<p>Scrie modelului activ. Conversația rămâne în această sesiune.</p>', elem_id="nxReplies")
        prompt = gr.Textbox(lines=1, max_lines=4, placeholder="Întreabă modelul activ…", show_label=False, container=False)
        with gr.Row():
            send = gr.Button("Trimite", elem_id="nxSend", variant="primary", size="sm")
            clear = gr.Button("Golește", size="sm")
        streaming = gr.on([send.click, prompt.submit], mini_reply, [prompt, state], [output, prompt, state],
                          show_progress="hidden", concurrency_id="mini_chat", concurrency_limit=1)
        clear.click(lambda: ("", "", {}), None, [output, prompt, state], cancels=[streaming], show_progress="hidden")
    return load, pick
