"""Cardurile de interfețe: pornire, oprire, chat, recomandări, versiuni și Open WebUI; fără servere reale."""
import types

import gradio as gr
import pytest

import app_manager as manager
import library
from hflab import chat, console, downloads, engine, face_run, face_setup, interfaces, local, servers, webui
from hflab.core import MODEL

GB = 2 ** 30


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    monkeypatch.setattr(console, "LAST", [])
    monkeypatch.setattr(manager, "SERVERS", {})
    monkeypatch.setattr(manager, "JOB", dict(manager.JOB, status="idle", app=None, action="", log=[]))
    monkeypatch.setattr(manager, "find", lambda key: "exe")
    monkeypatch.setattr(manager, "server_running", lambda key: False)
    monkeypatch.setattr(face_run, "TIP", {"t": 0.0, "gguf": None, "busy": False})
    monkeypatch.setattr(local, "mem_totals", lambda: (8 * GB, 31 * GB))
    monkeypatch.setattr(local, "local_choices", lambda: [
        ("mare · placă + RAM", "mare-Q4_K_M.gguf"), ("mic · încape pe placă", "mic-Q4_K_M.gguf")])
    monkeypatch.setattr(face_run, "obstacle", lambda key, model: "")  # memoria reală nu contează aici
    monkeypatch.setitem(chat.__dict__, "generating", 0)
    for key, value in dict(MODEL).items():
        monkeypatch.setitem(MODEL, key, None if key in ("kind", "name", "owned", "obj") else value)


def up(key, models):
    console.LAST[:] = [(key, key, "url", models, True, True, 1, 0)]


def test_model_choice_is_remembered_and_validated():
    choices = face_run.options("llama.cpp")
    assert face_run.chosen("llama.cpp", choices).endswith("mic-Q4_K_M.gguf")  # întâi ce încape pe placă
    face_run.choose("llama.cpp", "/etc/passwd")
    assert face_run.chosen("llama.cpp", choices).endswith("mic-Q4_K_M.gguf")
    face_run.choose("llama.cpp", choices[0][1])
    assert face_run.chosen("llama.cpp", choices).endswith("mare-Q4_K_M.gguf")
    assert face_run._model("llama.cpp", "/etc/passwd").endswith("mare-Q4_K_M.gguf")


@pytest.mark.parametrize("vram,ram,size", [(8, 31, "SQ-10"), (16, 256, "SQ-15"), (24, 64, "SQ-20"), (0, 64, None)])
def test_strata_recommendation(monkeypatch, vram, ram, size):
    monkeypatch.setattr(local, "mem_totals", lambda: (vram * GB, ram * GB))
    best = face_run.strata_best()
    assert best is None if size is None else best == f"strata::inkling-2-mini::{size}"
    assert best is None or best in {v for _, v in manager.strata_model_choices()}


def test_buttons_follow_server_state(monkeypatch):
    assert 'data-op="run"' in face_run.row("llama.cpp") and "<select" in face_run.row("llama.cpp")
    monkeypatch.setattr(interfaces, "strata_ready", lambda *a: False)
    assert "Confirmă: descarcă" in face_run.row("strata")
    monkeypatch.setattr(interfaces, "strata_ready", lambda *a: True)
    assert "data-ask" not in face_run.row("strata")
    assert "cere parola" in face_run.row("ollama")
    up("ollama", ["a:1b", "b:2b"])
    page = face_run.row("ollama")
    assert 'data-op="chat"' in page and 'data-op="halt"' not in page and "b:2b" in page
    up("strata", ["x"])
    page = face_run.row("strata")
    assert 'data-op="halt"' in page and "<select" not in page
    monkeypatch.setattr(manager, "find", lambda key: None)
    assert face_run.row("jan") == ""


def test_start_stop_and_chat(monkeypatch):
    calls = []
    monkeypatch.setattr(console, "act", lambda key, op, model: calls.append((key, op, model)) or "Pornire solicitată")
    assert face_run.start("llama.cpp", "alt") == "" and calls[0][2].endswith("mic-Q4_K_M.gguf")
    monkeypatch.setitem(chat.__dict__, "generating", 1)
    assert "se generează" in face_run.start("llama.cpp") and "se generează" in face_run.stop("strata")
    monkeypatch.setitem(chat.__dict__, "generating", 0)
    with pytest.raises(gr.Error):
        face_run.connect("strata")

    up("strata", ["x"])
    monkeypatch.setattr(servers, "server_connect", lambda url, model, key: (f"ok {model}", 1, 2))
    assert face_run.connect("strata", "altceva") == ("ok x", [1, 2])
    MODEL["owned"] = "strata"
    assert face_run.connect("strata") == ("", None)  # deja în chat: nu îl descărcăm din memorie

    MODEL.update(kind="openai", owned=None, obj={"url": manager.server_url("strata")})
    monkeypatch.setattr(manager, "stop", lambda key: "⏹️ oprit")
    monkeypatch.setattr(engine, "unload_model", lambda: MODEL.update(kind=None))
    assert face_run.stop("strata") == "" and MODEL["kind"] is None


def test_failed_server_is_shown(monkeypatch):
    monkeypatch.setattr(manager, "server_log", lambda key, lines: "x\n\x1b[31m<eroare>\x1b[0m\n")
    monkeypatch.setattr(face_run, "_answers", lambda key: False)
    manager.SERVERS["llama.cpp"] = types.SimpleNamespace(poll=lambda: None)
    assert "pornește…" in face_run.progress() and "&lt;eroare&gt;" in face_run.progress()
    monkeypatch.setattr(face_run, "_answers", lambda key: True)
    assert face_run.progress() == ""  # răspunde: bara dispare imediat
    manager.SERVERS["llama.cpp"] = types.SimpleNamespace(poll=lambda: 1)
    assert 'data-mode="error"' in face_run.progress()
    manager.SERVERS["llama.cpp"] = types.SimpleNamespace(poll=lambda: 0)
    assert face_run.progress() == ""


def test_server_check_runs_on_every_page():
    """Un temporizator pus într-un tab nedeschis nu pornește: verificarea serverelor stă în afara taburilor."""
    from hflab import ui
    timer = next(b for b in ui.build_ui().blocks.values() if isinstance(b, gr.Timer) and b.value == 5.0)
    assert not isinstance(timer.parent, gr.Tab)


def test_recommended_model_download(monkeypatch):
    assert face_run.tip("llama.cpp") is None  # până vine lista de pe Hugging Face
    face_run.TIP["gguf"] = {"repo": "org/Model-9B-GGUF", "file": "Model-9B-Q4_K_M.gguf", "size": 5e9}
    started = []
    monkeypatch.setattr(downloads, "start_download", lambda *a: started.append(a) or "⏳ Pornit")
    assert face_run.get_model("llama.cpp")[0]
    assert started == [("org/Model-9B-GGUF", ["Model-9B-Q4_K_M.gguf"], "")]
    assert face_run.get_model("ollama") == (False, "Pornește întâi Ollama.")
    up("ollama", ["hf.co/org/Model-9B-GGUF:Q4_K_M"])
    assert "îl ai deja" in face_run.tip_row("ollama")
    up("ollama", ["model:9b"])
    assert "îl ai deja" in face_run.tip_row("ollama") and not face_run.get_model("ollama")[0]
    assert 'data-op="see"' in face_run.tip_row("lmstudio")


def test_best_gguf_prefers_largest_that_fits(monkeypatch):
    from hflab import recommend
    def row(cat, repo, params, fit, pop):
        return [cat, repo, params, "", fit, pop, ""], repo
    monkeypatch.setattr(recommend, "recommend", lambda n: [
        row("Conversație", "o/mic", "1.2B", "🟢 încape pe placă", "9.000.000"),
        row("Conversație", "o/potrivit", "9.0B", "🟢 încape pe placă", "2.000"),
        row("Cod", "o/cod", "14.0B", "🟢 încape pe placă", "5.000"),
        row("Conversație", "o/mare", "30.0B", "🟡 placă + RAM", "7.000")])
    files = [types.SimpleNamespace(rfilename=n, size=5) for n in ("mmproj-Q4_K_M.gguf", "m-Q8_0.gguf", "m-Q4_K_M.gguf")]
    monkeypatch.setattr(face_run, "api", lambda: types.SimpleNamespace(
        model_info=lambda repo, files_metadata: types.SimpleNamespace(siblings=files)))
    assert face_run.best_gguf() == {"repo": "o/potrivit", "file": "m-Q4_K_M.gguf", "size": 5}


def test_new_versions_only_when_really_newer(monkeypatch):
    assert manager.newer("0.1.90", "0.1.89") and manager.newer("0.1.100", "0.1.99")
    assert not manager.newer("0.1.89", "0.1.90") and not manager.newer("v1.0", "1.0") and not manager.newer(None, "1")
    assert not manager.newer("b7050", "b7000", 100) and manager.newer("b7100", "b7000", 100)
    monkeypatch.setattr(manager, "LATEST", {"t": 9e12, "versions": {"strata": "0.1.90"}})
    monkeypatch.setattr(manager, "installed_version", lambda key: "0.1.89")
    assert face_setup.new_version("strata") == "0.1.90" and face_setup.new_version("vllm") is None


@pytest.fixture
def docker(monkeypatch, tmp_path):
    """Un Docker simulat: containere {nume: stare} și comenzile rulate."""
    boxes, calls = {}, []

    def docker_cmd(*args, timeout=60):
        calls.append(args)
        ok, out = True, "27"
        if args[0] == "container":
            ok, out = args[2] in boxes, boxes.get(args[2], "")
        elif args[0] == "rm":
            ok = boxes.pop(args[-1], None) is not None
        elif args[0] == "rename":
            boxes[args[2]] = boxes.pop(args[1])
        elif args[0] in ("start", "stop"):
            boxes[args[1]] = "running" if args[0] == "start" else "exited"
        elif args[0] == "run":
            boxes[manager.WEBUI_BOX] = "running"
        return types.SimpleNamespace(returncode=0 if ok else 1, stdout=out, stderr="")
    monkeypatch.setattr(manager, "_docker", docker_cmd)
    monkeypatch.setattr(manager, "run", lambda cmd, **k: docker_cmd(*cmd[1:]))
    monkeypatch.setattr(manager.shutil, "which", lambda name: name)
    monkeypatch.setattr(manager, "APPS_DIR", tmp_path)
    monkeypatch.setattr(manager.httpx, "get", lambda *a, **k: types.SimpleNamespace(
        raise_for_status=lambda: None, json=lambda: {"tag_name": "v1.2.3"}))
    monkeypatch.setattr(manager, "_webui_wait", lambda port: None)
    monkeypatch.setattr(webui, "instances", lambda refresh=False: [])
    monkeypatch.setattr(webui, "bridge_toggle", lambda on: None)
    return boxes, calls


def test_openwebui_install_is_local_only(docker):
    boxes, calls = docker
    manager._webui_install({})
    cmd = next(c for c in calls if c[0] == "run")
    assert cmd[cmd.index("-p") + 1].startswith("127.0.0.1:") and cmd[-1].endswith(":v1.2.3-slim")
    assert boxes == {manager.WEBUI_BOX: "running"}
    assert manager.installed_version("openwebui") == "v1.2.3"


def test_openwebui_failed_update_restores_old(docker, monkeypatch):
    boxes, calls = docker
    boxes[manager.WEBUI_BOX] = "running"
    manager.write_info("openwebui", version="v1.0.0", port=3005)

    def fail(port):
        assert port == 3005  # adresa rămâne aceeași la actualizare
        raise RuntimeError("nu a pornit")
    monkeypatch.setattr(manager, "_webui_wait", fail)
    with pytest.raises(RuntimeError):
        manager._webui_install({})
    assert boxes == {manager.WEBUI_BOX: "running"} and ("start", manager.WEBUI_BOX) in calls
    assert manager.installed_version("openwebui") == "v1.0.0"
    assert not any(c[0] == "volume" for c in calls)


def test_bridge_also_reaches_local_ollama(monkeypatch):
    import http.server
    import threading

    import httpx

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "6")
            self.end_headers()
            self.wfile.write(b"ollama")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    monkeypatch.setattr(webui, "docker_ip", lambda: "127.0.0.3")
    monkeypatch.setattr(webui, "LLAMA_PORT", manager._free_port(range(28080, 28180)))
    monkeypatch.setattr(webui, "_local_ollama", lambda: port)
    try:
        assert webui.bridge_start().startswith("🟢")
        assert httpx.get(f"http://127.0.0.3:{port}", timeout=3).text == "ollama"
    finally:
        webui.bridge_stop()
        srv.shutdown()


def test_library_shows_strata_loading_then_ready(monkeypatch):
    value = "strata::inkling-2-mini::SQ-10"
    monkeypatch.setattr(interfaces, "current", lambda: "strata")
    monkeypatch.setattr(interfaces, "strata_ready", lambda fam, size: size == "SQ-10")
    monkeypatch.setattr(manager, "server_log", lambda key, n=5: "Loading the model… 15 s")
    monkeypatch.setattr(face_run, "_answers", lambda key: False)

    def card():
        return next(c for c in interfaces.strata_cards() if f'data-model="{value}"' in c)
    assert 'data-op="strata"' in card() and interfaces.library_bar() == ""
    proc = types.SimpleNamespace(args=["strata", "launch", "--family", "inkling-2-mini", "--model", "SQ-10"], poll=lambda: None)
    manager.SERVERS["strata"] = proc
    assert interfaces.strata_starting() == value and "Se încarcă…" in card() and 'data-op="stratahalt"' in card()
    assert sum("Se încarcă…" in c for c in interfaces.strata_cards()) == 1
    bar, seen, deck, state = interfaces.follow_library("", "")
    assert "Loading the model" in bar and "Se încarcă…" in deck
    assert interfaces.follow_library(seen, state) == (gr.skip(),) * 4  # nimic nou: pagina nu se redesenează

    proc.poll = lambda: 0
    up("strata", ["inkling-2-mini-sq-10"])
    bar, _, deck, _ = interfaces.follow_library(seen, state)
    assert "Model încărcat în Strata: Inkling-2-Mini SQ-10" in bar and 'href="http://127.0.0.1:8180/"' in bar
    assert "Încărcat, răspunde" in card() and 'data-op="stratachat"' in card() and 'href="http://127.0.0.1:8180/"' in deck
