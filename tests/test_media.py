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
        assert sheet.size == (144, 200)  # Keep the original 64x64 frames plus margins.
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


def test_empty_audio_reply_keeps_draft(monkeypatch):
    for k, v in dict(task="text-generation", kind="openai", audio=True).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    monkeypatch.setattr(chat, "prepare", lambda files, image: ([{"type": "input_audio"}], "audio"))
    monkeypatch.setattr(chat._engine, "stream_generate", lambda *args: iter([("", 1, 0.1)]))
    msg = {"text": "Transcrie", "files": ["mic.wav"]}
    history, draft, status, api, key = list(chat.chat_fn(msg, [], [], None, "", 100, .1, .9, False))[-1]
    assert draft == msg and "Ascultă înregistrarea" in status
    assert not history and not api and key is None


def test_whisper_is_speech_not_text(tmp_path):
    from hflab import local
    (tmp_path / "config.json").write_text('{"architectures":["WhisperForConditionalGeneration"]}')
    assert local.detect_task(tmp_path) == "automatic-speech-recognition"


def test_romanian_transcription(monkeypatch):
    from hflab import tools
    from unittest.mock import Mock
    pipe = Mock(return_value={"text": " Bună ziua! "})
    pipe.model.config.model_type = "whisper"
    pipe.model.generation_config.is_multilingual = True
    for key, value in dict(task="automatic-speech-recognition", kind="hf-pipe", obj=pipe).items():
        monkeypatch.setitem(tools.MODEL, key, value)
    result, _ = tools.run_generic("", "", None, "test.wav", "ro")
    assert result == {"text": "Bună ziua!"}
    options = pipe.call_args.kwargs["generate_kwargs"]
    assert options["language"] == "ro" and options["task"] == "transcribe"
    tools.run_generic("", "", None, "test.wav", "auto")
    assert "language" not in pipe.call_args.kwargs["generate_kwargs"]


def test_preprocess_recording(tmp_path, ffmpeg):
    path = tmp_path / "test.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 16000, 0, "NONE", ""))
        file.writeframes(bytes(32000) + b"\x00\x10\x00\x10\x00\xf0\x00\xf0"*4000 + bytes(32000))
    samples = media.speech_samples(path)
    assert 16000 < len(samples) < 48000
    assert 0 < abs(samples).max() < 1


def test_whisper_short_clip_beam_budget(monkeypatch):
    from hflab import tools
    from unittest.mock import Mock
    pipe = Mock(return_value={"text": "Bună ziua"}, device="cuda:0")
    pipe.model.config.model_type = "whisper"
    pipe.model.generation_config.is_multilingual = True
    for key, value in dict(task="automatic-speech-recognition", kind="hf-pipe", obj=pipe).items():
        monkeypatch.setitem(tools.MODEL, key, value)
    for width, seconds, beams in [(768, 5, 2), (512, 5, 3), (768, 31, 3)]:
        pipe.model.config.d_model = width
        monkeypatch.setattr(media, "speech_samples", lambda path: range(seconds * 16000))
        tools.run_generic("", "", None, "test.wav", "ro", True)
        assert pipe.call_args.kwargs["generate_kwargs"]["num_beams"] == beams


def test_closing_chat_stream_stops_worker():
    from types import SimpleNamespace
    import threading
    import torch
    from hflab import engine

    stopped = threading.Event()

    def generate(streamer, stopping_criteria, **kwargs):
        assert torch.is_inference_mode_enabled()
        streamer.on_finalized_text("first")
        for _ in range(500):
            if stopping_criteria[0]():
                stopped.set()
                break
            stopped.wait(.002)
        streamer.on_finalized_text("", stream_end=True)
        return torch.zeros((1, 2))

    model = SimpleNamespace(device="cpu", generate=generate)
    tok = SimpleNamespace(chat_template=True, pad_token_id=1,
                          apply_chat_template=lambda *a, **k: {"input_ids": torch.ones((1, 1))})
    stream = engine.stream_generate([], 128, 0, 1, model=dict(kind="hf-chat", tok=tok, obj=model))
    assert next(stream)[0] == "first"
    stream.close()
    assert stopped.is_set()
