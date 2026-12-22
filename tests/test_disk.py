"""Curățenia pe disc, copierea în Ollama, memoria înainte de pornire și revenirea după actualizare; fără servere reale."""
import time
import types

import pytest

import app_manager as manager
import library
from hflab import (console, disk, downloads, engine, face_run, face_setup, hud, interfaces, loading, local, lora, ollama,
                   usage)
from hflab.core import MODEL

GB = 2 ** 30


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    root = tmp_path / "models"
    root.mkdir()
    for module in (disk, interfaces, hud, usage, face_run):
        monkeypatch.setattr(module, "MODELS_DIR", root)
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    monkeypatch.setattr(console, "LAST", [])
    monkeypatch.setattr(manager, "SERVERS", {})
    monkeypatch.setattr(manager, "APPS_DIR", tmp_path / "apps")
    monkeypatch.setattr(manager, "STRATA_DATA", tmp_path / "strata")
    monkeypatch.setattr(manager, "JOB", dict(manager.JOB, status="idle", app=None, action="", log=[]))
    monkeypatch.setattr(manager, "find", lambda key: "exe")
    monkeypatch.setattr(manager, "server_running", lambda key: False)
    monkeypatch.setattr(downloads, "DL", dict(downloads.DL, status="idle"))
    monkeypatch.setattr(lora, "running", lambda: False)
    monkeypatch.setattr(ollama, "loaded", lambda: [])
    monkeypatch.setattr(ollama, "list_models", lambda: [])
    monkeypatch.setattr(ollama, "models_dirs", lambda: [])
    monkeypatch.setattr(ollama, "sync_links", lambda **k: None)
    monkeypatch.setattr(interfaces, "strata_online", lambda: None)
    monkeypatch.setattr(disk, "_servers", lambda: [])
    monkeypatch.setattr(local, "mem_totals", lambda: (8 * GB, 31 * GB))
    monkeypatch.setattr(face_run, "ASK", {"key": None, "model": None, "text": "", "t": 0.0})
    monkeypatch.setattr(disk.httpx, "get", lambda *a, **k: types.SimpleNamespace(json=lambda: {"models": []}))
    monkeypatch.setattr(local, "local_choices", lambda: [
        (str(p.relative_to(root)), str(p.relative_to(root))) for p in sorted(root.rglob("*.gguf")) if "mmproj" not in p.name])
    for key, value in dict(MODEL).items():
        monkeypatch.setitem(MODEL, key, None if key in ("kind", "name", "owned", "obj", "path") else value)
    return root


def gguf(root, name, data=b"GGUF1"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_wipe_removes_only_the_chosen_model(clean):
    a, b = gguf(clean, "org__A/a-Q4_K_M.gguf"), gguf(clean, "org__A/a-Q8_0.gguf", b"GGUF22")
    gguf(clean, "org__A/mmproj-a.gguf", b"x")
    other = gguf(clean, "org__B/b-Q4_K_M.gguf", b"GGUF333")
    ok, _ = disk.wipe("org__A/a-Q4_K_M.gguf")
    assert ok and not a.exists() and b.exists() and (clean / "org__A/mmproj-a.gguf").exists()
    assert disk.wipe("org__A/a-Q8_0.gguf")[0] and not (clean / "org__A").exists() and other.exists()
    for bad in ("../cfg.json", "/etc/passwd", "org__B", ""):
        assert not disk.wipe(bad)[0]
    with pytest.raises(ValueError):
        disk._wipe_local(clean)


def test_wipe_refuses_models_in_use(clean, monkeypatch):
    path = gguf(clean, "org__A/a-Q4_K_M.gguf")
    MODEL["path"] = str(path)
    ok, text = disk.wipe("org__A/a-Q4_K_M.gguf")
    assert not ok and "încărcat" in text and path.exists()
    MODEL["path"] = None
    monkeypatch.setattr(disk, "_servers", lambda: [types.SimpleNamespace(info={"cmdline": ["llama-server", "-m", str(path)]})])
    assert not disk.wipe("org__A/a-Q4_K_M.gguf")[0] and path.exists()
    monkeypatch.setattr(disk, "_servers", lambda: [])
    monkeypatch.setattr(lora, "running", lambda: True)
    assert not disk.wipe("org__A/a-Q4_K_M.gguf")[0] and path.exists()


def test_duplicates_and_shared_ollama_files(clean, monkeypatch, tmp_path):
    gguf(clean, "org__A/a-Q4_K_M.gguf", b"GGUF" + b"z" * 100)
    blob = gguf(tmp_path, "ollama/blobs/sha256-1", b"GGUF" + b"z" * 100)
    monkeypatch.setattr(ollama, "list_models", lambda: [{"name": "a:1b", "file": blob, "quant": "Q4_K_M"}])
    monkeypatch.setattr(ollama, "manifests", lambda: [
        (None, "a:1b", {}, {"1": 104, "2": 6}), (None, "copie:1b", {}, {"1": 104, "3": 7})])
    monkeypatch.setattr(disk.httpx, "get", lambda *a, **k: types.SimpleNamespace(
        json=lambda: {"models": [{"name": "a:1b", "size": 110}, {"name": "copie:1b", "size": 111}]}))
    rows = {r["id"]: r for r in disk.rows()}
    assert rows["ollama::a:1b"]["frees"] == 6 and rows["ollama::copie:1b"]["frees"] == 7
    assert "Ollama" in rows["org__A/a-Q4_K_M.gguf"]["twin"] and "HF Lab" in rows["ollama::a:1b"]["twin"]
    page = disk.html()
    assert "Dublură" in page and page.count('data-op="wipe"') == 3 and "împarte fișiere" in page
    (clean / "org__A/a-Q4_K_M.gguf").write_bytes(b"GGUF" + b"y" * 100)
    assert not any(r["twin"] for r in disk.rows())  # aceeași mărime, alt conținut


def test_ollama_manifests_old_and_new_format(monkeypatch, tmp_path):
    import json
    monkeypatch.undo()
    root = tmp_path / "ollama"
    monkeypatch.setattr(ollama, "models_dirs", lambda: [root])

    def blob(name, data):
        path = root / "blobs" / f"sha256-{name}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
        return {"digest": f"sha256:{name}", "size": path.stat().st_size}

    model = {"mediaType": "application/vnd.ollama.image.model", **blob("m", b"GGUF1234")}
    config = blob("c", {"model_family": "qwen35", "file_type": "Q4_K_M"})
    plain = {"config": config, "layers": [model]}
    blob("man", plain)
    listing = {"manifests": [{"digest": "sha256:man", "format": "gguf"}, {"digest": "sha256:lipsa", "format": "safetensors"}]}
    for path, body in (("manifests-v2/ollama.com/library/qwen/9b", listing), ("manifests/registry.ollama.ai/library/qwen/9b", plain),
                       ("manifests-v2/ollama.com/library/aurora/latest", plain), ("manifests/hf.co/org/X-GGUF/Q8_0", plain)):
        gguf(root, path, json.dumps(body).encode())
    assert sorted(m["name"] for m in ollama.list_models()) == ["aurora:latest", "org/X-GGUF:Q8_0", "qwen:9b"]
    assert {name: len(sizes) for _, name, _, sizes in ollama.manifests()} == {
        "aurora:latest": 2, "hf.co/org/X-GGUF:Q8_0": 2, "qwen:9b": 2}


def test_strata_family_is_removed_with_its_packs(clean, tmp_path):
    data = tmp_path / "strata/Strata-data"
    for folder in ("models/inkling-2-mini", "packs/inkling-2-mini-sq-10", "models/qwen", "packs/qwen-q2_0"):
        gguf(data, folder + "/f", b"1")
    assert disk.wipe("strata::inkling-2-mini")[0]
    assert sorted(p.name for p in data.glob("*/*")) == ["qwen", "qwen-q2_0"]


def test_send_to_ollama(clean, monkeypatch):
    assert disk.ollama_name("x/gemma-4-12b-it-Q8_0.gguf") == "gemma-4-12b-it:q8_0"
    path = gguf(clean, "org__A/a-Q4_K_M.gguf")
    calls = []

    def job(key, action, fn):
        fn()
        manager.JOB.update(status="done", seq=manager.JOB["seq"])
        import threading
        threading.Timer(.1, lambda: manager.JOB.update(seq=manager.JOB["seq"] + 1)).start()
        return "⏳"
    monkeypatch.setattr(manager, "start_job", job)
    monkeypatch.setattr(manager, "run", lambda cmd, env=None: calls.append(cmd))
    monkeypatch.setattr(disk.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=100 * GB))
    assert list(disk.send_to_ollama("org__A/a-Q4_K_M.gguf"))[-1].startswith("✅")
    assert calls[0][:3] == ["ollama", "create", "a:q4_k_m"] and str(path) in open(calls[0][-1]).read()
    monkeypatch.setattr(disk.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=GB))
    assert "Nu e loc" in list(disk.send_to_ollama("org__A/a-Q4_K_M.gguf"))[-1]
    assert "nu poate" in list(disk.send_to_ollama("/etc/passwd"))[-1] and len(calls) == 1


def test_memory_question_before_start(clean, monkeypatch):
    path = str(gguf(clean, "org__A/a-Q4_K_M.gguf"))
    monkeypatch.setattr(engine, "model_size", lambda p: 5 * GB)
    free = [1 * GB]
    monkeypatch.setattr(ollama, "gpu_free", lambda: free[0])
    monkeypatch.setattr(loading, "held", lambda: ["Strata: x"])
    started = []
    monkeypatch.setattr(console, "act", lambda key, op, model: started.append(model) or "Pornire solicitată")
    assert face_run.start("llama.cpp", path) == "" and not started
    page = face_run.question()
    assert "Strata: x" in page and 'data-op="freerun"' in page and 'data-op="anyway"' in page

    monkeypatch.setattr(loading, "free_all", lambda: "⚠️ Nu am golit nimic: rulează o antrenare.")
    assert "antrenare" in face_run.answer("freerun") and not started and face_run.ASK["key"]

    def empty():
        free[0] = 8 * GB
        return "✅"
    monkeypatch.setattr(loading, "free_all", empty)
    assert face_run.answer("freerun") == "" and started == [path] and face_run.question() == ""
    assert face_run.start("llama.cpp", path) == "" and len(started) == 2  # e loc: nicio întrebare
    assert usage.last_used(path) == time.strftime("%Y-%m-%d")

    free[0] = GB
    face_run.start("llama.cpp", path)
    assert face_run.answer("anyway") == "" and len(started) == 3
    assert "Apasă din nou" in face_run.answer("anyway")


def test_speed_is_kept_per_interface():
    MODEL.update(kind="openai", name="m", owned=None, obj={"url": manager.server_url("strata")})
    usage.note_speed(24.31, 5)
    assert usage.speed("strata") is None  # prea scurt ca să însemne ceva
    usage.note_speed(24.31, 200)
    assert "24,3 tok/s" in face_run.speed_row("strata") and face_run.speed_row("jan") == ""
    MODEL["obj"] = {"url": "http://altundeva/v1"}
    usage.note_speed(99, 200)
    assert usage.speed("strata")["rate"] == 24.3


def strata_versions(tmp_path, *names):
    for name in names:
        exe = tmp_path / "strata/terminal" / name / "bin/strata"
        exe.parent.mkdir(parents=True)
        exe.write_text("")
    manager._strata_link(names[0])


def test_strata_update_goes_back_when_new_version_fails(tmp_path, monkeypatch):
    import hashlib
    strata_versions(tmp_path, "0.1.89", "0.1.90")

    def download(url, dest, label=""):
        body = "x" if url.endswith("install.sh") else hashlib.sha256(b"x").hexdigest() + "  install.sh"
        dest.write_text(body)
    monkeypatch.setattr(manager, "download", download)
    broken = [True]

    def run(cmd, **k):
        if cmd[0] == "sh":
            manager._strata_link("0.1.90")
        elif broken[0]:
            raise RuntimeError("nu pornește")
    monkeypatch.setattr(manager, "run", run)
    with pytest.raises(RuntimeError):
        manager._strata_install({})
    assert manager.installed_version("strata") == "0.1.89" and manager.previous_version("strata") is None
    broken[0] = False
    manager._strata_install({})
    assert manager.installed_version("strata") == "0.1.90" and manager.previous_version("strata") == "0.1.89"
    assert "Revino la 0.1.89" in face_setup.extras("strata")
    manager._strata_link("0.1.89")
    assert manager.previous_version("strata") is None


@pytest.mark.parametrize("fails", [True, False])
def test_unsloth_update_keeps_old_environment_on_failure(tmp_path, monkeypatch, fails):
    folder = tmp_path / "unsloth"
    (folder / "venv/bin").mkdir(parents=True)
    (folder / "venv/vechi").touch()
    (folder / "GATA").touch()
    fake = tmp_path / "python3.12"
    fake.write_text(f'''#!/bin/bash
if [ "$2" = venv ]; then mkdir -p "$3/bin"; cp "$0" "$3/bin/python"; exit 0; fi
[[ "$*" == *unsloth* ]] && exit {int(fails)}
exit 0
''')
    fake.chmod(0o755)
    monkeypatch.setattr(lora, "unsloth_dir", lambda: folder)
    monkeypatch.setattr(lora, "INSTALL", {"proc": None})
    monkeypatch.setattr(lora.shutil, "which", lambda name: str(fake))
    lora.unsloth_install()
    code = lora.INSTALL["proc"].wait(20)
    assert bool(code) == fails
    assert (folder / "GATA").exists() and (folder / "venv/vechi").exists() == fails
    assert not (folder / "venv.vechi").exists() and not (folder / "ERA_GATA").exists()


def test_unsloth_update_cancelled_goes_back(tmp_path, monkeypatch):
    folder = tmp_path / "unsloth"
    (folder / "venv").mkdir(parents=True)
    (folder / "venv/vechi").touch()
    (folder / "GATA").touch()
    fake = tmp_path / "python3.12"
    fake.write_text('#!/bin/bash\ntouch "$3.pornit"\nsleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setattr(lora, "unsloth_dir", lambda: folder)
    monkeypatch.setattr(lora, "INSTALL", {"proc": None})
    monkeypatch.setattr(lora.shutil, "which", lambda name: str(fake))
    lora.unsloth_install()
    for _ in range(50):
        if (folder / "venv.pornit").exists():
            break
        time.sleep(.1)
    face_setup.cancel("unsloth")
    lora.INSTALL["proc"].wait(10)
    assert (folder / "GATA").exists() and (folder / "venv/vechi").exists()
    assert "Anulat." in face_setup.progress()


def test_uninstall_needs_a_stopped_server(monkeypatch):
    calls = []
    monkeypatch.setattr(manager, "uninstall", lambda key, opts=None: calls.append((key, opts)) or "⏳")
    monkeypatch.setattr(manager, "server_running", lambda key: True)
    assert "rulează" in face_setup.remove("llama.cpp") and not calls
    monkeypatch.setattr(manager, "server_running", lambda key: False)
    assert face_setup.remove("llama.cpp") == "" and calls == [("llama.cpp", None)]  # fără „purge”: datele rămân
    monkeypatch.setattr(manager, "find", lambda key: None)
    assert "nu este instalată" in face_setup.remove("jan") and face_setup.extras("jan") == ""


def test_library_offers_ollama_copy_only_for_single_gguf(clean):
    gguf(clean, "org__A/a-Q4_K_M.gguf")
    gguf(clean, "org__A/b-Q4_K_M-00001-of-00002.gguf")
    assert 'data-op="toollama"' in hud.model_card("org__A/a-Q4_K_M.gguf")
    assert 'data-op="toollama"' not in hud.model_card("org__A/b-Q4_K_M-00001-of-00002.gguf")
