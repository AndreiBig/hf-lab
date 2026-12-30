"""Recomandările vin doar din măsurători făcute aici, pentru modele care încă există."""
import json
import platform

import pytest

from hflab import advice, codetest, quality, ranking, tools


@pytest.fixture
def lab(tmp_path, monkeypatch):
    for module, name in ((codetest, "FILE"), (tools, "BENCH_FILE"), (quality, "QUALITY_FILE"), (ranking, "RESULT")):
        monkeypatch.setattr(module, name, tmp_path / f"{module.__name__}.json")
    monkeypatch.setattr(advice._local, "local_choices", lambda: [(n, f"{n}.gguf") for n in ("mare", "mic", "mediu")])
    monkeypatch.setattr(advice._local, "mem_totals", lambda: (8 * 2 ** 30, 0))

    def code(model, good, speed, pc=None):
        tasks = [{"level": 1, "key": "x", "good": int(i < good), "all": 1, "why": ""} for i in range(12)]
        with codetest.FILE.open("a") as f:
            f.write(json.dumps({"date": "", "pc": pc or platform.node(), "model": f"{model}.gguf", "speed": speed, "minutes": 1, "tasks": tasks}) + "\n")

    def bench(model, speed, **more):
        with tools.BENCH_FILE.open("a") as f:
            f.write(json.dumps({"model": model, "tok/s": speed, **more}) + "\n")
    return code, bench


def test_nothing_measured(lab):
    assert advice.view().count("Nemăsurat încă") == 3 and advice.value("cod") is None


def test_code_choice_mentions_the_faster_one(lab):
    code, _ = lab
    code("mare", 9, 6)
    code("mediu", 8, 22)
    code("sters", 12, 90)  # nu mai e instalat
    name, why = advice.pick("cod")
    assert name == "mare" and "9 din 12" in why and "mediu (8 din 12, 22 tok/s)" in why
    assert advice.value("cod") == "mare.gguf"


def test_fast_choice_needs_good_results(lab):
    code, bench = lab
    code("mic", 1, 180)
    code("mediu", 8, 22)
    bench("mic", 190, **{"VRAM GPU": "1.6 / 8 GB"})
    assert advice.pick("viteza")[0] == "mediu"
    bench("mare", 300, **{"VRAM GPU": "9 / 16 GB"})  # măsurat pe alt calculator
    bench("mare", 300, pc="alt-calculator")
    assert "viteza" not in advice.measured().get("mare", {})


def test_chat_choice_prefers_your_own_questions(lab, monkeypatch):
    monkeypatch.setattr(quality, "quality_rows", lambda: [["", "mic", "95%"], ["", "mediu", "80%"]])
    assert advice.pick("chat") == ("mic", "95% la testul de calitate.")
    monkeypatch.setattr(ranking, "table", lambda: [[1, "mediu", "8.5"], [2, "mic", "-"]])
    assert advice.pick("chat")[0] == "mediu" and "8.5 din 10" in advice.pick("chat")[1]
