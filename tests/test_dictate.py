"""Dictarea: alegerea modelului Whisper, textul adăugat în mesaj, mesajele când ceva lipsește."""
import base64
from types import SimpleNamespace

from hflab import dictate


def whisper(folder, name):
    d = folder / name
    d.mkdir()
    for f in ("config.json", "preprocessor_config.json", "model.safetensors"):
        (d / f).write_text("{}")
    return d


def test_best_downloaded_model(tmp_path, monkeypatch):
    monkeypatch.setattr(dictate, "MODELS_DIR", tmp_path)
    assert dictate.model() is None
    whisper(tmp_path, "openai__whisper-base")
    small = whisper(tmp_path, "openai__whisper-small")
    whisper(tmp_path, "openai__whisper-small.en")
    assert dictate.model() == small
    turbo = whisper(tmp_path, "openai__whisper-large-v3-turbo")
    assert dictate.model() == turbo
    (turbo / "model.safetensors.part").write_text("")  # încă se descarcă
    assert dictate.model() == small


def test_text_is_added_after_what_you_wrote():
    assert dictate.add_text({"text": "Salut, ", "files": [{"path": "/a.png"}]}, "ce faci?") == {"text": "Salut, ce faci?", "files": ["/a.png"]}
    assert dictate.add_text(None, "Bună")["text"] == "Bună"


def test_whisper_inventions_are_removed():
    assert dictate.tidy(" Vă mulțumim pentru vizionare! ") == ""
    assert dictate.tidy("bine, bine, bine, bine, bine, bine, gata") == "bine, gata"
    assert dictate.tidy("Vreau o listă de cumpărături.") == "Vreau o listă de cumpărături."


def test_page_messages(tmp_path, monkeypatch):
    sound = SimpleNamespace(audio=base64.b64encode(b"sunet").decode())
    monkeypatch.setattr(dictate, "model", lambda: None)
    assert dictate.ui_dictate({}, sound)[2]["visible"] is True
    monkeypatch.setattr(dictate, "model", lambda: tmp_path)
    assert "goală" in dictate.ui_dictate({}, SimpleNamespace(audio=""))[1]
    assert "⚠️" in dictate.ui_dictate({}, SimpleNamespace(audio="@@@"))[1]
    seen = []
    monkeypatch.setattr(dictate, "transcribe", lambda path: (seen.append(path), "text dictat")[1])
    assert dictate.ui_dictate({"text": "", "files": []}, sound)[0]["text"] == "text dictat"
    assert not seen[0].exists()  # înregistrarea nu rămâne pe disc
