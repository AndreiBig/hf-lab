"""Răspunsuri tăiate și continuate, alegerea gândirii, mediul închis pentru codul scris de modele."""
import json

import pytest

import hf_apps
from hflab import chat, engine, quality, sandbox, sources


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    monkeypatch.setattr(chat, "LAST", {})
    for k, v in dict(task="text-generation", kind="openai", owned="llama.cpp", vision=False, ctx=16384, name="m",
                     obj={"url": "http://127.0.0.1:8080/v1", "model": "m"}).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    calls, plan = [], []

    def stream(messages, max_new, temperature, top_p, info=None, model=None):
        text, finish, thought = plan.pop(0)
        calls.append((messages, info.get("body")))
        info["finish"], info["reasoning"] = finish, thought
        yield text, 5, .1
    monkeypatch.setattr(chat._engine, "stream_generate", stream)
    return calls, plan


def ask(text="Scrie", think=True, kb=""):
    return list(chat.chat_fn(text, [], [], None, "S", 64, .3, .9, False, "local", kb, think))[-1]


def more(out):
    return list(chat.continue_reply(out[0], out[3], out[4], "S", 64, .3, .9, False))[-1]


def test_cut_reply_continues_in_the_same_message(model):
    calls, plan = model
    plan += [("Unu, doi,", "length", ""), (" trei, patru,", "length", ""), (" gata.", "stop", "")]
    out = ask()
    assert "Continuă răspunsul" in out[2] and chat.can_continue(out[4])
    out = more(out)
    assert out[0][-1]["content"] == "Unu, doi, trei, patru," and chat.can_continue(out[4])
    assert calls[-1][0][-1] == {"role": "assistant", "content": "Unu, doi,"}
    out = more(out)
    assert [m["content"] for m in out[0]] == ["Scrie", "Unu, doi, trei, patru, gata."]
    assert out[3][-1]["content"] == "Unu, doi, trei, patru, gata." and len(out[3]) == 2
    assert not chat.can_continue(out[4]) and "Continuă" not in out[2]
    with pytest.raises(Exception):
        more(out)


def test_finished_reply_has_nothing_to_continue(model):
    model[1].append(("Gata.", "stop", ""))
    out = ask()
    assert not chat.can_continue(out[4]) and not chat.LAST


def test_reply_lost_in_thinking_is_written_without_thinking(model):
    calls, plan = model
    plan += [("", "length", "mă tot gândesc"), ("Răspunsul.", "stop", "")]
    out = ask()
    assert calls[0][1] is None and "Continuă răspunsul" in out[2]
    out = more(out)
    assert out[0][-1]["content"] == "Răspunsul." and calls[-1][0][-1]["role"] == "user"
    assert calls[-1][1] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_continue_keeps_documents_and_sources(model, monkeypatch):
    calls, plan = model
    monkeypatch.setattr(chat._sources, "documents", lambda *a: ("FRAGMENT din act", "act.pdf"))
    plan += [("Chiria este", "length", ""), (" 100.", "stop", "")]
    out = more(ask("Cât e chiria?", kb="acte"))
    assert "FRAGMENT din act" in str(calls[-1][0])
    assert out[0][-1]["content"] == "Chiria este 100." + sources.SOURCES + "act.pdf"
    assert out[3][-1]["content"] == "Chiria este 100."


def test_saved_chat_continues_after_restart(model):
    calls, plan = model
    plan += [("Unu,", "length", ""), (" doi.", "stop", "")]
    out = ask()
    chat.LAST.clear()
    history, api, _, cid, *_ = chat.sidebar_open(out[4])
    out = more((history, None, None, api, cid))
    assert out[0][-1]["content"] == "Unu, doi." and [m["role"] for m in calls[-1][0]] == ["system", "user", "assistant"]


def test_other_servers_are_asked_to_continue(model, monkeypatch):
    calls, plan = model
    monkeypatch.setitem(chat.MODEL, "owned", False)
    monkeypatch.setitem(chat.MODEL, "obj", {"url": "http://172.17.0.1:11434/v1", "model": "m"})
    plan += [("14, 1", "length", ""), ("5, 16", "stop", "")] * 2
    assert more(ask())[0][-1]["content"] == "14, 15, 16"  # Ollama continuă singur
    assert calls[-1][0][-1]["role"] == "assistant" and calls[-1][1] == {"reasoning_effort": "none"}
    monkeypatch.setitem(chat.MODEL, "obj", {"url": "http://127.0.0.1:8180/v1", "model": "m"})
    plan[1] = ("15, 16", "stop", "")  # Strata: rescrie cuvântul început
    out = more(ask())
    assert out[0][-1]["content"] == "14, 15, 16"
    assert calls[-1][0][-2:] == [{"role": "assistant", "content": "14,"}, {"role": "user", "content": chat.CONTINUE}]


def test_failed_continuation_keeps_the_reply(model, monkeypatch):
    model[1].append(("Unu,", "length", ""))
    out = ask()

    def broken(*a, **k):
        raise RuntimeError("oprit")
        yield
    monkeypatch.setattr(chat._engine, "stream_generate", broken)
    after = more(out)
    assert after[0][-1]["content"] == "Unu," and "❌" in after[2] and chat.can_continue(out[4])


def test_join_drops_repeated_tail_and_reopened_code():
    assert chat.join_reply("Text lung care se termină aici", "care se termină aici și continuă") == \
        "Text lung care se termină aici și continuă"
    assert chat.join_reply("```python\nx = 1\n", "```python\ny = 2\n```") == "```python\nx = 1\ny = 2\n```"
    assert chat.whole_words("def f():\n    rez") == ("def f():", "\n    ") and chat.whole_words("cuv") == ("cuv", "")
    assert chat.join_reply("def f():", "rezultat = 1", "\n    ") == "def f():\n    rezultat = 1"


def test_thinking_choice(model, monkeypatch):
    calls, plan = model
    plan += [("a", "stop", "")] * 3
    ask(think=True)
    ask(think=False)
    assert calls[0][1] is None and calls[1][1] == {"chat_template_kwargs": {"enable_thinking": False}}
    monkeypatch.setitem(chat.MODEL, "owned", False)
    monkeypatch.setitem(chat.MODEL, "obj", {"url": "https://exemplu.ro/v1", "model": "m"})
    assert "nu lasă oprirea" in ask(think=False)[2]


def test_big_limit_does_not_summarize_a_short_chat(model):
    api = [{"role": r, "content": "x" * 900} for _ in range(4) for r in ("user", "assistant")]
    assert chat.compact(api, "S", "întrebare", 16384) == (api, "")


def test_stream_reports_the_token_limit(monkeypatch):
    import httpx
    lines = [{"choices": [{"delta": {"content": "a"}}]}, {"choices": [{"delta": {}, "finish_reason": "length"}]}]
    body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
    real = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=body)))
    monkeypatch.setattr(hf_apps.httpx, "stream", lambda *a, **k: real.stream(*a, **k))
    info = {}
    m = {"kind": "openai", "obj": {"url": "http://x/v1", "model": "m"}}
    assert list(engine.stream_generate([], 1, 0, 1, info, m))[-1][0] == "a" and info["finish"] == "length"


# ----------------------------------------------------------------------------- mediul închis
def test_no_code_runs_without_the_closed_environment(monkeypatch):
    monkeypatch.setattr(sandbox, "_READY", {"ok": False})
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    monkeypatch.setattr(sandbox, "_run", lambda *a: pytest.fail("a rulat"))
    monkeypatch.setitem(quality.MODEL, "task", "text-generation")
    monkeypatch.setattr(quality, "ask", lambda q: "391")
    monkeypatch.setattr(quality, "QUALITY_FILE", quality.Path("/dev/null"))
    monkeypatch.setattr(quality, "all_questions", lambda: [quality.QUESTIONS[0], quality.QUESTIONS[-1]])
    row, details = quality.run_quality_current()
    assert row["scor"] == "100%" and details[-1][-1] == "nerulat" and "1 întrebări de cod" in quality.skipped(details)


@pytest.mark.skipif(not sandbox.ready(), reason="bubblewrap lipsește")
def test_model_code_cannot_reach_files_network_or_disk(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    status, out = sandbox.run(f"""
import os, socket
print(os.path.exists({str(secret)!r}), os.path.exists("/home"), os.path.exists("/etc/passwd"), len(os.environ) > 3)
for path in ("/x", "/usr/x", "/dev/shm/x", {str(secret)!r}):
    try:
        open(path, "w"); print("scris")
    except OSError:
        pass
try:
    socket.create_connection(("1.1.1.1", 53), 2); print("internet")
except OSError:
    pass
""")
    assert (status, out) == (0, "False False False False\n") and secret.read_text() == "x"


@pytest.mark.skipif(not sandbox.ready(), reason="bubblewrap lipsește")
def test_endless_output_is_stopped():
    status, out = sandbox.run("while True: print('x' * 1000)")
    assert status != 0 and len(out) <= 1024 ** 2
