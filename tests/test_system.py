"""Pornire automată, actualizarea HF Lab, reglajul automat și mutarea pe alt calculator; fără rețea, servere sau GPU."""
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

import app_manager as manager
import library
from hflab import autostart, backup, downloads, engine, face_run, loading, lora, prefs, tune, updates
from hflab.core import BASE

GB = 2 ** 30


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    monkeypatch.setattr(manager, "APPS_DIR", tmp_path / "apps")
    (tmp_path / "apps").mkdir()
    monkeypatch.setattr(manager, "JOB", dict(manager.JOB, status="idle"))
    monkeypatch.setattr(downloads, "DL", dict(downloads.DL, status="idle"))
    monkeypatch.setattr(lora, "running", lambda: False)
    monkeypatch.setattr(updates, "INFO", {"t": 0.0, "new": [], "error": "", "sha": ""})


# ----------------------------------------------------------------------------- pornire automată
def test_autostart_unit_and_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "conf"))
    monkeypatch.setenv("HFLAB_PORT", "7999")
    monkeypatch.setattr(autostart, "BASE", tmp_path / "Dell 100% T7910")
    calls, on = [], [False]

    def ctl(*args):
        calls.append(args)
        if args[0] in ("enable", "disable"):
            on[0] = args[0] == "enable"
        return subprocess.CompletedProcess(args, 0, "enabled\n" if args[0] == "is-enabled" and on[0] else "", "")
    monkeypatch.setattr(autostart, "_ctl", ctl)
    assert "pornește singur" in autostart.switch(True) and autostart.enabled()
    text = autostart.unit_path().read_text()
    assert f'ExecStart="{tmp_path}/Dell 100%% T7910/start.sh"' in text and 'Environment="HFLAB_PORT=7999"' in text
    assert "doar manual" in autostart.switch(False) and not autostart.enabled()
    assert not any(a[0] in ("start", "stop", "restart") for a in calls)  # aplicația deschisă nu e atinsă
    monkeypatch.setattr(autostart, "BASE", tmp_path / "alt")
    assert "alt folder" in autostart.switch(False)


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="fără systemd")
def test_autostart_unit_is_valid(tmp_path, monkeypatch):
    folder = tmp_path / "Dell T7910"
    folder.mkdir()
    (folder / "start.sh").write_text("#!/bin/sh\n")
    (folder / "start.sh").chmod(0o755)
    monkeypatch.setattr(autostart, "BASE", folder)
    unit = tmp_path / "hflab.service"
    unit.write_text(autostart.unit_text())
    r = subprocess.run(["systemd-analyze", "--user", "verify", str(unit)], capture_output=True, text=True)
    assert "hflab.service" not in r.stderr, r.stderr


# ----------------------------------------------------------------------------- actualizare
APP = '''import http.server, os
http.server.HTTPServer(("127.0.0.1", int(os.environ["HFLAB_PORT"])), http.server.SimpleHTTPRequestHandler).serve_forever()
'''


def sh(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "init.defaultBranch=main", *args],
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un „GitHub” local și copia instalată din el."""
    src, here = tmp_path / "github", tmp_path / "Dell T7910"
    src.mkdir()
    sh(src, "init", "-q")
    (src / "app.py").write_text(APP)
    (src / "requirements.txt").write_text("x\n")
    (src / ".gitignore").write_text("date.json\n")
    shutil.copy(BASE / "start.sh", src / "start.sh")
    sh(src, "add", "-A")
    sh(src, "commit", "-qm", "prima")
    sh(tmp_path, "clone", "-q", str(src), str(here))
    (here / "date.json").write_text("ale mele")
    monkeypatch.setattr(updates, "BASE", here)
    monkeypatch.setattr(face_run, "_busy", lambda: "")

    def publish(title, **files):
        for name, body in files.items():
            (src / name.replace("_", ".")).write_text(body)
        sh(src, "commit", "-qam", title)
    return here, publish


def test_update_then_go_back(repo):
    here, publish = repo
    assert list(updates.update())[-1].endswith("Este cea mai nouă.")
    publish("a doua", app_py=APP + "# nou\n")
    old = updates.git("rev-parse", "HEAD")
    updates.check()
    assert "a doua" in updates.status()
    assert list(updates.update())[-1].startswith("✅")
    assert (here / "app.py").read_text().endswith("# nou\n") and (here / "date.json").read_text() == "ale mele"
    assert (here / ".git/hflab-revenire").read_text() == old == updates.previous()
    assert updates.git("worktree", "list").count("\n") == 0  # copia de probă a dispărut
    assert updates.go_back().startswith("✅") and updates.git("rev-parse", "HEAD") == old
    assert (here / "date.json").read_text() == "ale mele" and updates.previous() is None


def test_broken_version_is_never_installed(repo):
    here, publish = repo
    publish("stricată", app_py="raise SystemExit('nu merge')\n")
    old = updates.git("rev-parse", "HEAD")
    last = list(updates.update())[-1]
    assert last.startswith("❌") and "nu merge" in last
    assert updates.git("rev-parse", "HEAD") == old and not (here / ".git/hflab-revenire").exists()
    assert not updates.LOCK.locked()


def test_libraries_come_back_when_update_fails(repo, monkeypatch):
    _, publish = repo
    publish("biblioteci", app_py="raise SystemExit(1)\n", requirements_txt="y\n")
    calls = []

    def pip(*args):
        calls.append((args[0], open(args[2]).read() if args[0] == "install" else ""))
        return subprocess.CompletedProcess(args, 0, "x==1\n", "")
    monkeypatch.setattr(updates, "_pip", pip)
    assert list(updates.update())[-1].startswith("❌")
    assert calls == [("freeze", ""), ("install", "y\n"), ("install", "x==1\n")]


def test_update_refuses_own_changes(repo):
    here, publish = repo
    publish("a doua", app_py=APP + "# nou\n")
    (here / "app.py").write_text("al meu")
    assert "modificări proprii" in list(updates.update())[-1] and (here / "app.py").read_text() == "al meu"
    sh(here, "commit", "-qam", "al meu")
    assert "commituri proprii" in list(updates.update())[-1] and (here / "app.py").read_text() == "al meu"


def test_start_script_returns_after_failed_start(repo):
    here, publish = repo
    (here / ".venv/bin").mkdir(parents=True)
    fake = here / ".venv/bin/python"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    publish("a doua", app_py=APP + "# nou\n")
    old = updates.git("rev-parse", "HEAD")
    assert list(updates.update())[-1].startswith("✅")
    new = updates.git("rev-parse", "HEAD")
    subprocess.run([here / "start.sh"], capture_output=True)
    assert updates.git("rev-parse", "HEAD") == new  # prima încercare
    out = subprocess.run([here / "start.sh"], capture_output=True, text=True).stdout
    assert "revin" in out and updates.git("rev-parse", "HEAD") == old
    assert not list((here / ".git").glob("hflab-revenire*"))


def test_good_start_clears_the_marker(repo):
    here, _ = repo
    for name in ("hflab-revenire", "hflab-revenire-incercat"):
        (here / ".git" / name).write_text("x")
    port = updates._port()
    p = subprocess.Popen([sys.executable, "app.py"], cwd=here, env=dict(os.environ, HFLAB_PORT=str(port)),
                         stderr=subprocess.DEVNULL)
    try:
        updates.confirm_start(port, 20)
        for _ in range(100):
            if not list((here / ".git").glob("hflab-revenire*")):
                break
            time.sleep(.1)
        assert not list((here / ".git").glob("hflab-revenire*"))
    finally:
        p.kill()
        p.wait()


# ----------------------------------------------------------------------------- reglaj
@pytest.fixture
def machine(monkeypatch):
    monkeypatch.setattr(tune.psutil, "cpu_count", lambda logical=True: 28 if logical else 14)
    monkeypatch.setattr(manager, "numa_nodes", lambda: 2)
    monkeypatch.setattr(engine, "gguf_meta", lambda p: {"general.architecture": "q", "q.context_length": 32768})
    monkeypatch.setattr(engine, "pick_draft", lambda p, c: (None, ""))


def finish(gen):
    rows = []
    while True:
        try:
            rows.append(next(gen))
        except StopIteration as end:
            return rows, end.value


def test_search_on_gpu_takes_largest_fast_context(machine, monkeypatch):
    monkeypatch.setattr(engine, "placement", lambda p: ("gpu", "", False))
    rows, (best, speed, base) = finish(tune.search("m", lambda c: None if c["nctx"] > 16384 else (50.0, 900.0)))
    assert best["nctx"] == 16384 and best["ngl"] == 99 and (speed, base) == (50.0, 50.0)
    assert [c["nctx"] for c, _ in rows] == [8192, 8192, 16384, 32768]


def test_search_split_model_tries_threads_and_numa(machine, monkeypatch):
    monkeypatch.setattr(engine, "placement", lambda p: ("moe", "", True))

    def measure(c):
        return 10 + (4 if c["threads"] == 28 else 0) + (3 if not c["numa"] else 0) - (5 if c["nctx"] > 8192 else 0), 100
    _, (best, speed, base) = finish(tune.search("m", measure))
    assert best["threads"] == 28 and best["numa"] is False and best["nctx"] == 8192 and best["ngl"] == -1
    assert speed == 17 and base == 10
    assert finish(tune.search("m", lambda c: None))[1] == (None, 0, 0)


def test_tune_saves_and_applies_only_here(machine, monkeypatch, tmp_path):
    from hflab import local
    model = str(tmp_path / "m-Q4_K_M.gguf")
    monkeypatch.setattr(local, "local_choices", lambda: [("m", model)])
    monkeypatch.setattr(manager, "find", lambda key: "exe")
    monkeypatch.setattr(face_run, "_busy", lambda: "")
    monkeypatch.setattr(loading, "free_all", lambda: "✅")
    monkeypatch.setattr(tune.time, "sleep", lambda s: None)
    monkeypatch.setattr(engine, "placement", lambda p: ("gpu", "", False))
    monkeypatch.setattr(tune, "_run", lambda path, c, load: (40.0, 800.0))
    out = list(tune.tune(model))
    assert out[-1].startswith("✅") and prefs.get("profile") == "tuned" and not tune.LOCK.locked()
    assert tune.settings(model)["nctx"] == 32768 and "40 tok/s" in tune.status(model)
    assert tune.card_options(model)["ngl"] == 99
    monkeypatch.setattr(prefs, "machine", lambda: "Dell")
    assert tune.settings(model) is None and tune.card_options(model)["ngl"] == -1

    monkeypatch.setattr(tune, "_run", lambda *a: (_ for _ in ()).throw(InterruptedError()))
    assert "oprit" in list(tune.tune(model))[-1] and not tune.LOCK.locked()
    assert "GGUF" in list(tune.tune("/etc/passwd"))[-1]


def test_loading_uses_tuned_values_and_restores_the_rest(monkeypatch):
    from hflab import usage
    seen = {}
    prefs.put("profile", "tuned")
    monkeypatch.setattr(tune, "settings", lambda m: dict(nctx=16384, ngl=99, kv="q8_0", draft="auto", threads=7, numa=False))
    monkeypatch.setattr(engine, "unload_model", lambda: None)
    monkeypatch.setattr(usage, "mark", lambda m: None)
    monkeypatch.setattr(engine, "llama_props", lambda: {})
    monkeypatch.setitem(engine.SPEED, "kv", "f16")
    monkeypatch.setitem(engine.SPEED, "draft", "")

    def start(path, ngl, nctx, threads, numa, progress):
        seen.update(ngl=ngl, nctx=nctx, threads=threads, kv=engine.SPEED["kv"], draft=engine.SPEED["draft"])
        return "http://x/v1", "m", None
    monkeypatch.setattr(engine, "start_llama_server", start)
    for k in list(engine.MODEL):
        monkeypatch.setitem(engine.MODEL, k, engine.MODEL[k])
    text = engine._load_model("m.gguf", "text-generation", "auto", -1, 4, 0, engine.ENGINES[0], True, None)[0]
    assert seen == dict(ngl=99, nctx=16384, threads=7, kv="q8_0", draft="auto") and "reglat automat" in text
    assert engine.SPEED["kv"] == "f16" and engine.SPEED["draft"] == ""


# ----------------------------------------------------------------------------- mutare
def test_import_from_another_machine(monkeypatch, tmp_path):
    base, models = tmp_path / "app", tmp_path / "app/models"
    monkeypatch.setattr(backup, "BASE", base)
    monkeypatch.setattr(backup, "EXPORT_DIR", base / "exporturi")
    monkeypatch.setattr(backup, "MODELS_DIR", models)
    monkeypatch.setattr(backup, "local_dir_for", lambda repo: models / repo.replace("/", "__"))
    monkeypatch.setattr(library, "CONFIG", base / "hflab_config.json")
    for repo, file in (("org/A-GGUF", "a-Q4_K_M.gguf"), ("org/B", "model.safetensors")):
        folder = models / repo.replace("/", "__")
        folder.mkdir(parents=True)
        (folder / ".hflab.json").write_text(json.dumps({"repo_id": repo}))
        (folder / file).write_text("12345")
    library.save_config({"libraries": ["/nu/exista"], "ui": {"threads": 20, "limit": 50, "profile": "tuned", "tuned": {"x": 1}}})
    monkeypatch.setattr(prefs, "machine", lambda: "laptop")
    arc, _ = backup.export(["hflab_config.json"])
    assert backup.missing(arc) == []

    monkeypatch.setattr(prefs, "machine", lambda: "Dell")
    library.save_config({"libraries": [str(tmp_path)], "ui": {"threads": 28}})
    shutil.rmtree(models / "org__A-GGUF")
    shutil.rmtree(models / "org__B")
    assert "alt calculator" in backup.restore(arc, True)
    cfg = library.load_config()
    assert cfg["ui"] == {"threads": 28, "limit": 50, "profile": "custom"} and cfg["libraries"] == [str(tmp_path)]
    asked = []
    monkeypatch.setattr(downloads, "start_download", lambda repo, files, dest: asked.append((repo, files)) or "⏳")
    assert "2 modele" in backup.fetch_missing(arc)
    assert asked == [("org/A-GGUF", ["a-Q4_K_M.gguf"]), ("org/B", [])]
    with zipfile.ZipFile(tmp_path / "rea.zip", "w") as z:
        z.writestr(backup.MANIFEST, json.dumps({"models": [{"repo": "../../etc", "files": []}]}))
    assert backup.missing(tmp_path / "rea.zip") == []


def test_enter_sends_message():
    from hflab.ui import build_ui
    box = next(b for b in build_ui().blocks.values() if getattr(b, "elem_id", None) == "composer")
    assert box.lines == 1 and box.max_lines > 1  # Gradio trimite cu Enter doar când câmpul pornește de la un rând
