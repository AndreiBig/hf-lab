from hflab import tools
from hflab.bench_view import board, quality_board


def test_board_latest_ranking_and_escape():
    rows = [["", name, "", "", "", 1, 16, .2, speed] for name, speed in
            [("test", 90), ("<fast>", 60), ("test", 30)]]
    markup = board(rows)
    assert '60.0<small>tok/s' in markup and '-50.0%' in markup
    assert '<fast>' not in markup and '&lt;fast&gt;' in markup
    assert 'Niciun rezultat' in board([])
    assert '80%' in quality_board([["", "x", "50%"], ["", "x", "80%"]])
    assert '50%' not in quality_board([["", "x", "50%"], ["", "x", "80%"]])


def test_live_results_only_persist_completed_tests(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "BENCH_FILE", tmp_path / "test.jsonl")
    monkeypatch.setattr(tools, "MODEL", dict(name="test", task="text-generation", device="cpu"))
    monkeypatch.setattr(tools, "gpu_used", lambda: "-")
    monkeypatch.setattr(tools._engine, "stream_generate", lambda *args: iter([("text", 20, 0)]))
    clock = iter([0, 1, 1, 2, 3, 3])
    from types import SimpleNamespace
    monkeypatch.setattr(tools, "time", SimpleNamespace(perf_counter=lambda: next(clock), strftime=lambda _: "today"))
    frames = tools.benchmark_live("", 32, 2)
    assert 'Rulare 1 / 2' in next(frames)[1]
    assert not tools.BENCH_FILE.exists()
    result = list(frames)
    assert any("Rulare 2 / 2" in chart for _, chart, _ in result)
    assert len(tools.bench_load()) == 1
    assert result[-1][0][0][8] == 20
    assert 'data-running="0"' in result[-1][1]
