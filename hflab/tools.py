"""Task-uri generice, benchmark și informații de sistem."""
import json
import platform
import shutil
import time
import gradio as gr
import psutil

from hflab.core import *  # noqa: F401,F403
import hflab.engine as _engine
import hflab.gpu as _gpu
import hflab.search as _search
from .bench_view import board


# ----------------------------------------------------------------------------- task-uri generice
def run_generic(text, labels, image, audio, language="auto", clean_voice=False):
    if MODEL["kind"] != "hf-pipe":
        return None, "Încarcă întâi un model non-chat."
    task, pipe = MODEL["task"], MODEL["obj"]
    t0 = time.time()
    try:
        if task == "zero-shot-classification":
            out = pipe(text, candidate_labels=[l.strip() for l in (labels or "").split(",") if l.strip()])
        elif task == "sentence-similarity" or task == "feature-extraction":
            sentences = [s for s in text.split("\n") if s.strip()]
            emb = pipe(sentences)
            import numpy as np
            vecs = [np.mean(np.array(e[0]), axis=0) for e in emb]
            out = {"dimensiune_vector": len(vecs[0])}
            if len(vecs) > 1:
                a = vecs[0] / np.linalg.norm(vecs[0])
                out["similaritate_cosinus_cu_prima_frază"] = {
                    sentences[i]: round(float(a @ (v / np.linalg.norm(v))), 4) for i, v in enumerate(vecs[1:], 1)}
        elif GENERIC_TASKS.get(task) == "image":
            if image is None:
                return None, "Încarcă o imagine."
            out = pipe(image)
            if task == "object-detection":
                out = [{**o, "box": {k: int(v) for k, v in o["box"].items()}} for o in out]
        elif GENERIC_TASKS.get(task) == "audio":
            if audio is None:
                return None, "Încarcă / înregistrează audio."
            if task == "automatic-speech-recognition" and getattr(pipe.model.config, "model_type", "") == "whisper":
                options = {}
                if getattr(pipe.model.generation_config, "is_multilingual", False):
                    options = {"task": "transcribe", "num_beams": 3}
                    if language == "ro":
                        options["language"] = "ro"
                if clean_voice:
                    from .media import speech_samples
                    audio = speech_samples(audio)
                    # Limit the smaller beam search to short Romanian clips on Whisper Small CUDA.
                    if (options.get("language") == "ro" and len(audio) <= 30 * 16000
                            and getattr(pipe.model.config, "d_model", None) == 768
                            and str(getattr(pipe, "device", "")).startswith("cuda")):
                        options["num_beams"] = 2
                with torch_mod().inference_mode():
                    out = pipe(audio, generate_kwargs=options, return_timestamps=True)
                out = {"text": out["text"].strip()}
            else:
                out = pipe(audio)
        else:
            out = pipe(text)
        return json.loads(json.dumps(out, default=str)), f"⏱️ {time.time() - t0:.2f}s · {MODEL['device']}"
    except Exception as e:
        return None, f"❌ {friendly_error(e)}"


# ----------------------------------------------------------------------------- benchmark
BENCH_PROMPT = "Explică în 5 paragrafe cum funcționează un procesor, pentru un student la informatică."


BENCH_HEADERS = ["data", "model", "motor / device", "disc", "încărcare (s)", "rulări", "tokeni",
                 "primul token (s)", "tok/s", "VRAM GPU", "RAM proces"]
BENCH_FILE = BASE / "benchmark_results.jsonl"


def bench_records():
    """Rezultatele așa cum au fost salvate (cu numele calculatorului, la cele noi)."""
    out = []
    if BENCH_FILE.exists():
        for line in BENCH_FILE.read_text().splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
    return out


def bench_load():
    return [[d.get(h, "") for h in BENCH_HEADERS] for d in bench_records()]


def gpu_used():
    row = _gpu.query("memory.used,memory.total")
    values = [_gpu.number(x) for x in row[0]] if row else []
    if len(values) == 2 and None not in values:
        return f"{values[0] / 1024:.1f} / {values[1] / 1024:.0f} GB"
    try:
        free, total = torch_mod().cuda.mem_get_info()
        return f"{(total - free) / _search.GB:.1f} / {total / _search.GB:.0f} GB"
    except Exception:
        return "-"


def bench_one(prompt, max_new, runs, load_s=None):
    for result in _measure(prompt, max_new, runs, load_s):
        if isinstance(result, dict):
            return result, _summary(result)


def _summary(result):
    return (f"**{result['model']}** · {result['tok/s']:.1f} tok/s · "
            f"primul token {result['primul token (s)']:.2f} s")


def _measure(prompt, max_new, runs, load_s=None):
    """Emite estimări pe parcurs și scrie doar media testului complet."""
    msgs = [{"role": "user", "content": prompt or BENCH_PROMPT}]
    results = []
    for index in range(int(runs)):
        phase = f"Rulare {index+1} / {int(runs)}"
        yield MODEL["name"], None, None, phase
        t0 = time.perf_counter()
        n, ttft, last = None, None, 0
        for _, n, ttft in _engine.stream_generate(msgs, max_new, 0.0, 1.0):
            elapsed = time.perf_counter() - t0
            if elapsed - last >= .5 and ttft is not None:
                last = elapsed
                rate = n / (elapsed - ttft) if n and elapsed - ttft > .25 else None
                yield MODEL["name"], rate, ttft, phase
        if not n or ttft is None:
            raise ValueError("Modelul nu a generat tokeni măsurabili.")
        duration = time.perf_counter() - t0
        if n < 2 or duration <= ttft:
            raise ValueError("Răspuns prea scurt pentru măsurarea vitezei. Încearcă un prompt mai amplu.")
        results.append((n, ttft, duration))
        yield MODEL["name"], n / max(duration - ttft, 1e-6), ttft, phase
    toks = sum(r[0] for r in results) / len(results)
    ttft = sum(r[1] for r in results) / len(results)
    tps = sum(r[0] / max(r[2] - r[1], 1e-6) for r in results) / len(results)
    path = MODEL.get("path") or ""
    d = dict(zip(BENCH_HEADERS, [time.strftime("%Y-%m-%d %H:%M"), MODEL["name"], MODEL["device"],
                                 ("💽 HDD" if _engine.on_slow_disk(path) else "SSD") if path else "server",
                                 round(load_s, 1) if load_s else "", int(runs), round(toks), round(ttft, 2),
                                 round(tps, 1), gpu_used(), human(psutil.Process().memory_info().rss)]))
    d["pc"] = platform.node()
    with open(BENCH_FILE, "a") as f:
        f.write(json.dumps(d, ensure_ascii=False) + "\n")
    from . import usage
    usage.note_speed(tps, toks)
    yield d


def _live_frames(prompt, max_new, runs, rows, load_s=None):
    for item in _measure(prompt, max_new, runs, load_s):
        if isinstance(item, dict):
            return _summary(item)
        yield gr.skip(), board(rows, item), f"{item[3]} · {item[0]}"


def benchmark_live(prompt, max_new, runs):
    rows = bench_load()
    if MODEL["task"] not in CHAT_TASKS:
        yield rows, board(rows), "Încarcă un model de text în Testare / Chat AI."
        return
    try:
        msg = yield from _live_frames(prompt, max_new, runs, rows)
    except Exception as exc:
        msg = friendly_error(exc)
    rows = bench_load()
    yield rows, board(rows), msg


def bench_chart(rows):
    """Ultimul rezultat pentru fiecare model → grafic tok/s."""
    import pandas as pd
    last = {}
    for r in rows:
        last[r[1]] = r
    df = pd.DataFrame([{"model": k[:40], "viteza": float(v[8] or 0)} for k, v in last.items()])
    return df if len(df) else pd.DataFrame({"model": [], "viteza": []})


def chart_ylim(rows):
    df = bench_chart(rows)
    top = float(df["viteza"].max()) if len(df) else 10.0
    return [0, round(top * 1.2 + 1)]


def chart_update(rows):
    return gr.update(value=bench_chart(rows), y_lim=chart_ylim(rows))


def run_benchmark(prompt, max_new, runs):
    if MODEL["task"] not in CHAT_TASKS:
        rows = bench_load()
        return rows, chart_update(rows), "Încarcă un model text-generation sau GGUF în tab-ul Testare."
    try:
        _, msg = bench_one(prompt, max_new, runs)
    except Exception as e:
        msg = f"❌ {friendly_error(e)}"
    rows = bench_load()
    return rows, chart_update(rows), msg


def run_compare(models, prompt, max_new, runs, engine, ngl, nctx, threads, numa, progress=gr.Progress()):
    """Încarcă pe rând fiecare model bifat, îl măsoară (inclusiv timpul de încărcare) și îl descarcă."""
    models = list(models or [])
    if not models:
        rows = bench_load()
        yield rows, board(rows), "Bifează cel puțin un model."
        return
    log = []
    for i, name in enumerate(models):
        label = _engine.short_name(name)
        rows = bench_load()
        yield rows, board(rows), "\n\n".join(log + [f"⏳ ({i + 1}/{len(models)}) încarc **{label}**…"])
        t0 = time.time()
        res = _engine.load_model(name, _engine.on_pick_local(name), "auto", ngl, threads, nctx, engine, numa,
                         progress=lambda *a, **k: None)
        if not MODEL["kind"] or MODEL["task"] not in CHAT_TASKS:
            log.append(f"❌ {label}: {res[0][:300]}")
            _engine.unload_model()
            continue
        load_s = time.time() - t0
        rows = bench_load()
        yield rows, board(rows), "\n\n".join(log + [f"⏱️ ({i + 1}/{len(models)}) măsor **{label}**…"])
        try:
            msg = yield from _live_frames(prompt, max_new, runs, rows, load_s)
            log.append(f"✅ {msg} · încărcare {load_s:.0f}s")
        except Exception as e:
            log.append(f"❌ {label}: {friendly_error(e)}")
        finally:
            _engine.unload_model()
    rows = bench_load()
    yield rows, board(rows), "\n\n".join(log + ["**Gata.** Rezultatele sunt salvate și rămân după repornire."])


def bench_clear():
    if BENCH_FILE.exists():
        BENCH_FILE.unlink()
    return [], board([]), "Istoric benchmark șters."


def export_bench():
    p = BASE / "benchmark_results.csv"
    import csv
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(BENCH_HEADERS)
        w.writerows(bench_load())
    return str(p)


# ----------------------------------------------------------------------------- sistem
def system_info():
    lines = ["| | |", "|---|---|"]
    cpu_names, sockets = set(), set()
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu_names.add(line.split(":", 1)[1].strip())
            if line.startswith("physical id"):
                sockets.add(line.split(":", 1)[1].strip())
    except Exception:
        cpu_names.add(platform.processor())
    vm = psutil.virtual_memory()
    lines += [
        f"| Sistem | {platform.system()} {platform.release()} · Python {platform.python_version()} |",
        f"| CPU | {', '.join(cpu_names)} |",
        f"| Socket-uri / nuclee / thread-uri | {max(len(sockets), 1)} / {psutil.cpu_count(logical=False)} / {psutil.cpu_count()} |",
        f"| RAM | {human(vm.total)} total · {human(vm.available)} disponibil |",
        f"| Disc (folder modele) | {human(shutil.disk_usage(MODELS_DIR).free)} liber |",
    ]
    try:
        torch = torch_mod()
        lines.append(f"| PyTorch | {torch.__version__} · CUDA {torch.version.cuda or '— (build CPU)'} |")
        if torch.cuda.is_available():
            for i in range(torch.cuda.device_count()):
                free, total = torch.cuda.mem_get_info(i)
                cc = ".".join(map(str, torch.cuda.get_device_capability(i)))
                lines.append(f"| GPU {i} | {torch.cuda.get_device_name(i)} · {human(total)} VRAM "
                             f"({human(free)} liber) · compute {cc} |")
        else:
            lines.append("| GPU | niciun GPU CUDA detectat — se rulează pe CPU |")
    except Exception as e:
        lines.append(f"| PyTorch | lipsă ({e}) |")
    lines.append(f"| llama.cpp (GGUF) | {'instalat' if llama_cpp_available() else 'neinstalat'}"
                 f"{' · cu offload GPU' if llama_gpu_offload() else (' · doar CPU' if llama_cpp_available() else '')} |")
    lines.append(f"| Model încărcat | {MODEL['name'] or '—'} {('· ' + MODEL['device']) if MODEL['device'] else ''} |")
    tips = ["\n**Sfaturi:**",
            "- Pe CPU (ex. Xeon dual pe T7910), modelele **GGUF Q4_K_M** sunt de departe cele mai rapide. "
            "Setează thread-urile ≈ numărul de nuclee fizice.",
            "- Regulă aproximativă: model 7B ≈ 4–5 GB în Q4, ≈ 15 GB în fp16.",
            "- Dacă un model nu încape în VRAM, Transformers îl împarte automat între GPU și RAM (mai lent)."]
    return "\n".join(lines + tips)
