from hflab import hud, chat, downloads, dialog, lora


def test_island_reports_concurrent_tasks(monkeypatch):
    monkeypatch.setattr(chat, "generating", 1)
    monkeypatch.setitem(hud.MODEL, "name", "test")
    monkeypatch.setitem(dialog.RUN, "running", True)
    monkeypatch.setattr(lora, "running", lambda: True)
    monkeypatch.setattr(downloads, "DL", dict(status="running", done=15, total=60, repo="model"))
    rows = hud.activities()
    assert rows[0] == ("cauta", "Descărcare", "model", 25)
    assert [row[0] for row in rows] == ["cauta", "testare", "dialog", "antrenare"]
    downloads.DL["total"] = 0
    assert hud.activities()[0][-1] is None


def test_gpu_gauge_estimate(monkeypatch):
    monkeypatch.setattr(hud.local, "mem_totals", lambda: (8 * 1024**3, 32 * 1024**3))
    assert "58%" in hud.gpu_gauge(4 * 1024**3)
    assert "--pct:100%" in hud.gpu_gauge(12 * 1024**3)
    assert not hud.gpu_gauge(0)


def test_card_latency_offline_and_online(monkeypatch):
    from hflab import console
    monkeypatch.setattr(console.manager, "find", lambda k: False)
    monkeypatch.setattr(console.hf_apps, "server_models", lambda *a, **kw: None)
    item = ("Ollama", "http://localhost:11434")
    assert 'data-ms=""' in console._card(console._probe(item))
    monkeypatch.setattr(console.hf_apps, "server_models", lambda *a, **kw: [])
    times = iter([1.0, 1.025])
    monkeypatch.setattr(console, "perf_counter", lambda: next(times))
    assert 'data-ms="25.0"' in console._card(console._probe(item))
