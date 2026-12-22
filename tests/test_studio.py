"""Pagina Unsloth: pornire, stare, card, chat și oprire, cu un server fals; fără Unsloth, fără placă video."""
import subprocess
import sys
import time

import gradio as gr
import pytest

import app_manager as manager
from hflab import face_run, hud, interfaces, local, loading, lora, servers, studio, usage
from hflab.core import MODEL

NAME = "Qwen__Mic-Instruct"
CARD = ('<article data-missing="0"><div class="availability"><i></i>Instalat</div><div class="commands">'
        f'<button data-op="runmodel">{hud.glyph("play")} Testează</button><button data-op="measure">x</button></div></article>')


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(manager, "APPS_DIR", tmp_path)
    monkeypatch.setattr(manager, "SERVERS", {})
    monkeypatch.setattr(manager, "installed_version", lambda key: "1.0")
    monkeypatch.setattr(studio, "PROC", {"p": None})
    monkeypatch.setattr(studio, "SEEN", {"t": 0.0, "live": None, "ref": None, "name": None})
    monkeypatch.setattr(studio, "PORT", manager._free_port(range(18890, 18990)))
    monkeypatch.setattr(lora, "unsloth_python", lambda: "/usr/bin/python3")
    monkeypatch.setattr(lora, "unsloth_supported", lambda: (True, ""))
    monkeypatch.setattr(face_run, "obstacle", lambda key, model: "")
    monkeypatch.setattr(face_run, "ASK", {"key": None, "model": None, "text": "", "t": 0.0})
    monkeypatch.setattr(usage, "mark", lambda model: None)
    for key in ("kind", "name", "owned", "obj"):
        monkeypatch.setitem(MODEL, key, None)
    model = tmp_path / NAME
    model.mkdir()
    (model / "config.json").write_text('{"max_position_embeddings": 4096}')
    monkeypatch.setattr(local, "local_choices", lambda: [("mic", str(model))])
    monkeypatch.setattr(interfaces, "fits", lambda face, value: True)
    yield str(model)
    studio.halt()


SERVER = '''
import http.server, json, time
print("HFLAB pornire", flush=True); time.sleep(1.5)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        d = {"active_model": "ref:1"} if "status" in s.path else {"data": [{"id": "alt", "loaded": False}, {"id": "%s", "loaded": True}]}
        b = json.dumps(d).encode(); s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(*a): pass
h = http.server.HTTPServer(("127.0.0.1", %d), H); print("Model loaded: x", flush=True); h.serve_forever()
'''


def wait(mode, seconds=10):
    for _ in range(seconds * 10):
        studio.SEEN["t"] = 0
        if studio.state()[0] == mode:
            return
        time.sleep(.1)
    raise AssertionError((mode, studio.state(), studio._log()))


def test_script_prepares_once_and_stays_local(clean, monkeypatch):
    text = studio.script(clean)
    assert "pip install" in text and "--host 127.0.0.1" in text and "--no-cloudflare" in text and "--disable-tools" in text
    assert "--max-seq-length 4096" in text
    assert subprocess.run(["bash", "-n", "-c", text]).returncode == 0
    studio.python().parent.mkdir(parents=True)
    studio.python().touch()
    (studio.home() / "GATA").write_text("1.0\n")
    assert studio.ready() and "pip install" not in studio.script(clean)
    monkeypatch.setattr(manager, "installed_version", lambda key: "2.0")
    assert not studio.ready()  # după actualizarea Unsloth, pachetele se pun din nou


def test_loading_ready_chat_and_stop(clean, monkeypatch):
    import shlex
    code = SERVER % (NAME, studio.PORT)
    monkeypatch.setattr(studio, "script", lambda path: f"exec {shlex.quote(sys.executable)} -c {shlex.quote(code)}")
    monkeypatch.setattr(interfaces, "current", lambda: "unsloth")
    monkeypatch.setattr(hud, "cards", lambda: "carduri")
    assert "Confirmă: descarcă" in interfaces.unsloth_card(clean, CARD) and studio.bar() == ""
    assert face_run.start("unsloth", clean) == ""
    wait("loading")
    page = interfaces.unsloth_card(clean, CARD)
    assert "Se încarcă…" in page and 'data-op="unslothhalt"' in page and "runmodel" not in page
    assert 'data-op="unsloth"' in interfaces.unsloth_card("/alt/model", CARD)  # doar cardul modelului pornit se schimbă
    bar, seen, _, state = interfaces.follow_library("", "")
    assert "se încarcă…" in bar and interfaces.follow_library(seen, state) == (gr.skip(),) * 4
    assert "rulează deja" in face_run.start("unsloth", clean)
    wait("ready")
    page = interfaces.unsloth_card(clean, CARD)
    assert "Încărcat, răspunde" in page and 'data-op="unslothchat"' in page and studio.page() in page
    assert "Model încărcat în Unsloth: Mic-Instruct" in interfaces.library_bar()
    assert interfaces.state("unsloth") == (True, "Online · 1 model") and f"Unsloth: {NAME}" in loading.held()
    (studio.home() / "auth").mkdir()
    (studio.home() / "auth/.cli_api_key_hflab_1").write_text("cheie\n")
    seen = []
    monkeypatch.setattr(servers, "server_connect", lambda *a: (seen.append(a), ("ok", 1))[1])
    assert face_run.connect("unsloth") == ("ok", [1]) and seen == [(studio.url(), NAME, "cheie")]
    studio.PROC["p"], kept = None, studio.PROC["p"]  # ca după repornirea HF Lab: procesul e găsit din fișier
    assert studio.process().pid == kept.pid
    studio.PROC["p"] = kept
    assert face_run.stop("unsloth") == "" and studio.state() == ("off", "") and kept.poll() is not None


def test_failure_is_shown_without_the_key(clean, monkeypatch):
    monkeypatch.setattr(studio, "script", lambda path: 'echo "Error: nu încape"; echo "error API Key: secret"; exit 1')
    assert face_run.start("unsloth", clean) == ""
    wait("error")
    assert "nu încape" in studio.bar() and "secret" not in studio.bar()
    face_run.forget()
    assert studio.bar() == ""
    assert (studio.home() / "server.log").stat().st_mode & 0o077 == 0


def test_foreign_paths_and_unsupported_cards_are_refused(clean, monkeypatch):
    assert "nu poate porni" in face_run.start("unsloth", "/etc")
    monkeypatch.setattr(lora, "unsloth_supported", lambda: (False, ""))
    assert interfaces.unsloth_card(clean, CARD) == CARD
    assert "nu este suportată" in studio.launch(clean)
