"""Pregătirea locală a atașamentelor pentru chat."""
import base64
import io
import wave
import json
import math
import mimetypes
from pathlib import Path
import subprocess
import tempfile

_FORMATS = "mov,matroska,webm,avi,ogg,wav,flac,mp3,aac,mpeg,mpegts,asf,aiff,amr"


def _run(program, path, *args):
    try:
        return subprocess.run([program, "-v", "error", "-protocol_whitelist", "file",
                               "-format_whitelist", _FORMATS, "-i", str(Path(path).resolve()), *args],
                              stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=30).stdout
    except FileNotFoundError:
        raise ValueError("Pentru audio și video ai nevoie de FFmpeg și ffprobe.") from None
    except subprocess.TimeoutExpired:
        raise ValueError("Procesarea a durat prea mult. Încearcă un fragment mai scurt.") from None
    except subprocess.CalledProcessError:
        raise ValueError("Fișierul nu poate fi decodat. Încearcă WAV, MP3 sau MP4.") from None


def prepare(files, image_uri):
    parts, labels = [], []
    for path in files:
        kind = (mimetypes.guess_type(path)[0] or "").split("/")[0]
        if kind == "image":
            urls = [image_uri(path)]
            labels.append("imagine")
        else:
            if kind not in ("audio", "video") or len(files) > 1:
                raise ValueError("Trimite un singur fișier audio sau video pe mesaj.")
            info = json.loads(_run("ffprobe", path, "-show_entries",
                                   "format=duration:stream=codec_type,duration", "-of", "json"))
            streams = info.get("streams", [])
            video = next((s for s in streams if s["codec_type"] == "video"), None)
            if kind == "audio" or video is None:
                if not any(s["codec_type"] == "audio" for s in streams):
                    raise ValueError("Fișierul nu conține sunet.")
                pcm = _run("ffmpeg", path, "-t", "61", "-vn", "-ac", "1", "-ar", "16000",
                           "-f", "s16le", "pipe:1")
                if len(pcm) > 60 * 32000:
                    raise ValueError("Alege o înregistrare de cel mult 60 de secunde.")
                if not pcm:
                    raise ValueError("Înregistrarea este goală.")
                if not pcm.strip(b"\x00"):
                    raise ValueError("Înregistrare fără semnal. Verifică microfonul selectat.")
                buf = io.BytesIO()
                with wave.open(buf, "wb") as stream:
                    stream.setparams((1, 2, 16000, 0, "NONE", ""))
                    stream.writeframes(pcm)
                parts.append({"type": "input_audio", "input_audio": {
                    "format": "wav", "data": base64.b64encode(buf.getvalue()).decode()}})
                labels.append("audio")
                continue
            duration = float(video.get("duration") or info.get("format", {}).get("duration") or 0)
            if not math.isfinite(duration) or not 0 < duration <= 60:
                raise ValueError("Alege un clip cu durată cunoscută de cel mult 60 de secunde.")
            with tempfile.TemporaryDirectory() as tmp:
                _run("ffmpeg", path, "-an", "-vf",
                     f"fps={4/duration}:round=up,scale=512:512:force_original_aspect_ratio=decrease",
                     "-frames:v", "4", str(Path(tmp) / "%02d.jpg"))
                from PIL import Image, ImageDraw
                frames = sorted(Path(tmp).glob("*.jpg"))
                if not frames:
                    raise ValueError("Nu am putut extrage cadre din clip.")
                with Image.open(frames[0]) as first:
                    w, h = first.size
                cols = min(2, len(frames))
                sheet = Image.new("RGB", ((w + 8) * cols, (h + 36) * ((len(frames) + 1) // 2)), "white")
                draw = ImageDraw.Draw(sheet)
                for i, frame in enumerate(frames):
                    x, y = (i % cols) * (w + 8) + 4, (i // cols) * (h + 36)
                    draw.text((x, y + 3), str(i + 1), fill="black", font_size=22)
                    with Image.open(frame) as im:
                        sheet.paste(im, (x, y + 30))
                target = Path(tmp) / "sheet.png"
                sheet.save(target)
                urls = [image_uri(target)]
            labels.append(f"video · {len(frames)} cadre în ordine · fără sunet")
        parts.extend({"type": "image_url", "image_url": {"url": url}} for url in urls)
    return parts, ", ".join(labels)


def speech_samples(path):
    """Mono la 16 kHz, cu margini scurte de liniște pentru dictare."""
    import numpy as np
    raw = _run("ffmpeg", path, "-vn", "-ac", "1", "-ar", "16000",
               "-af", "highpass=f=75,afftdn=nr=7:nf=-36:tn=1", "-f", "f32le", "pipe:1")
    samples = np.frombuffer(raw, dtype="<f4")
    if len(samples) < 4000 or np.max(np.abs(samples)) < .0005:
        raise ValueError("Semnal absent sau prea scurt. Alege microfonul integrat și vorbește din nou.")
    if len(samples) >= 16000:
        blocks = samples[:len(samples)//800*800].reshape(-1, 800)
        levels = np.sqrt(np.mean(blocks ** 2, axis=1))
        threshold = max(.001, min(np.percentile(levels, 15) * 2.5, .15 * levels.max()))
        active = np.flatnonzero(levels > threshold)
        if active.size:
            samples = samples[max(0, (active[0]-10)*800):(active[-1]+11)*800]
    return samples * min(6., .89 / float(np.max(np.abs(samples))))
