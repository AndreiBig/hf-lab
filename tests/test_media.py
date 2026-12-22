import base64
import io
import shutil
import subprocess
import wave

import pytest

from hflab import chat, media


@pytest.fixture
def ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg absent")


def test_audio_for_chat(tmp_path, ffmpeg):
    path = tmp_path / "voice.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((2, 2, 8000, 0, "NONE", ""))
        file.writeframes(b"\x00\x10" * 16000)
    parts, label = media.prepare([path], chat.image_data_uri)
    assert label == "audio" and parts[0]["type"] == "input_audio"
    with wave.open(io.BytesIO(base64.b64decode(parts[0]["input_audio"]["data"]))) as decoded:
        assert decoded.getframerate() == 16000 and decoded.getnchannels() == 1
        assert len(decoded.readframes(16000)) == 32000


def test_ordered_frames(tmp_path, ffmpeg):
    path = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:d=1",
                    "-f", "lavfi", "-i", "color=blue:s=64x64:d=1", "-filter_complex",
                    "concat=n=2:v=1:a=0", "-c:v", "mpeg4", str(path)], check=True)
    parts, label = media.prepare([path], chat.image_data_uri)
    urls = [part["image_url"]["url"] for part in parts]
    from PIL import Image
    assert len(urls) == 1 and "4 cadre în ordine · fără sunet" in label
    with Image.open(io.BytesIO(base64.b64decode(urls[0].split(",")[1]))) as sheet:
        for x in (sheet.width // 4, sheet.width * 3 // 4):
            assert sheet.getpixel((x, sheet.height // 4))[0] > 220
            assert sheet.getpixel((x, sheet.height * 3 // 4))[2] > 220


def test_invalid_clip_preserves_message(tmp_path, monkeypatch, ffmpeg):
    path = tmp_path / "invalid.mp4"
    path.write_bytes(b"not video")
    for k, v in dict(task="text-generation", kind="openai", vision=True).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    msg = {"text": "Test", "files": [str(path)]}
    result = list(chat.chat_fn(msg, [], [], None, "", 10, .5, .9))
    assert len(result) == 1 and result[0][1] == msg and "invalid" in result[0][2]


def test_media_export_labels(monkeypatch, tmp_path):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    history = [{"role": "user", "content": {"path": filename}} for filename in ("test.wav", "test.mp4")]
    chat.chat_export("media", history, "")
    exported = (tmp_path / "media.md").read_text()
    assert "Audio · `test.wav`" in exported and "Video · `test.mp4`" in exported


def test_audio_unsupported_or_rejected(monkeypatch):
    for k, v in dict(task="text-generation", kind="openai", owned="llama.cpp", audio=False).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    monkeypatch.setattr(chat, "prepare", lambda files, image: ([{"type": "input_audio"}], "audio"))
    msg = {"text": "Test", "files": ["test.wav"]}

    def send():
        return list(chat.chat_fn(msg, [], [], None, "", 10, .5, .9, False))[-1]

    assert "suport audio" in send()[2]
    monkeypatch.setitem(chat.MODEL, "audio", True)

    def rejected(*args):
        raise RuntimeError("Server 503")

    monkeypatch.setattr(chat._engine, "stream_generate", rejected)
    h, draft, status, api, key = send()
    assert "503" in status and draft == msg and not h and not api and key is None


def test_silent_physical_input(tmp_path, ffmpeg):
    path = tmp_path / "silent.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        file.writeframes(bytes(32000))
    with pytest.raises(ValueError, match="fără semnal"):
        media.prepare([path], chat.image_data_uri)


def test_audio_only_webm(tmp_path, ffmpeg):
    path = tmp_path / "mic.webm"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                    "-c:a", "libopus", str(path)], check=True)
    parts, label = media.prepare([path], chat.image_data_uri)
    assert label == "audio" and parts[0]["input_audio"]["format"] == "wav"


def test_api_declared_inputs(monkeypatch):
    from hflab import servers
    model = {"id": "test", "architecture": {"input_modalities": ["text", "image"]}}
    def lookup(url, timeout):
        return servers.httpx.Response(200, json={"data": [model]}, request=servers.httpx.Request("GET", url))
    monkeypatch.setattr(servers.httpx, "get", lookup)
    assert servers.input_modalities("http://localhost/v1", "test") == {"audio": False, "vision": True}
    assert servers.input_modalities("http://localhost/v1", "unknown") == {}
