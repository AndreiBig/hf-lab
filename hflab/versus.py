"""Original vs. antrenat: ce a învățat modelul din exemplele tale și ce a păstrat din cunoștințele generale."""
import json
import re
from collections import Counter
from html import escape
from pathlib import Path

import gradio as gr

from . import engine as _engine, quality
from .core import CHAT_TASKS, MODEL, MODELS_DIR

LEARNED = 12  # câte exemple din antrenare se întreabă


def info(model):
    try:
        data = json.loads((MODELS_DIR / model / "HFLAB_LORA.json").read_text())
        base = Path(data["base"])
        return {**data, "base": str(base.relative_to(MODELS_DIR)) if base.is_dir() else None}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def choices():
    """Modelele antrenate aici și topite în model complet, al căror original încă există."""
    found = sorted(p.parent for p in MODELS_DIR.glob("*/HFLAB_LORA.json"))
    return [(f"{(data := info(d.name))['name']} · {_engine.short_name(data['base'])}", d.name)
            for d in found if (info(d.name) or {}).get("base")]


def examples(job, count=LEARNED):
    """Exemple luate uniform din datele antrenării: [(mesaje, răspunsul așteptat)]."""
    try:
        files = json.loads((Path(job) / "job.json").read_text()).get("data") or []
    except (OSError, ValueError):
        return []
    out = []
    for file in files:
        try:
            lines = Path(file).read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                messages = json.loads(line)["messages"]
                if messages[-1]["role"] == "assistant" and len(messages) > 1 and messages[-1]["content"].strip():
                    out.append((messages[:-1], messages[-1]["content"]))
            except (ValueError, KeyError, TypeError, IndexError, AttributeError):
                continue
    return out if len(out) <= count else [out[int(i * len(out) / count)] for i in range(count)]


def likeness(answer, expected):
    """Cât seamănă două răspunsuri, 0–1 (cuvinte comune, F1)."""
    a, b = (Counter(re.findall(r"\w+", (t or "").lower())) for t in (answer, expected))
    common = sum((a & b).values())
    return 2 * common / (sum(a.values()) + sum(b.values())) if common else 0.0


def _learned(tests):
    """Generator: câte exemple s-au întrebat; la final întoarce asemănarea medie (0–100)."""
    scores = []
    for messages, expected in tests:
        text = ""
        room = min(400, 60 + len(expected) // 2)  # cam o dată și jumătate cât răspunsul așteptat, la fel pentru ambele
        for text, _, _ in _engine.stream_generate(messages, room, 0.0, 1.0):
            pass
        scores.append(likeness(re.sub(r"<think>.*?</think>", "", text or "", flags=re.S), expected))
        yield len(scores)
    return round(100 * sum(scores) / len(scores)) if scores else None


def verdict(result):
    before, after = result["before"], result["after"]
    lost = round((before["general"] - after["general"]) * result["questions"] / 100)
    if before["learned"] is None or after["learned"] is None:
        learned = "Datele de antrenare nu mai există, deci nu am putut măsura ce a învățat."
    else:
        gain = after["learned"] - before["learned"]
        learned = ("A învățat din exemplele tale." if gain >= 10 else "Răspunde mai departe de exemplele tale decât originalul."
                   if gain <= -10 else "Nu se vede o schimbare clară pe exemplele tale.")
    kept = (f"A pierdut {lost} răspunsuri corecte la întrebările generale." if lost >= 2 else
            "Și-a păstrat cunoștințele generale." if lost > -2 else f"A câștigat {-lost} răspunsuri corecte la întrebările generale.")
    return f"{learned} {kept}"


def path(model):
    return MODELS_DIR / model / "HFLAB_CALITATE.json"


def card(model):
    if not model:
        return '<div class="scoreEmpty">Antrenează un model și apasă „Topește în model” în Antrenare; apoi îl poți compara aici cu originalul.</div>'
    try:
        result = json.loads(path(model).read_text())
        text = verdict(result)
    except (OSError, ValueError, KeyError, TypeError):
        return '<div class="scoreEmpty">Modelul acesta nu a fost încă comparat cu originalul.</div>'

    def line(title, key):
        a, b = result["before"][key], result["after"][key]
        if a is None or b is None:
            return ""
        bars = "".join(f'<span>{name}</span><div class="raceTrack"><div style="width:{value}%"></div></div><b>{value}%</b>'
                       for name, value in (("original", a), ("antrenat", b)))
        return f'<article class="versusCard"><strong>{title}</strong><div>{bars}</div></article>'
    return (f'<div class="scoreGrid">{line("Asemănare cu exemplele tale", "learned")}{line("Întrebări generale corecte", "general")}</div>'
            f'<p class="versusText">{escape(text)} <small>{escape(result.get("date", ""))}</small></p>')


def run(model, engine, ngl, nctx, threads, numa):
    """Generator: (cartonaș, scoruri, răspunsuri, mesaj)."""
    from . import doc_train
    data = info(model) if model else None
    why = doc_train.busy()
    if not data or not data["base"] or why:
        yield card(model), gr.skip(), gr.skip(), (f"⚠️ Așteaptă puțin: {why}." if why else "⚠️ Alege un model antrenat al cărui original există încă.")
        return
    tests, result, details = examples(data["job"]), {}, []
    for step, (side, name, title) in enumerate((("before", data["base"], "originalul"), ("after", model, "modelul antrenat")), 1):
        yield gr.skip(), gr.skip(), gr.skip(), f"⏳ ({step}/2) Încarc {title}…"
        answer = _engine.load_model(name, _engine.on_pick_local(name), "auto", ngl, threads, nctx, engine, numa,
                                    progress=lambda *a, **k: None)
        if MODEL["task"] not in CHAT_TASKS:
            yield card(model), gr.skip(), gr.skip(), f"❌ Nu am putut încărca {title}: {str(answer[0])[:200]}"
            return
        try:
            yield gr.skip(), gr.skip(), gr.skip(), f"⏳ ({step}/2) Întreb {title}: {len(quality.all_questions())} întrebări generale…"
            row, details = quality.run_quality_current()
            yield gr.skip(), quality.quality_rows(), details, f"⏳ ({step}/2) Întreb {title}: {len(tests)} exemple din antrenare…"
            learned, asked = None, _learned(tests)
            while True:
                try:
                    done = next(asked)
                except StopIteration as end:
                    learned = end.value
                    break
                yield gr.skip(), gr.skip(), gr.skip(), f"⏳ ({step}/2) Întreb {title}: exemplul {done} din {len(tests)}…"
            result[side] = {"general": int(row["scor"].rstrip("%")), "learned": learned}
            result["date"] = row["data"]
        except Exception as error:  # noqa: BLE001
            yield card(model), gr.skip(), gr.skip(), f"❌ Comparația s-a oprit la {title}: {str(error)[:200]}"
            return
        finally:
            _engine.unload_model()
    result["questions"] = len(quality.all_questions())
    path(model).write_text(json.dumps(result, ensure_ascii=False, indent=1))
    yield card(model), quality.quality_rows(), details, "✅ Gata. Rezultatul rămâne salvat lângă model."
