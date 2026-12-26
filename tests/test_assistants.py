"""Asistenți, internet și documente în chat, corecturi."""
import json
from types import SimpleNamespace

import pytest

from hflab import assistants, chat, corrections, sources


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path / "chats")
    (tmp_path / "chats").mkdir()
    monkeypatch.setattr(assistants, "STORE", tmp_path / "asistenti.json")
    monkeypatch.setattr(assistants, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(corrections, "STORE", tmp_path / "date" / "corecturi.json")
    monkeypatch.setattr(corrections, "OUTPUT", tmp_path / "date" / "din_corecturi.jsonl")
    for k, v in dict(task="text-generation", kind="openai", vision=False, ctx=8192, name="M", device="", path=None, owned=None, obj={"url": "http://127.0.0.1:8080/v1", "model": "m"}).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    return tmp_path


def speak(monkeypatch, *replies):
    seen, left = [], list(replies)

    def stream(messages, *_):
        seen.append([dict(m) for m in messages])
        for piece in left.pop(0):
            yield piece, 3, .01
    monkeypatch.setattr(chat._engine, "stream_generate", stream)
    return seen


def test_assistant_round_trip(lab, monkeypatch):
    model = lab / "models" / "x.gguf"
    model.parent.mkdir()
    model.write_bytes(b"GGUF")
    monkeypatch.setitem(chat.MODEL, "path", str(model))
    assistants.save(" Clienți ", "Politicos", 700, .3, .9, False, "internet", "", True)
    assert assistants.names()[:2] == [assistants.NONE, "Clienți"] and "Programator" in assistants.names()
    got = assistants.apply("Clienți")
    assert got[:6] == ("Politicos", 700, .3, .9, False, "internet") and got[7] == ""  # modelul e deja încărcat
    monkeypatch.setitem(chat.MODEL, "path", None)
    assert assistants.apply("Clienți")[7] == "x.gguf"
    model.unlink()
    assert assistants.apply("Clienți")[7] == "" and "nu mai este pe disc" in assistants.apply("Clienți")[9]
    session = {}
    assistants.delete("Clienți", session)
    assert "Clienți" in assistants.own()
    assistants.delete("Clienți", session)
    assert not assistants.own()
    with pytest.raises(Exception):
        assistants.delete("Programator", {})
    with pytest.raises(Exception):
        assistants.save("  ", "", 1, 1, 1, True, "local", "", False)


def test_chat_searches_only_when_allowed(lab, monkeypatch):
    asked = []
    monkeypatch.setattr(sources.websearch, "research", lambda q, *a: asked.append(q) or (
        "REZULTATE", [{"title": "Curs [BNR]", "url": "https://bnr.ro/a(b)", "snippet": ""}, {"title": "x", "url": "javascript:1", "snippet": ""}]))
    seen = speak(monkeypatch, ["CAUTĂ: curs euro\n", "CAUTĂ: curs euro\nmai mult"], ["5,09 lei."])
    history, _, status, api, key = list(chat.chat_fn("Cât e euro?", [], [], None, "S", 64, .3, .9, False, "internet"))[-1]
    assert asked == ["curs euro"] and "curs euro" in status
    assert history[-1]["content"].startswith("5,09 lei.") and "https://bnr.ro/a(b%29" in history[-1]["content"]
    assert "javascript" not in history[-1]["content"]
    assert "REZULTATE" in seen[1][-1]["content"] and api[-1]["content"] == "5,09 lei." and api[-2]["content"] == "Cât e euro?"
    assert chat.api_from_history(history)[-1]["content"] == "5,09 lei."
    # local: aceeași replică rămâne text, fără nicio căutare
    speak(monkeypatch, ["CAUTĂ: curs euro"])
    out = list(chat.chat_fn("Cât e euro?", [], [], None, "S", 64, .3, .9, False))[-1]
    assert out[0][-1]["content"] == "CAUTĂ: curs euro" and len(asked) == 1


def test_chat_goes_on_when_search_fails(lab, monkeypatch):
    def refuse(*_):
        raise RuntimeError("Motorul de căutare a refuzat.")
    monkeypatch.setattr(sources.websearch, "research", refuse)
    seen = speak(monkeypatch, ["CAUTĂ: x y z"], ["Nu am putut verifica."])
    out = list(chat.chat_fn("?", [], [], None, "", 64, .3, .9, False, "internet"))[-1]
    assert out[0][-1]["content"] == "Nu am putut verifica." and "refuzat" in seen[1][-1]["content"]


def test_chat_with_documents(lab, monkeypatch):
    from hflab import rag
    hits = [(.9, True, {"doc": "contract.pdf", "page": 3, "text": "Chiria este 400."}), (.1, False, {"doc": "alt.txt", "text": "nimic"})]
    monkeypatch.setattr(rag, "KB", lambda name: SimpleNamespace(search=lambda *a: hits))
    seen = speak(monkeypatch, ["400 [1]"])
    history, _, _, api, _ = list(chat.chat_fn("Cât e chiria?", [], [], None, "", 64, .3, .9, False, "local", "acte"))[-1]
    sent = seen[0][-1]["content"]
    assert "Chiria este 400." in sent and "nimic" not in sent and "Cât e chiria?" in sent
    assert "contract.pdf, pag. 3" in history[-1]["content"] and api[-1]["content"] == "400 [1]"


def test_corrected_reply_becomes_training_example(lab):
    h = [{"role": "user", "content": "Capitala Australiei?"},
         {"role": "assistant", "content": "gând", "metadata": {"title": "Gândire"}},
         {"role": "assistant", "content": "Sydney" + sources.SOURCES + "[1] a"}]

    def edit(history, index, text, before):
        return list(chat.edit_message(history, [], "c1", "", 32, .3, .9, True, "local", "", True,
                                      SimpleNamespace(index=index, value=text, previous_value=before)))[-1]
    out = edit(h, 2, "Canberra", h[2]["content"])
    assert out[0][2]["content"] == "Canberra" and out[3][-1]["content"] == "Canberra" and "exemplu de antrenare" in out[2]
    line = json.loads(corrections.OUTPUT.read_text())
    assert [m["content"] for m in line["messages"]] == ["Capitala Australiei?", "Canberra"]
    assert corrections.load()[0]["old"] == "Sydney"
    edit(out[0], 2, "Canberra.", "Canberra")
    assert len(corrections.load()) == 1 and corrections.load()[0]["old"] == "Sydney"
    edit(out[0], 2, "Sydney", "Canberra.")  # revine la textul modelului
    assert not corrections.load() and not corrections.OUTPUT.exists()
    with pytest.raises(Exception):
        edit(h, 1, "alt gând", "gând")
    corrections.record("c", "q", "a", "b")
    session, key = {}, corrections.load()[0]["id"]
    corrections.remove([key], session)
    assert corrections.load()
    corrections.remove([key], session)
    assert not corrections.load()


def test_thinking_until_the_limit_is_explained(lab, monkeypatch):
    def stream(messages, maximum, temperature, top_p, info):
        info["reasoning"] = "mă gândesc"
        yield "", 9, .01
    monkeypatch.setattr(chat._engine, "stream_generate", stream)
    out = list(chat.chat_fn("?", [], [], None, "", 9, .3, .9, False))[-1]
    assert "limita de tokeni" in out[2]
