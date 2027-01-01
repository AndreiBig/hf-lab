import gradio as gr
import pytest

from hflab import neural


@pytest.fixture
def model(monkeypatch):
    for key, value in dict(name="local", kind="hf-chat", task="text-generation").items():
        monkeypatch.setitem(neural.MODEL, key, value)
    monkeypatch.setattr(neural.chat, "generating", 0)
    monkeypatch.setattr(neural.work, "blocked", lambda: "")


def test_quick_chat_session(model, monkeypatch):
    def generate(messages, *args):
        assert len(messages) <= 9
        yield "<test>", 1, .2

    monkeypatch.setattr(neural.engine, "stream_generate", generate)
    state = {"name": "other", "messages": [{"role": "user", "content": "previous"}]}
    for _ in range(7):
        fragment, _, state = list(neural.mini_reply("<input>", state))[-1]
        assert "previous" not in fragment
        assert "&lt;input&gt;" in fragment and "&lt;test&gt;" in fragment
        assert state["messages"][-1]["content"] == "<test>"
        assert neural.chat.generating == 0
    assert len(state["messages"]) == 10


def test_quick_chat_cancel(model):
    stream = neural.mini_reply("Salut", {})
    next(stream)
    assert neural.chat.generating == 1
    with pytest.raises(gr.Error):
        next(neural.mini_reply("Salut", {}))
    stream.close()
    assert neural.chat.generating == 0


def test_quick_chat_failure(model, monkeypatch):
    def fail(*args):
        raise ValueError("invalid")

    monkeypatch.setattr(neural.engine, "stream_generate", fail)
    _, restored, _ = list(neural.mini_reply("Salut", {}))[-1]
    assert restored == "Salut"
    assert neural.chat.generating == 0
    with pytest.raises(gr.Error):
        next(neural.mini_reply(" ", {}))
