"""Vocea: ce se citește, când se citește și instalarea la cerere (fără Piper și fără internet)."""
import hashlib
import wave
from types import SimpleNamespace

import pytest

from hflab import sources, voice


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "DIR", tmp_path)
    monkeypatch.setattr(voice, "ENV", tmp_path / "mediu")
    return tmp_path


def test_readable_text():
    text = ("## Titlu\n**Bună** ziua 🙂 [1]\n\n| a | b |\n|---|---|\n| 1 | 2 |\n- vezi [site](https://x.ro/a) la nume_fisier\n"
            "```python\nprint(1)\n```\n3.5 este *bine*" + sources.SOURCES + "[X](https://y.ro)")
    assert voice.readable(text) == ("Titlu.\nBună ziua.\na, b.\n1, 2.\nvezi site la nume_fisier.\nCodul este pe ecran.\n3.5 este bine.")
    long = voice.readable("Propoziție scurtă. " * 1000)
    assert len(long) < voice.LIMIT + 60 and long.endswith("este pe ecran.") and voice.readable("🙂 ---") == ""


def test_speak_reads_the_wav(lab, monkeypatch):
    seen = {}

    def run(command, **kwargs):
        seen["text"] = open(command[command.index("-i") + 1]).read()
        with wave.open(command[command.index("-f") + 1], "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050), w.writeframes(b"\1\0" * 50)
        return SimpleNamespace(returncode=0, stderr="")
    monkeypatch.setattr(voice.subprocess, "run", run)
    rate, data = voice.speak("**Da**")
    assert rate == 22050 and len(data) == 50 and seen["text"] == "Da."
    monkeypatch.setattr(voice.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stderr="x\nlipsă"))
    with pytest.raises(RuntimeError, match="lipsă"):
        voice.speak("Da")


def test_auto_reads_each_answer_once(monkeypatch):
    said = []
    monkeypatch.setattr(voice, "speak", lambda t: said.append(t) or (1, [0]))
    monkeypatch.setattr(voice, "ready", lambda: True)
    h = [{"role": "user", "content": "?"}, {"role": "assistant", "content": "unu"}]
    seen = voice.ui_auto(True, h, None)[-1]
    voice.ui_auto(True, h, seen)  # întrebarea următoare a eșuat: rămâne același răspuns
    voice.ui_auto(False, h, None)
    voice.ui_auto(True, [*h, {"role": "user", "content": "?"}, {"role": "assistant", "content": ""}], seen)
    assert said == ["unu"]
    voice.ui_listen(h)  # butonul îl repetă
    assert said == ["unu", "unu"]
    monkeypatch.setattr(voice, "ready", lambda: False)
    assert voice.ui_listen(h)[2]["visible"] is True and len(said) == 2


def test_install_checks_the_file(lab, monkeypatch):
    package = lab / "mediu" / "lib" / "python3.12" / "site-packages" / "piper" / "__init__.py"

    def run(command, label):
        package.parent.mkdir(parents=True, exist_ok=True)
        package.touch()
        (lab / "mediu" / "bin").mkdir(exist_ok=True)
        voice.python().touch()
        yield label

    class Reply:
        headers = {}
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: None
        raise_for_status = lambda self: None
        iter_bytes = lambda self, n: iter([b"voce"])
    monkeypatch.setattr(voice, "_run", run)
    monkeypatch.setattr(voice.httpx, "stream", lambda *a, **k: Reply())
    assert "nu este cel așteptat" in list(voice.install())[-1][0] and not voice.ready() and not list((lab / "voci").iterdir())
    monkeypatch.setattr(voice, "FILES", {voice.NAME: hashlib.sha256(b"voce").hexdigest()})
    assert list(voice.install())[-1][0].startswith("✅") and voice.ready() and not voice.LOCK.locked()
