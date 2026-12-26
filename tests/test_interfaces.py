"""Interfețe, bara de încărcare și golirea memoriei; fără servere sau modele reale."""
import json

import gradio as gr
import pytest

import library
from hflab import chat, compare, console, dialog, engine, hud, interfaces, loading, lora, ollama, status
from hflab.core import MODEL


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    monkeypatch.setattr(loading, "STATE", dict(loading.STATE, state="idle", error="", took=None))
    monkeypatch.setattr(console, "LAST", [])
    for key, value in dict(MODEL).items():
        monkeypatch.setitem(MODEL, key, None if key in ("kind", "name", "owned") else value)


@pytest.fixture
def models(monkeypatch, tmp_path):
    chat_dir = tmp_path / "org__chat"
    chat_dir.mkdir()
    (chat_dir / "config.json").write_text(json.dumps({"architectures": ["Qwen2ForCausalLM"]}))
    (chat_dir / "tokenizer_config.json").write_text(json.dumps({"chat_template": "x"}))
    (chat_dir / "model.safetensors").touch()
    bert = tmp_path / "org__bert"
    bert.mkdir()
    (bert / "config.json").write_text(json.dumps({"architectures": ["BertForSequenceClassification"]}))
    (bert / "model.safetensors").touch()
    names = ["org__chat", "org__bert", "one-Q4_K_M.gguf", "big-Q4_K_M-00001-of-00002.gguf"]
    for name in names[2:]:
        (tmp_path / name).touch()
    for module in (interfaces, hud):
        monkeypatch.setattr(module, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(hud.local, "local_choices", lambda: [(n, n) for n in names])
    return names


def test_compatibility_per_interface(models):
    def able(key):
        return [m for m in models if interfaces.fits(key, m)]
    assert able("") == models
    assert able("llama.cpp") == able("openwebui") == models[2:]
    assert able("ollama") == [models[2]]
    assert able("vllm") == able("unsloth") == [models[0]]
    assert able("docker-model-runner") == [models[0], *models[2:]]
    assert able("strata") == []


def test_library_follows_the_chosen_interface(models):
    assert "faceFilter" not in hud.cards()
    interfaces.pick("ollama")
    page = hud.cards()
    assert page.count('class="unit ') == 1 and "Arată toate" in page
    interfaces.pick("strata")
    page = hud.cards()
    assert page.count('data-op="strata"') == len(interfaces.manager.STRATA_MODELS)
    interfaces.pick("")
    assert hud.cards().count('class="unit ') == len(models)
    with pytest.raises(gr.Error):
        interfaces.pick("necunoscut")


def test_every_server_has_an_interface(models):
    keys = {console.manager.LABEL_TO_KEY[label] for label in console.hf_apps.SERVER_PRESETS}
    assert keys <= set(interfaces.FACES)
    assert interfaces.search_filters("unsloth") == ("", "safetensors", "text-generation")
    assert interfaces.search_filters("jan", "unsloth") == ("jan", "", "(oricare)")


def test_loading_bar_states(monkeypatch):
    assert 'data-mode="idle"' in loading.html()

    def inner(*args):
        args[-1](0.4, desc="Încarc <x>")
        page = loading.html()
        assert 'data-mode="loading"' in page and "&lt;x&gt;" in page and 'aria-valuenow="40"' in page
        assert hud.activities()[0][:2] == ("testare", "Încărcare model")
        MODEL.update(kind="gguf", name="m", device="cpu")
        return ("✅",)
    monkeypatch.setattr(engine, "_load_model", inner)
    engine.load_model("m", "text-generation", "cpu", 0, 1, 0, progress=None)
    assert 'data-mode="ready"' in loading.html() and "Gata în" in loading.html()

    def broken(*args):
        MODEL["kind"] = None
        return ("❌ memorie insuficientă",)
    monkeypatch.setattr(engine, "_load_model", broken)
    engine.load_model("m", "text-generation", "cpu", 0, 1, 0, progress=None)
    assert 'data-mode="error"' in loading.html() and "memorie insuficientă" in loading.html()


def test_loading_never_claims_full_before_ready():
    loading.begin("m", 1)
    loading.STATE["t0"] -= 500
    assert loading.percent() == 95


def test_free_all(monkeypatch):
    held = [("a:1b", 1), ("b:2b", 1)]
    stopped = []
    monkeypatch.setattr(ollama, "loaded", lambda: list(held))
    monkeypatch.setattr(ollama, "unload", lambda names: held.clear())
    monkeypatch.setattr(compare, "CMP", {"A": None, "B": None})
    monkeypatch.setattr(dialog, "PART", {"A": None, "B": None})
    monkeypatch.setattr(lora, "running", lambda: False)
    monkeypatch.setattr(loading.app_manager, "find", lambda key: "strata")
    monkeypatch.setattr(loading.app_manager, "server_running", lambda key: key == "strata")  # nu ce rulează pe calculator
    monkeypatch.setattr(loading.app_manager, "stop", lambda key: stopped.append(key) or "⏹️ Strata oprit.")
    monkeypatch.setattr(console.hf_apps, "server_models", lambda *a, **k: ["x"])
    monkeypatch.setitem(chat.__dict__, "generating", 1)
    MODEL.update(kind="gguf", name="m")
    assert loading.free_all().startswith("⚠️") and held and MODEL["kind"]
    monkeypatch.setitem(chat.__dict__, "generating", 0)
    text = loading.free_all()
    assert text.startswith("✅") and all(n in text for n in ("m", "a:1b", "b:2b", "Strata"))
    assert not MODEL["kind"] and stopped == ["strata"] and status._OLLAMA["t"] == 0


@pytest.fixture
def setup(monkeypatch):
    from hflab import face_setup
    manager = face_setup.manager
    calls = []
    monkeypatch.setattr(manager, "JOB", dict(manager.JOB, status="idle", app=None, action="", log=[], progress=None))
    monkeypatch.setitem(lora.INSTALL, "proc", None)
    monkeypatch.setattr(face_setup, "_ENDED", {})
    monkeypatch.setattr(manager, "find", lambda key: None)
    monkeypatch.setattr(manager, "install", lambda key: calls.append(("install", key)) or "⏳")
    monkeypatch.setattr(manager, "update", lambda key: calls.append(("update", key)) or "⏳")
    monkeypatch.setattr(lora, "unsloth_python", lambda: None)
    monkeypatch.setattr(lora, "unsloth_supported", lambda: (True, "ok"))
    monkeypatch.setattr(lora, "running", lambda: False)
    monkeypatch.setattr(lora, "unsloth_install", lambda: calls.append(("install", "unsloth")))
    monkeypatch.setattr(interfaces, "strata_online", lambda: None)
    return face_setup, calls


def test_install_from_card(setup, monkeypatch):
    face_setup, calls = setup
    for key in ("strata", "unsloth"):
        assert "Instalează" in face_setup.button(key) and face_setup.install(key) == ""
    assert calls == [("install", "strata"), ("install", "unsloth")]
    monkeypatch.setattr(face_setup.webui, "current_url", lambda: "http://127.0.0.1:3002")
    assert face_setup.button("openwebui") == ""  # există deja unul, pornit altfel
    monkeypatch.setattr(face_setup.webui, "current_url", lambda: None)
    assert "Instalează" in face_setup.button("openwebui") and face_setup.button("") == ""
    with pytest.raises(gr.Error):
        face_setup.install("necunoscut")

    monkeypatch.setattr(face_setup.manager, "find", lambda key: "exe")
    monkeypatch.setattr(face_setup.manager, "update_available", lambda key: None)
    assert face_setup.button("strata") == ""  # la zi: niciun buton
    monkeypatch.setattr(face_setup.manager, "update_available", lambda key: "9.9")
    assert "Actualizează la 9.9" in face_setup.button("strata") and face_setup.button("vllm") == ""
    assert face_setup.install("strata") == "" and calls[-1] == ("update", "strata")
    monkeypatch.setattr(interfaces, "strata_online", lambda: "model")
    assert "rulează acum" in face_setup.install("strata") and len(calls) == 3


def test_unsloth_refused_on_old_cards(setup, monkeypatch):
    face_setup, calls = setup
    monkeypatch.setattr(lora, "unsloth_supported", lambda: (False, "placă veche"))
    for key in face_setup.NEW_GPU:
        assert "Nu am instalat" in face_setup.install(key) and not calls
        assert "data-op" not in face_setup.button(key)


def test_install_progress_and_cancel(setup, monkeypatch, tmp_path):
    import subprocess
    face_setup, _ = setup
    assert face_setup.progress() == ""
    face_setup.manager.JOB.update(status="running", app="strata", action="Instalare", progress=40, log=["<rând>"])
    page = face_setup.progress()
    assert "40%" in page and "&lt;rând&gt;" in page and 'data-op="cancel"' in page
    assert interfaces.state("strata") == (False, "Se instalează…")
    face_setup.manager.JOB.update(status="done")
    assert "Instalat" in face_setup.progress()
    monkeypatch.setattr(face_setup, "SHOW_DONE", -1)
    assert face_setup.progress() == ""

    monkeypatch.setattr(lora, "unsloth_dir", lambda: tmp_path)
    proc = subprocess.Popen(["sleep", "30"], start_new_session=True)
    monkeypatch.setitem(lora.INSTALL, "proc", proc)
    assert face_setup.busy("unsloth")
    face_setup.cancel("unsloth")
    proc.wait(5)
    assert "Anulat." in face_setup.progress()
