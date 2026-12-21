"""Verificări locale, fără lansarea serviciilor instalate."""
from types import SimpleNamespace
import gradio as gr
import pytest
from hflab import console as ops


def test_node_monitor_and_escape(monkeypatch):
    monkeypatch.setattr(ops.manager, "find", lambda k: k == "llama.cpp")
    monkeypatch.setattr(ops.manager, "server_running", lambda k: k == "llama.cpp")
    monkeypatch.setattr(ops.hf_apps, "server_models", lambda url, timeout:
                        ["<unsafe>"] if url == ops.manager.server_url("ollama") else None)
    cards, rows, dashboard = ops.monitor()
    assert len(rows) == cards.count('class="nodeCard"') == len(ops.hf_apps.SERVER_PRESETS)
    assert f'1 / {len(ops.hf_apps.SERVER_PRESETS)} API-uri online' in cards and 'Proces activ' in cards
    assert '&lt;unsafe&gt;' in cards and '<unsafe>' not in cards
    assert dashboard.count('data-up="1"') == 1
    assert dashboard.count('class="dock"') == len(ops.hf_apps.SERVER_PRESETS)
    assert 'data-key="ollama" data-up="1"' in dashboard and "Online · 1 model" in dashboard
    assert "<unsafe>" not in dashboard


def test_control_only_routes_allowed_actions(monkeypatch, tmp_path):
    model = tmp_path / "model.gguf"
    model.touch()
    monkeypatch.setattr(ops.manager, "find", lambda k: True)
    monkeypatch.setattr(ops.hf_apps, "server_models", lambda *a, **k: None)
    calls = []
    monkeypatch.setattr(ops.servers, "mgr_action", lambda *args: calls.append(args) or "ok")
    evt = SimpleNamespace(op="start", key="llama.cpp")
    assert "Configurare" in ops.control({}, evt)
    assert not calls
    saved, _ = ops.save_config("llama.cpp", "http://127.0.0.1:8080/v1", str(model), {})
    assert ops.control(saved, evt) == "ok"
    assert calls == [("start", ["llama.cpp"], str(model), False)]
    with pytest.raises(gr.Error):
        ops.control(saved, SimpleNamespace(op="uninstall", key="llama.cpp"))
    with pytest.raises(gr.Error):
        ops.control(saved, SimpleNamespace(op="start", key="docker-model-runner"))
    with pytest.raises(gr.Error):
        ops.save_config("Ollama", "http://user:pass@localhost/v1", None, {})


def test_server_holograms_are_distinct():
    keys = [ops.manager.LABEL_TO_KEY[label] for label in ops.hf_apps.SERVER_PRESETS]
    assert len({ops._hologram(key)[1] for key in keys}) == len(keys)
