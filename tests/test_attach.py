"""Documente trimise direct în chat: textul ajunge la model, întreg sau pe părți, și rămâne valabil la întrebările următoare."""
import os
import time

import pytest

from hflab import attach, chat


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path / "chats")
    monkeypatch.setattr(chat, "LAST", {})
    for k, v in dict(task="text-generation", kind="openai", owned="llama.cpp", vision=False, ctx=8192, name="m",
                     obj={"url": "http://127.0.0.1:8080/v1", "model": "m"}).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    asked = []

    def stream(messages, max_new, temperature, top_p, info=None, model=None):
        asked.append(messages)
        info["finish"] = "stop"
        yield "răspuns", 5, .1
    monkeypatch.setattr(chat._engine, "stream_generate", stream)
    return asked


def send(text, files=(), old=([], [], None)):
    return list(chat.chat_fn({"text": text, "files": [str(f) for f in files]}, old[0], old[1], old[2], "S", 512, .3, .9, False))[-1]


def test_short_document_goes_whole_and_stays(model, tmp_path):
    paper = tmp_path / "contract.txt"
    paper.write_text("Chiria este 450 de euro.\n\nTermenul este 5 martie.")
    out = send("Cât e chiria?", [paper])
    assert "450 de euro" in model[-1][-1]["content"] and model[-1][-1]["content"].endswith("Cât e chiria?")
    assert "contract.txt (întreg)" in out[2] and "450" not in str(out[3])  # textul nu se adună în istoric
    paper.unlink()  # originalul poate dispărea; copia conversației rămâne
    send("Și termenul?", old=(out[0], out[3], out[4]))
    assert "5 martie" in model[-1][-1]["content"]
    history, api, *_ = chat.sidebar_open(out[4])
    send("Repetă", old=(history, api, out[4]))
    assert "5 martie" in model[-1][-1]["content"]


def test_document_without_a_question(model, tmp_path):
    paper = tmp_path / "a.md"
    paper.write_text("# Titlu")
    assert "Rezumă documentul" in send("", [paper])[0][-2]["content"]


def test_long_document_sends_the_matching_parts(model, tmp_path):
    paper = tmp_path / "lung.txt"
    filler = "\n\n".join(f"Paragraful {i} vorbește despre grădină, flori și vreme, fără nimic important aici." for i in range(3000))
    paper.write_text(filler[:120000] + "\n\nGaranția pompei este de 36 de luni.\n\n" + filler[120000:])
    out = send("Câte luni are garanția pompelor?", [paper])
    content = model[-1][-1]["content"]
    assert "36 de luni" in content and "prea lung pentru context" in out[2]
    assert chat.est_tokens(model[-1]) < 8192 - 512
    chunks = [(None, f"bucata {i} " + "x" * 90) for i in range(100)]
    spread = attach.pick(chunks, "rezumă", 2000)  # fără cuvinte comune: din tot documentul
    assert spread[0] == 0 and spread[-1] > 80 and len(spread) > 8


def test_bad_documents_explain_themselves(model, tmp_path):
    empty, broken = tmp_path / "gol.txt", tmp_path / "stricat.pdf"
    empty.write_text(" ")
    broken.write_bytes(b"nu e pdf")
    out = send("Ce scrie?", [empty])
    assert "nu are text" in out[2] and not out[0] and out[1]["files"]
    assert "Nu pot citi stricat.pdf" in send("Ce scrie?", [broken])[2] and not model


def test_unused_copies_are_removed_with_the_chat(model, tmp_path):
    paper = tmp_path / "b.txt"
    paper.write_text("conținut")
    out = send("?", [paper])
    copy = next(attach.folder().iterdir())
    os.utime(copy, (time.time() - 2 * 86400,) * 2)
    attach.clean()
    assert copy.exists()
    chat.chat_delete(out[4])
    assert not copy.exists() and paper.exists()
