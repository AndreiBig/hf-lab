"""Lucru în lot, clasament pe întrebările tale, coada de noapte."""
import csv
import json
import time
from datetime import datetime, timedelta

import pytest

from hflab import batch, engine, night, ranking, work

SET = ("m", 99, 4096, 4, False)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    for module, names in ((batch, {"DIR": "loturi"}), (ranking, {"QUESTIONS": "q.json", "RESULT": "r.json"}),
                          (night, {"STORE": "coada.json", "REPORTS": "rapoarte"})):
        for key, name in names.items():
            monkeypatch.setattr(module, key, tmp_path / name)
    monkeypatch.setattr(night, "_awake", lambda on: None)
    night.STOP.clear()
    monkeypatch.setattr(engine, "unload_model", lambda: None)
    for k, v in dict(task="text-generation", kind="openai", vision=False, ctx=8192, name="M", obj={"url": "", "model": "m"}).items():
        monkeypatch.setitem(work.MODEL, k, v)
    yield tmp_path
    assert work.NOW == {"who": "", "night": None}


def last(gen):
    return list(gen)[-1]


def test_batch_writes_table_and_continues(lab, monkeypatch):
    folder = lab / "texte"
    folder.mkdir()
    for n in "abc":
        (folder / f"{n}.txt").write_text(f"text {n}")
    (folder / ".ascuns.txt").write_text("nu")
    (folder / "poza.jpg").write_bytes(b"x")
    calls = []

    def ask(content, *a, **k):
        calls.append(content)
        if len(calls) == 2:
            batch.STOP.set()
        return '{"titlu": "=1+1", "rezumat": "ok"}', 5
    monkeypatch.setattr(work, "ask", ask)
    args = (str(folder), False, "Fă", "titlu, rezumat", "", False, SET)
    table, path, note = last(batch.run(*args))
    assert "Oprit" in note and [r[0] for r in table["data"]] == ["a.txt"]
    table, path, note = last(batch.run(*args))
    assert "2 făcute, 1 cu probleme" in note and "1 erau gata" in note
    rows = list(csv.reader(open(path, encoding="utf-8-sig")))
    assert rows[0] == ["fișier", "titlu", "rezumat", "stare"] and rows[1] == ["a.txt", "'=1+1", "ok", "ok"]
    assert "nu vede imagini" in next(r for r in rows if r[0] == "poza.jpg")[-1]
    before = len(calls)
    last(batch.run(*args))  # doar poza nereușită se reia
    assert len(calls) == before
    last(batch.run(*args[:5], True, SET))
    assert len(calls) == before + 3
    assert "Folderul nu există" in last(batch.run("/nu/exista", False, "x", "", "", False, SET))[-1]


def test_batch_reads_loose_answers():
    cols = batch.columns("titlu, titlu; cuvinte cheie, stare")
    assert cols == ["titlu", "cuvinte cheie"]
    assert batch.parse("Titlu: A\n**Cuvinte cheie:** b, c", cols) == ["A", "b, c"]
    assert batch.parse("altceva", cols) is None and batch.parse("altceva", ["răspuns"]) == ["altceva"]


def test_ranking_orders_and_keeps_your_grades(lab, monkeypatch):
    ranking.save_questions([["9*8?", "72"], ["Scrie frumos", ""], ["", ""], ["9*8?", "x"]])
    assert len(ranking.questions()) == 2
    ranking.keep_questions([["", ""]])  # pagină goală: întrebările salvate rămân
    assert len(ranking.questions()) == 2
    current = {}
    monkeypatch.setattr(work, "load", lambda name, s: current.update(m=name) or 2.0)

    def ask(content, *a, **k):
        if content.startswith("Notează"):
            return ("Nota: 9" if "bun" in content else "3"), 1
        return ("72 bun" if current["m"] == "A" else "71 slab"), 20 if current["m"] == "A" else 40
    monkeypatch.setattr(work, "ask", ask)
    board, replies, note = last(ranking.run(["B", "A"], "J", SET))
    assert [(r[1], r[2]) for r in board] == [("A", "9.5"), ("B", "1.5")] and "**A**" in note
    for r in replies:
        if r[1] == "B":
            r[3] = 10
    board, _, said, _ = ranking.save_grades(replies)
    assert board[0][1] == "B" and "2 note" in said
    assert ranking.by_key("București și Dunărea", "Bucuresti, Dunare") == 5 and ranking.by_key("Da!", "da|corect") == 10


def test_ranking_stop_keeps_the_old_result(lab, monkeypatch):
    ranking.RESULT.write_text(json.dumps({"models": {}, "answers": [], "date": "vechi"}))
    ranking.save_questions([["x y", ""]])
    monkeypatch.setattr(work, "load", lambda *a: 1.0)
    monkeypatch.setattr(work, "ask", lambda *a, **k: (ranking.STOP.set(), ("z", 1))[1])
    assert "Oprit" in last(ranking.run(["A"], "", SET))[-1]
    assert json.loads(ranking.RESULT.read_text())["date"] == "vechi"


def wait():
    night.RUN["thread"].join(20)
    assert not night.running()


def test_night_goes_on_after_a_failure_and_reports(lab, monkeypatch):
    order = []

    def execute(job):
        order.append(job["title"])
        assert work.in_night() and not work.blocked()
        if job["title"] == "rea":
            raise RuntimeError("nu merge")
        return "bine"
    monkeypatch.setattr(night, "execute", execute)
    for t in ("rea", "bună", "prima"):
        night.add("rank", t, {"t": t})
    assert "deja" in night.add("rank", "prima", {"t": "prima"})
    night.change("up", [night.load()["jobs"][2]["id"]], {})
    assert night.start().startswith("▶️")
    wait()
    assert order == ["prima", "rea", "bună"]
    assert [j["state"] for j in night.load()["jobs"]] == ["done", "fail", "done"]
    text = night.read_report(night.reports()[0][1])
    assert "2 din 3" in text and "nu merge" in text and night.read_report("/etc/passwd") == ""


def test_night_blocks_manual_loading(lab, monkeypatch):
    seen = {}

    def execute(job):
        seen["go"] = True
        while not night.STOP.wait(.02):
            pass
        raise InterruptedError
    monkeypatch.setattr(night, "execute", execute)
    night.add("rank", "a", {})
    night.add("rank", "b", {"alta": 1})
    night.start()
    while "go" not in seen:
        time.sleep(.01)
    assert "Coada de noapte" in engine.load_model("x.gguf", None, "auto", 0, 1, 1)[0]
    assert "Coada de noapte" in work.blocked()
    with pytest.raises(RuntimeError):
        work.claim("altceva")
    night.stop()
    wait()
    assert [j["state"] for j in night.load()["jobs"]] == ["stop", "wait"]


def test_night_schedule(lab, monkeypatch):
    started = []
    monkeypatch.setattr(night, "start", lambda: started.append(1) or "▶️ da")
    night.add("rank", "a", {})
    assert "pornește la" in night.schedule("23:30")
    at = datetime.fromisoformat(night.load()["at"])
    assert at > datetime.now() and not night.tick(at - timedelta(minutes=1)) and night.tick(at + timedelta(minutes=1)) and started
    assert not night.tick(at + timedelta(hours=9)) and not night.load()["at"]  # prea târziu: nu pornește ziua
    with pytest.raises(Exception):
        night.schedule("25:00")


def test_night_download_and_failed_benchmark(lab, monkeypatch):
    monkeypatch.setattr(night.tools, "run_compare", lambda *a, **k: iter([([], None, "❌ X: nu încape\n\n**Gata.**")]))
    with pytest.raises(RuntimeError, match="nu încape"):
        night.execute({"kind": "bench", "args": {"models": ["X"], "prompt": "", "tokens": 9, "runs": 1, "settings": list(SET)}})
    import threading
    done = threading.Thread(target=lambda: None)
    done.start()

    def start(repo, files, dest):
        night.downloads.DL.update(repo=repo, status="done", msg="✅ gata", thread=done)
        return "⏳ Pornit"
    monkeypatch.setattr(night.downloads, "start_download", start)
    monkeypatch.setitem(night.downloads.DL, "status", "idle")
    assert night.execute({"kind": "download", "args": {"repo": "a/b", "files": [], "dest": ""}}) == "✅ gata"


def test_interrupted_job_waits_again(lab, monkeypatch):
    night.add("rank", "a", {})
    night._update(night.load()["jobs"][0]["id"], state="run")
    monkeypatch.setitem(night.RUN, "timer", None)
    monkeypatch.setattr(night.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: None})())
    night.start_scheduler()
    assert night.load()["jobs"][0]["state"] == "wait"


def test_unload_frees_the_whole_card(monkeypatch):
    from types import SimpleNamespace
    calls = []
    fake = SimpleNamespace(_C=SimpleNamespace(_cuda_clearCublasWorkspaces=lambda: calls.append("cublas")),
                           cuda=SimpleNamespace(empty_cache=lambda: calls.append("golit")))
    monkeypatch.setattr(engine, "cuda_ok", lambda: True)
    monkeypatch.setattr(engine, "torch_mod", lambda: fake)
    monkeypatch.setitem(engine.MODEL, "owned", None)
    engine.unload_model()
    assert calls == ["cublas", "golit"]
