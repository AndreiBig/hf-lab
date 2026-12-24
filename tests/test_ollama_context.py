"""Memoria conversației în modelele Ollama: se schimbă doar num_ctx și doar unde nu a hotărât altcineva."""
import types

import httpx
import pytest

import library
from hflab import ollama, prefs


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    models = {"a:9b": dict(ctx=None, top=262144, caps=["completion"]), "aurora:latest": dict(ctx=8192, top=262144, caps=["completion"]),
              "mic:1b": dict(ctx=None, top=8192, caps=["completion"]), "bge-m3:latest": dict(ctx=None, top=8192, caps=["embedding"])}
    sent, down, refuse = [], [False], set()

    def answer(body, code=200):
        return httpx.Response(code, json=body, request=httpx.Request("POST", "http://x"))

    def get(url, **k):
        if down[0]:
            raise httpx.ConnectError("oprit")
        return answer({"models": [{"name": n} for n in models]})

    def post(url, json, **k):
        m = models[json["model"]]
        if url.endswith("/api/show"):
            params = "temperature 1" + (f"\nnum_ctx                        {m['ctx']}" if m["ctx"] else "")
            return answer({"parameters": params, "capabilities": m["caps"], "model_info": {"x.context_length": m["top"]}})
        sent.append(json)
        if json["model"] in refuse:
            return answer({"error": "nu"}, 500)
        m["ctx"] = json["parameters"]["num_ctx"]
        return answer({"status": "success"})
    monkeypatch.setattr(ollama.httpx, "get", get)
    monkeypatch.setattr(ollama.httpx, "post", post)
    return types.SimpleNamespace(models=models, sent=sent, down=down, refuse=refuse)


def test_nothing_changes_until_chosen(server):
    assert ollama.set_context() == "" and not server.sent
    assert ollama.set_context(123) == "" and not server.sent


def test_only_num_ctx_and_only_where_free(server):
    text = ollama.set_context(16384)
    assert text.startswith("✅") and "`a:9b` 16.384" in text and "8.192 (setat separat" in text and "bge" not in text
    assert server.sent == [
        {"model": "a:9b", "from": "a:9b", "parameters": {"num_ctx": 16384}, "stream": False},
        {"model": "mic:1b", "from": "mic:1b", "parameters": {"num_ctx": 8192}, "stream": False}]  # maximul modelului
    server.sent.clear()
    ollama.set_context(16384)
    assert not server.sent  # nimic de făcut a doua oară
    ollama.set_context(4096)
    assert {n: m["ctx"] for n, m in server.models.items()} == {
        "a:9b": 4096, "aurora:latest": 8192, "mic:1b": 4096, "bge-m3:latest": None}


def test_new_models_and_foreign_changes(server):
    ollama.set_context(16384)
    server.models["nou:4b"] = dict(ctx=None, top=32768, caps=["completion"])
    server.models["a:9b"]["ctx"] = 2048  # schimbat de utilizator în altă parte
    ollama.set_context()
    assert server.models["nou:4b"]["ctx"] == 16384 and server.models["a:9b"]["ctx"] == 2048


def test_ollama_down_or_refusing(server):
    server.refuse.add("a:9b")
    assert "a:9b" in ollama.set_context(16384) and "a:9b" not in prefs.get("ollama_ctx_by")
    server.down[0] = True
    assert ollama.set_context(8192).startswith("⚠️") and prefs.get("ollama_ctx") == 16384
    assert "nu răspunde" in ollama.context_status()
