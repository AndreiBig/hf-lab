"""Teste rapide, fără internet și fără GPU: `.venv/bin/python -m pytest -q`"""
import time
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app_manager  # noqa: E402
import library  # noqa: E402
from hflab import chat, downloads, engine, search, tools  # noqa: E402


def gguf(path, size=1024):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + b"\0" * (size - 4))
    return path


@pytest.fixture
def disk(tmp_path, monkeypatch):
    """Un „HDD” fals: tmp_path tratat ca disc extern / bibliotecă."""
    root = tmp_path / "HDD" / "modele"
    gguf(root / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf", 4096)
    gguf(root / "mici" / "Gemma" / "mmproj-F16.gguf", 512)
    gguf(root / "general" / "Big" / "big-Q4_K_M-00001-of-00002.gguf", 2048)
    gguf(root / "general" / "Big" / "big-Q4_K_M-00002-of-00002.gguf", 2048)
    tr = root / "general" / "TinyHF"
    tr.mkdir(parents=True)
    (tr / "config.json").write_text("{}")
    (tr / "model.safetensors").write_bytes(b"x" * 100)
    monkeypatch.setattr(library, "_allowed_roots", lambda: [(tmp_path / "HDD").resolve()])
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    return root


# ----------------------------------------------------------------------------- library: scanare
def test_scan_groups_shards_and_finds_mmproj(disk):
    ms = {m["name"]: m for m in library.scan(disk)}
    assert set(ms) == {"gemma-12b-it-Q8_0", "big-Q4_K_M", "TinyHF"}
    assert ms["big-Q4_K_M"]["parts"] == 2 and ms["big-Q4_K_M"]["size"] == 4096
    assert ms["gemma-12b-it-Q8_0"]["mmproj"].endswith("mmproj-F16.gguf")
    assert ms["gemma-12b-it-Q8_0"]["quant"] == "Q8_0"
    assert ms["gemma-12b-it-Q8_0"]["category"] == "mici"
    assert ms["TinyHF"]["format"] == "Transformers"


def test_libraries_persist(disk):
    assert "Adăugat" in library.add_library(disk)
    assert library.libraries() == [str(disk.resolve())]
    assert "deja" in library.add_library(disk)
    library.remove_library(disk)
    assert library.libraries() == []


# ----------------------------------------------------------------------------- library: ștergere sigură
def test_delete_plan_whole_folder_when_alone(disk):
    targets, size, what = library.delete_plan(disk / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf")
    assert targets == [(disk / "mici" / "Gemma").resolve()] and "folderul" in what


def test_delete_plan_only_files_when_folder_shared(disk):
    gguf(disk / "mici" / "Gemma" / "gemma-12b-it-Q4_K_M.gguf")
    targets, _, _ = library.delete_plan(disk / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf")
    assert [t.name for t in targets] == ["gemma-12b-it-Q8_0.gguf"]


def test_delete_plan_includes_all_shards(disk):
    gguf(disk / "general" / "Big" / "other-Q8_0.gguf")
    targets, _, _ = library.delete_plan(disk / "general" / "Big" / "big-Q4_K_M-00001-of-00002.gguf")
    assert len(targets) == 2


def test_delete_refuses_outside_and_roots(disk, tmp_path):
    outside = gguf(tmp_path / "elsewhere" / "x.gguf")
    with pytest.raises(ValueError):
        library.delete_plan(outside)
    with pytest.raises(ValueError):
        library.delete_plan(tmp_path / "HDD")
    library.add_library(disk)
    with pytest.raises(ValueError):
        library.delete_plan(disk)


def test_delete_model_removes(disk):
    p = disk / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf"
    library.delete_model(p)
    assert not (disk / "mici" / "Gemma").exists()


# ----------------------------------------------------------------------------- copie + integritate
def test_copy_model_keeps_folder_and_mmproj(disk, tmp_path):
    dest = tmp_path / "ssd"
    dest.mkdir()
    new = library.copy_model(disk / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf", dest)
    assert Path(new) == dest / "Gemma" / "gemma-12b-it-Q8_0.gguf"
    assert (dest / "Gemma" / "mmproj-F16.gguf").exists()


def test_verify_with_sha256sums(disk):
    folder = disk / "mici" / "Gemma"
    f = folder / "gemma-12b-it-Q8_0.gguf"
    (folder / "SHA256SUMS.txt").write_text(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n")
    ok, rows, src = library.verify_model(f)
    assert ok and src == "SHA256SUMS.txt"
    f.write_bytes(b"GGUF" + b"\1" * 100)  # stricat
    ok, rows, _ = library.verify_model(f)
    assert not ok and any("diferit" in r[2] for r in rows)


def test_verify_detects_missing_shard(disk):
    (disk / "general" / "Big" / "big-Q4_K_M-00002-of-00002.gguf").unlink()
    ok, rows, _ = library.verify_model(disk / "general" / "Big" / "big-Q4_K_M-00001-of-00002.gguf")
    assert not ok and any("lipsesc" in r[2] for r in rows)


# ----------------------------------------------------------------------------- căutare / formate
def info(files, library_name=None, pipeline="text-generation"):
    return SimpleNamespace(id="org/m", library_name=library_name, pipeline_tag=pipeline,
                           siblings=[SimpleNamespace(rfilename=n, size=s) for n, s in files.items()])


def test_formats_for_custom_repo():
    i = info({"a.strata": 2e10, "m-Q4.gguf": 1e10, "m-Q8_0.gguf": 2e10, "README.md": 10, "x.safetensors": 1.4e8})
    assert set(search.library_label(i).split(" + ")) == {"strata", "gguf", "safetensors"}
    assert "programul propriu" in search.format_note(i)
    assert search.format_ok(search.file_formats(i), "runnable")
    assert not search.format_ok(search.file_formats(i), "nocustom")


def test_download_plan_prefers_q4_k_m_then_q4():
    i = info({"m-Q8_0.gguf": 8e9, "m-Q4_K_M.gguf": 4e9, "m-Q2_K.gguf": 2e9})
    assert search.download_plan(i)[0][0] == "m-Q4_K_M.gguf"
    i = info({"m-Q8_0.gguf": 8e9, "m-PLE-Q4.gguf": 4e9})
    assert search.download_plan(i)[0][0] == "m-PLE-Q4.gguf"


def test_download_plan_takes_all_shards():
    i = info({"m-Q4_K_M-00001-of-00002.gguf": 4e9, "m-Q4_K_M-00002-of-00002.gguf": 4e9, "m-Q8_0.gguf": 9e9})
    files = search.download_plan(i)[0]
    assert {"m-Q4_K_M-00001-of-00002.gguf", "m-Q4_K_M-00002-of-00002.gguf"} <= set(files)


# ----------------------------------------------------------------------------- descărcări: coadă
def test_download_queue(monkeypatch):
    monkeypatch.setitem(downloads.DL, "status", "running")
    monkeypatch.setitem(downloads.DL, "repo", "a/one")
    monkeypatch.setitem(downloads.DL, "queue", [])
    assert "coadă" in downloads.start_download("b/two", [])
    assert "deja" in downloads.start_download("b/two", [])
    assert len(downloads.DL["queue"]) == 1
    downloads.clear_queue()
    assert downloads.DL["queue"] == []


# ----------------------------------------------------------------------------- motor / nume
def test_short_name():
    assert engine.short_name("Qwen__Qwen2.5-1.5B-Instruct-GGUF/qwen2.5-1.5b-instruct-q4_k_m.gguf") == \
        "qwen2.5-1.5b-instruct-q4_k_m"
    assert engine.short_name("/media/x/Big/big-Q4_K_M-00001-of-00002.gguf") == "big-Q4_K_M"
    assert engine.short_name("_ssd_cache/G/gemma-Q8_0.gguf") == "⚡ gemma-Q8_0"
    assert engine.short_name("stabilityai__sd-turbo") == "stabilityai/sd-turbo"


def test_llamacpp_command_uses_options(monkeypatch, disk):
    monkeypatch.setattr(app_manager, "_llamacpp_find", lambda: "/opt/llama/llama-server")
    monkeypatch.setattr(app_manager, "_llamacpp_best_device", lambda exe, env, gpus="auto": "Vulkan1")
    monkeypatch.setattr(app_manager, "LLAMA_OPTS", {"ctx": 8192, "ngl": 20, "numa": True, "threads": 6,
                                                    "port": 8080})
    cmd, _ = app_manager._llamacpp_start(str(disk / "mici" / "Gemma" / "gemma-12b-it-Q8_0.gguf"))
    s = " ".join(cmd)
    for part in ("-c 8192", "-ngl 20", "-t 6", "--numa distribute", "--mmproj", "--device Vulkan1"):
        assert part in s
    monkeypatch.setattr(app_manager, "LLAMA_OPTS", {"ctx": 0, "ngl": -1, "numa": False, "threads": 0,
                                                    "port": 8080})
    s = " ".join(app_manager._llamacpp_start(str(disk / "general" / "Big" / "big-Q4_K_M-00001-of-00002.gguf"))[0])
    assert "-ngl" not in s and " -c " not in s and "--mmproj" not in s  # automat (--fit)


# ----------------------------------------------------------------------------- chat: istoric
def test_chat_history_save_open_export(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    hist = [{"role": "user", "content": "Salut, ce faci?"},
            {"role": "assistant", "content": "gândesc", "metadata": {"title": "💭 Gândire"}},
            {"role": "assistant", "content": "Bine!"}]
    cid = chat.save_chat(None, hist, "sys")
    assert (tmp_path / f"{cid}.json").exists() and "salut" in cid
    assert chat.chat_list()[0][1] == cid
    h, api, system, cid2, _ = chat.chat_open(cid)
    assert system == "sys" and cid2 == cid
    assert api == [{"role": "user", "content": "Salut, ce faci?"}, {"role": "assistant", "content": "Bine!"}]
    f, _ = chat.chat_export(cid, hist, "sys")
    md = Path(f["value"]).read_text()
    assert "**Tu:** Salut" in md and "<details>" in md


def test_image_data_uri(tmp_path):
    from PIL import Image
    p = tmp_path / "x.png"
    Image.new("RGB", (3000, 1000), "red").save(p)
    uri = chat.image_data_uri(p)
    assert uri.startswith("data:image/jpeg;base64,")


# ----------------------------------------------------------------------------- benchmark
def test_bench_file_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "BENCH_FILE", tmp_path / "b.jsonl")
    row = dict(zip(tools.BENCH_HEADERS, ["2026-01-01", "m", "dev", "SSD", 1.0, 1, 10, 0.1, 42.0, "-", "1 GB"]))
    (tmp_path / "b.jsonl").write_text(json.dumps(row) + "\n")
    rows = tools.bench_load()
    assert rows[0][1] == "m"
    assert float(tools.bench_chart(rows)["viteza"][0]) == 42.0


# ----------------------------------------------------------------------------- interfața
def test_ui_builds(monkeypatch, tmp_path):
    import library
    from hflab.ui import build_ui
    # Preferințele reale pot porni puntea Docker în procesul de test.
    monkeypatch.setattr(library, "CONFIG", tmp_path / "config.json")
    assert build_ui() is not None


def test_benchmark_without_model_returns_message(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "BENCH_FILE", tmp_path / "b.jsonl")
    rows, chart, msg = tools.run_benchmark("", 16, 1)
    assert rows == [] and "Încarcă" in msg and chart["y_lim"] == [0, 13]


# ----------------------------------------------------------------------------- test de calitate
def test_quality_checkers():
    from hflab import quality as q, sandbox
    if not sandbox.ready():
        pytest.skip("bubblewrap lipsește")
    good = {"Cât face 17": "391", "Un tren": "Durează 155 de minute", "Un produs": "68 lei", "Care este suma": "5050",
            "Ana este": "Nu.", "Dacă toate": "Da", "Am 3 mere": "7", "Ce zi": "Luni", "capitala Australiei": "Canberra",
            "cel mai înalt vârf": "Vârful Moldoveanu", "simbolul chimic": "Au", "Marea Unire": "1918",
            "Tradu": "Pisica doarme pe scaun.", "pluralul": "copii", "antonimul": "rece",
            "exact trei cuvinte": "Cerul este albastru.", "JSON": '{"nume": "Ion", "varsta": 30}', "banana": "BANANA",
            "is_prime": "```python\ndef is_prime(n):\n    if n < 2:\n        return False\n"
                        "    return all(n % i for i in range(2, int(n**0.5) + 1))\n```",
            "reverse_words": "```python\ndef reverse_words(s):\n    return ' '.join(s.split()[::-1])\n```",
            "fib(n)": "```python\ndef fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n"
                      "    return a\n```"}
    for cat, question, check in q.QUESTIONS:
        ans = next(v for k, v in good.items() if k in question)
        assert check(ans), (question, ans)
        assert not check("habar n-am"), question


def test_quality_code_sandbox_blocks_runaway():
    from hflab import quality as q, sandbox
    if not sandbox.ready():
        pytest.skip("bubblewrap lipsește")
    check = q._code("f", ["f() == 1"])
    assert not check("```python\ndef f():\n    while True: pass\n```")  # oprit de limita de timp
    assert not check("```python\nimport os\ndef f():\n    return 2\n```")


def test_llamacpp_command_kv_and_draft(monkeypatch, disk):
    monkeypatch.setattr(app_manager, "_llamacpp_find", lambda: "/opt/llama/llama-server")
    monkeypatch.setattr(app_manager, "_llamacpp_best_device", lambda exe, env, gpus="auto": None)
    monkeypatch.setattr(app_manager, "LLAMA_OPTS", {"ctx": 0, "ngl": -1, "numa": False, "threads": 0, "port": 8080,
                                                    "kv": "q8_0", "draft": "/m/small.gguf"})
    s = " ".join(app_manager._llamacpp_start(str(disk / "general" / "Big" / "big-Q4_K_M-00001-of-00002.gguf"))[0])
    for part in ("-ctk q8_0", "-ctv q8_0", "-fa on", "-md /m/small.gguf", "--spec-type draft-simple"):
        assert part in s


def test_gguf_family():
    assert engine.gguf_family("qwen2.5-coder-1.5b-instruct-q4_k_m.gguf") == "qwen2.5"
    assert engine.gguf_family("gemma-4-12b-it-Q8_0.gguf") == "gemma-4"
    assert engine.gguf_family("Llama-3.2-1B-Instruct-Q4_K_M.gguf") == "llama-3.2"


def test_prefs_roundtrip(tmp_path, monkeypatch):
    from hflab import prefs
    monkeypatch.setattr(library, "CONFIG", tmp_path / "cfg.json")
    assert prefs.get("kv") == "q8_0" and prefs.get("model") is None
    prefs.saver("nctx", int)(8192.0)
    prefs.put("model", "a/b.gguf")
    assert prefs.get("nctx") == 8192 and prefs.get("model") == "a/b.gguf"
    assert library.load_config()["ui"]["model"] == "a/b.gguf"


# ----------------------------------------------------------------------------- etichete, stare, „Testează acum”
def test_pretty_label_and_fit(monkeypatch):
    from hflab import local
    monkeypatch.setattr(local, "_MEM", {"vram": 8 * 2 ** 30, "ram": 32 * 2 ** 30})
    lab = local.pretty_label("Qwen__X-GGUF/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf", 2 ** 30)
    assert lab.startswith("qwen2.5-coder-1.5b-instruct · Q4_K_M · 1.0 GB · 🟢")
    assert "🟡" in local.pretty_label("/m/HDD/modele/g/gemma-4-12b-it-Q8_0.gguf", 12 * 2 ** 30, "/m/HDD/modele")
    assert local.pretty_label("/m/HDD/modele/g/gemma-4-12b-it-Q8_0.gguf", 12 * 2 ** 30, "/m/HDD/modele").startswith("💽 ")
    assert "🔴" in local.fit_badge(60 * 2 ** 30)
    assert not local._first_shard_only("a/big-00002-of-00003.gguf") and local._first_shard_only("a/big-00001-of-00003.gguf")


def test_last_download_value(tmp_path, monkeypatch):
    from hflab import local
    d = tmp_path / "Org__Model-GGUF"
    d.mkdir()
    from hflab import core
    monkeypatch.setattr(downloads, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(core, "MODELS_DIR", tmp_path)  # folosit de local_dir_for
    monkeypatch.setattr(local, "local_choices", lambda: [("x", "Other__M/x.gguf"), ("a", "Org__Model-GGUF"),
                                                         ("b", "Org__Model-GGUF/m-q4_k_m.gguf")])
    monkeypatch.setitem(downloads.DL, "repo", "Org/Model-GGUF")
    monkeypatch.setitem(downloads.DL, "dest", "")
    assert downloads.last_download_value() == "Org__Model-GGUF/m-q4_k_m.gguf"


def test_status_bar_renders(monkeypatch):
    from hflab import status
    monkeypatch.setattr(status, "gpu_mem", lambda: (4 * 2 ** 30, 8 * 2 ** 30))
    monkeypatch.setattr(status, "ollama_loaded", lambda: [("qwen2.5-coder:7b", 4 * 2 ** 30)])
    h = status.status_html()
    assert "4.0/8 GB" in h and "qwen2.5-coder:7b" in h and "hf-status" in h


def test_gradio_history_round_trip_and_unique_branches(tmp_path, monkeypatch):
    from hflab import chat
    from PIL import Image
    import gradio as gr

    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    image = tmp_path / "figure.png"
    Image.new("RGB", (20, 20), "blue").save(image)
    box = gr.Chatbot()
    messages = [{"role": "user", "content": {"path": str(image)}},
                {"role": "user", "content": "Descrie forma."},
                {"role": "assistant", "content": "Pătrat albastru."}]
    returned = box.preprocess(box.postprocess(messages))
    first = chat.save_chat(None, returned, "")
    second = chat.save_chat(None, returned, "")
    assert first != second
    history, api, *_ = chat.chat_open(first)
    assert history[0]["content"]["path"] == str(image)
    assert api == messages[1:]
    export, _ = chat.chat_export(first, returned, "")
    assert "figure.png" in Path(export["value"]).read_text()


def test_catalog_default_skips_draft_and_counts_main_shards():
    source = info({"MTP/dflash-Q4_K_M.gguf": 100, "main-Q4_K_M-00001-of-00002.gguf": 2000,
                   "main-Q4_K_M-00002-of-00002.gguf": 1000, "mmproj-F16.gguf": 200})
    assert search.estimate_download(source)[0] == 3000
    assert search.estimate_download(source, "MTP/dflash-Q4_K_M.gguf")[0] == 100


def test_catalog_direct_download_uses_clicked_repo_and_destination(monkeypatch):
    from hflab import catalog
    monkeypatch.setattr(catalog.downloads, "start_download", lambda *args: args)
    assert catalog.download(["org/a", "org/b"], "/tmp", SimpleNamespace(repo="org/b")) == ("org/b", [], "/tmp")
    html = catalog.card(["org/<test>", "text-generation", "GGUF", "", "2 GB", 2, 1])
    assert "<test>" not in html and 'data-op="fetchmodel"' in html


def test_catalog_quantization_uses_filename():
    import hf_apps
    assert hf_apps.quant_tag("UD-Q4_K_M/Qwen4-35B-UD-Q4_K_M-00001-of-00002.gguf") == "UD-Q4_K_M"


def test_studio_switches_multimedia_panels():
    from hflab import engine
    for task, expected in [(None, [0]), ("image-text-to-text", [0]), ("text-to-image", [5]),
                           ("image-classification", [1, 3]), ("automatic-speech-recognition", [1, 4]),
                           ("text-classification", [1, 2])]:
        visible = engine.task_visibility(task)
        assert [i for i, update in enumerate(visible) if update["visible"]] == expected


def test_studio_image_stream(monkeypatch, tmp_path):
    from PIL import Image
    from hflab import chat, engine
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    monkeypatch.setattr(chat, "last_rate", None)
    for key, value in dict(task="text-generation", kind="openai", vision=True).items():
        monkeypatch.setitem(chat.MODEL, key, value)

    def fake_stream(messages, *args):
        parts = messages[-1]["content"]
        assert parts[0]["text"] == "Descrie"
        assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        yield "Imagine", 2, 0.1

    monkeypatch.setattr(engine, "stream_generate", fake_stream)
    p = tmp_path / "input.png"
    Image.new("RGB", (20, 20), "blue").save(p)
    replies = chat.chat_fn({"text": "Descrie", "files": [str(p)]}, [], [], None, "", 64, .3, .9)
    assert next(replies)[2].startswith("Pregătesc")
    assert chat.generating == 1
    final = list(replies)[-1]
    assert chat.generating == 0 and final[4]
    assert final[0][-1]["content"] == "Imagine"


def test_comparison_streams_independent_gradio_histories(monkeypatch):
    from hflab import compare, engine
    seen = []
    for side in "AB":
        monkeypatch.setitem(compare.CMP, side, {"name": side, "kind": "openai"})

    def stream(messages, limit, temp, top_p, info, model):
        seen.append((model["name"], messages))
        yield "Salut", 1, .01
        if model["name"] == "A":
            info["completion_tokens"] = 3
        yield "Salut!", 2, .01

    monkeypatch.setattr(engine, "stream_generate", stream)
    def prior(side):
        return [{"role": "assistant", "content": [{"type": "text", "text": side}]}]
    frames = list(compare.cmp_run("Întrebare", prior("A"), prior("B"), "Comun", 32, .5))
    assert "Procesează" in frames[0][2] and "În așteptare" in frames[0][3]
    assert [s for s, _ in seen] == ["A", "B"]
    for s, messages in seen:
        assert [m["content"] for m in messages] == ["Comun", s, "Întrebare"]
    a, b, sa, sb, _ = frames[-1]
    assert a[-1]["content"] == b[-1]["content"] == "Salut!"
    assert "Tokeni</span><b>3" in sa and "Tokeni</span><b>N/A" in sb
    assert 'data-length="6"' in sa and "Finalizat" in sb


def test_comparison_failure_does_not_block_second_model(monkeypatch):
    from hflab import compare, engine
    for side in "AB":
        monkeypatch.setitem(compare.CMP, side, {"name": side})

    def stream(*args, model):
        if model["name"] == "A":
            raise ValueError("<server indisponibil>")
        yield "OK", 1, .1

    monkeypatch.setattr(engine, "stream_generate", stream)
    a, b, sa, sb, _ = list(compare.cmp_run("Test", [], [], "", 16, .2))[-1]
    assert "Eroare" in sa and "<server indisponibil>" not in sa
    assert b[-1]["content"] == "OK" and "Finalizat" in sb
    assert a[-1]["role"] == "user"


def test_comparison_measurements():
    from hflab.compare import metrics
    assert 'data-rate="10.0"' in metrics("A", "Finalizat", 3, 1, 21, 100)
    assert 'data-rate=""' in metrics("B", "Finalizat", 3, 1, None, 100)


# ----------------------------------------------------------------------------- 📚 Documente (RAG)
def _fake_embed(self, texts, kind="passage", progress=None):
    import numpy as np
    from hflab import rag
    out = []
    for t in texts:
        v = np.zeros(256, dtype=np.float32)
        for w in rag.tokens(t):
            v[hash(w) % 256] += 1
        out.append(v / (np.linalg.norm(v) + 1e-9))
    return np.array(out)


def test_rag_split_and_read(tmp_path):
    from hflab import rag
    text = "\n\n".join(f"Paragraful {i}. " + "cuvânt " * 40 for i in range(12))
    chunks = rag.split_text(text)
    assert len(chunks) > 3 and all(len(c) <= rag.CHUNK + 50 for c in chunks)
    import docx
    d = docx.Document()
    d.add_paragraph("Garanția este de doi ani.")
    d.save(tmp_path / "a.docx")
    assert "doi ani" in rag.read_document(tmp_path / "a.docx")[0][1]
    (tmp_path / "b.csv").write_text("produs,pret\nghiveci,45\n")
    assert "produs: ghiveci; pret: 45" in rag.read_document(tmp_path / "b.csv")[0][1]
    (tmp_path / "c.html").write_text("<html><script>x()</script><p>Salut <b>lume</b></p></html>")
    assert rag.read_document(tmp_path / "c.html")[0][1] == "Salut lume"


def test_rag_kb_search_and_refusal(tmp_path, monkeypatch):
    from hflab import rag
    monkeypatch.setattr(rag, "KB_DIR", tmp_path / "kb")
    monkeypatch.setattr(rag.Embedder, "embed", _fake_embed)
    monkeypatch.setattr(rag.Embedder, "best", staticmethod(lambda: rag.Embedder("test:fake")))
    (tmp_path / "reg.txt").write_text("Concediul de odihnă este de 24 de zile pe an.\n\n"
                                      "Imprimanta 3D se folosește după instruirea făcută de Mihai Dobre.")
    (tmp_path / "x.exe").write_text("nu")
    kb = rag.KB("Firma ../test")
    assert kb.name == "Firma test"
    rep = kb.add_files([tmp_path / "reg.txt", tmp_path / "x.exe"])
    assert rep[0].startswith("✅") and "nesuportat" in rep[1]
    hits = kb.search("concediul de odihnă: câte zile pe an?", 3)
    assert "24 de zile" in hits[0][2]["text"] and hits[0][1]
    # întrebare din afara documentelor: refuz fără să întrebe modelul
    out = list(rag.answer("Care este capitala Franței?", "Firma test", []))
    assert out[-1][0].startswith(rag.NOT_FOUND)
    # înlocuirea unui document nu dublează fragmentele
    n = len(kb.load()[0])
    kb.add_files([tmp_path / "reg.txt"])
    assert len(kb.load()[0]) == n
    kb.remove_doc("reg.txt")
    assert kb.load()[0] == [] and "reg.txt" not in kb.meta["docs"]
    kb.delete()
    assert "Firma test" not in rag.kb_list()


def test_rag_prompt_and_history():
    from hflab import rag
    hits = [(0.7, True, {"doc": "a.pdf", "page": 3, "text": "Prețul este 89 lei."})]
    msgs = rag.build_messages("Cât costă?", hits, [("q1", rag.NOT_FOUND), ("q2", "răspuns bun [1]")])
    assert msgs[0]["content"] == rag.SYSTEM and "[1] (a.pdf, pag. 3)" in msgs[-1]["content"]
    assert [m["content"] for m in msgs[1:3]] == ["q2", "răspuns bun [1]"]  # refuzurile nu intră în istoric
    chat = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "r"},
            {"role": "assistant", "content": "surse", "metadata": {"title": "Surse folosite"}}]
    assert rag._history(chat) == [("q", "r")]


def test_recommend_filters(monkeypatch):
    from datetime import datetime, timezone
    from hflab import local, recommend
    monkeypatch.setattr(local, "_MEM", {"vram": 8 * 2 ** 30, "ram": 32 * 2 ** 30})
    now = datetime.now(timezone.utc)

    def m(id_, params, arch="qwen2", dl=100, tag="text-generation"):
        return SimpleNamespace(id=id_, gguf={"total": params, "architecture": arch}, downloads=dl, last_modified=now,
                               tags=[], pipeline_tag=tag)
    models = [m("a/Good-7B-Instruct-GGUF", 7e9, dl=500), m("b/Some-Uncensored-7B-GGUF", 7e9, dl=9999),
              m("c/Huge-200B-GGUF", 200e9), m("d/Weird-1B-GGUF", 1e9, arch="strata-ple"),
              m("e/Tiny-Coder-1B-GGUF", 1e9, dl=50), m("f/Good-7B-Instruct-GGUF", 7e9, dl=10)]
    rec = recommend.recommend(models=models)
    ids = [r for _, r in rec]
    assert ids == ["a/Good-7B-Instruct-GGUF", "e/Tiny-Coder-1B-GGUF"]  # fără uncensored, prea mare, arhitecturi necunoscute, duplicate
    assert rec[1][0][0] == "Cod"


def test_quality_custom_questions(tmp_path, monkeypatch):
    from hflab import quality as q
    f = tmp_path / "q.json"
    monkeypatch.setattr(q, "CUSTOM_FILE", f)
    assert q.custom_questions() == []
    assert "Am creat" in q.create_custom_file()
    cq = q.custom_questions()
    assert len(cq) == len(q.CUSTOM_EXAMPLE) and all(c[0] == q.CUSTOM_CAT for c in cq)
    good = ["Rezultatul este 42", "Roma", "Da.", "OK", "```python\ndef dublu(x):\n    return 2*x\n```"]
    for (_, _, check), ans in zip(cq, good):
        assert check(ans), ans
    assert not cq[0][2]("41") and not cq[3][2]("ok")
    f.write_text("nu e json")
    assert q.custom_questions() == []  # fișier stricat: doar întrebările standard


def _gguf_with_meta(path, kv):
    """Un antet GGUF minimal cu cheile date (u32 / string)."""
    import struct
    b = b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv))
    for k, v in kv.items():
        kb = k.encode()
        b += struct.pack("<Q", len(kb)) + kb
        if isinstance(v, str):
            b += struct.pack("<IQ", 8, len(v.encode())) + v.encode()
        else:
            b += struct.pack("<II", 4, v)
    path.write_bytes(b + b"\0" * 64)
    return path


def test_gguf_moe_and_placement(tmp_path, monkeypatch):
    moe = _gguf_with_meta(tmp_path / "m.gguf", {"general.architecture": "qwen3moe", "qwen3moe.expert_count": 128,
                                               "qwen3moe.expert_used_count": 8, "tokenizer.ggml.model": "gpt2"})
    dense = _gguf_with_meta(tmp_path / "d.gguf", {"general.architecture": "llama", "llama.block_count": 32})
    assert engine.gguf_moe(moe) == (128, 8)
    assert engine.gguf_moe(dense) is None and engine.gguf_moe(gguf(tmp_path / "z.gguf")) is None
    monkeypatch.setattr(engine, "model_size", lambda p: 20e9)
    monkeypatch.setattr(engine.psutil, "virtual_memory", lambda: SimpleNamespace(available=200e9))
    monkeypatch.setattr(engine, "gpu_free_bytes", lambda: 30e9)
    assert engine.placement(moe) == ("gpu", "", False)  # încape pe placă
    monkeypatch.setattr(engine, "gpu_free_bytes", lambda: 7e9)
    where, txt, load_ram = engine.placement(moe)
    assert where == "moe" and "8/128" in txt and load_ram
    assert engine.placement(dense)[0] == "dens"
    monkeypatch.setattr(engine.psutil, "virtual_memory", lambda: SimpleNamespace(available=10e9))
    assert engine.placement(moe)[2] is False  # RAM prea puțin: rămâne mmap


def test_llamacpp_load_mode_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(app_manager, "_llamacpp_find", lambda: "/x/llama-server")
    monkeypatch.setattr(app_manager, "_llamacpp_best_device", lambda exe, env, gpus="auto": "CUDA0")
    monkeypatch.setitem(app_manager.LLAMA_OPTS, "load", "none")
    cmd, _ = app_manager._llamacpp_start(str(tmp_path / "m.gguf"))
    assert cmd[cmd.index("--load-mode") + 1] == "none"
    monkeypatch.setitem(app_manager.LLAMA_OPTS, "load", "")
    assert "--load-mode" not in app_manager._llamacpp_start(str(tmp_path / "m.gguf"))[0]


def test_fast_fp16():
    assert not engine.fast_fp16((6, 1)) and not engine.fast_fp16((5, 2))  # Quadro P5000, Maxwell
    assert engine.fast_fp16((6, 0)) and engine.fast_fp16((7, 5)) and engine.fast_fp16((8, 9))


def test_recommend_big_moe(monkeypatch):
    from datetime import datetime, timezone
    from hflab import local, recommend
    monkeypatch.setattr(local, "_MEM", {"vram": 16 * 2 ** 30, "ram": 256 * 2 ** 30})
    now = datetime.now(timezone.utc)

    def m(id_, params, arch="qwen3moe", dl=100):
        return SimpleNamespace(id=id_, gguf={"total": params, "architecture": arch}, downloads=dl, last_modified=now,
                               tags=[], pipeline_tag="text-generation")
    assert recommend.active_params("x/Qwen3-30B-A3B-GGUF", "qwen3moe", 30e9) == 3e9
    assert recommend.active_params("x/gpt-oss-120b-GGUF", "gpt-oss", 117e9) == 5.1e9
    assert recommend.active_params("x/Llama-70B-GGUF", "llama", 70e9) == 70e9
    models = [m("a/Qwen3-30B-A3B-GGUF", 30e9, dl=900), m("b/Qwen3-235B-A22B-GGUF", 235e9, dl=50),
              m("c/Dense-70B-GGUF", 70e9, arch="llama", dl=9999), m("d/Huge-1T-A40B-GGUF", 400e9)]
    rec = recommend.recommend(models=models)
    big = [r for row, r in rec if row[0] == recommend.BIG_CAT]
    assert big == ["b/Qwen3-235B-A22B-GGUF", "a/Qwen3-30B-A3B-GGUF"]  # întâi cel mai mare; fără dens 70B / 40B activi
    assert "22.0B activi" in [row for row, r in rec if r == big[0]][0][2]


def test_profile_mare():
    assert engine.PROFILES["mare"]["numa"] and engine.PROFILES["mare"]["ngl"] == -1
    assert "mare" in [v for _, v in engine.PROFILE_CHOICES]


# ----------------------------------------------------------------------------- chat ca la Claude / ChatGPT + memorie
@pytest.fixture(autouse=True)
def _memory_file(tmp_path, monkeypatch):
    """Testele nu ating memoria reală (memorie.json)."""
    from hflab import memory
    monkeypatch.setattr(memory, "FILE", tmp_path / "memorie.json")


def test_memory_add_block_and_table():
    from hflab import memory
    assert memory.block() == "" and memory.with_memory("Sys", True) == "Sys"
    assert memory.add("Lucrez pe Linux Mint.") == "Lucrez pe Linux Mint"
    assert memory.add("lucrez pe linux mint") == ""  # există deja
    assert memory.add("x") == ""
    memory.add("Prefer răspunsuri scurte", src="chat")
    assert "- Lucrez pe Linux Mint" in memory.with_memory("Sys", True)
    assert memory.with_memory("Sys", False) == "Sys"
    rows = memory.table()
    assert rows[1][:3] == [True, "Prefer răspunsuri scurte", "din chat"]
    rows[0][0] = False  # dezactivat
    rows[1][1] = ""  # golit = șters
    assert memory.save_table(rows) == (1, 1)
    assert memory.block() == ""  # singurul rămas e dezactivat
    assert memory.table()[0][:2] == [False, "Lucrez pe Linux Mint"]


def test_memory_delete_one_row():
    from hflab import memory
    for text in ("Lucrez pe Linux", "Prefer Python", "Am un Dell"):
        memory.add(text)
    rows = memory.table()
    assert memory.find(["", ""]) is None and memory.find(None) is None  # rând gol, abia adăugat în tabel
    key = memory.find(rows[1])["id"]
    rows[2][1] = "Am un Dell T7910"  # modificare încă nesalvată pe alt rând
    assert memory.remove(key) == "Prefer Python" and memory.remove(key) == ""
    assert [r[1] for r in memory.table()] == ["Lucrez pe Linux", "Am un Dell"]
    left = memory.without(rows, "Prefer Python")
    assert [r[1] for r in left] == ["Lucrez pe Linux", "Am un Dell T7910"]
    assert memory.save_table(left) == (2, 0)
    assert memory.without([], "ceva") == memory.table()


def test_memory_remember_and_proposals():
    from hflab import memory
    assert memory.remember_request("Ține minte că lucrez pe un Dell T7910") == "lucrez pe un Dell T7910"
    assert memory.remember_request("reține: prefer Python") == "prefer Python"
    assert memory.remember_request("Ține minte că prefer răspunsuri scurte. Care e ora?") == "prefer răspunsuri scurte"
    assert memory.remember_request("Ce ții minte despre mine?") is None
    assert memory.parse_proposals("1. Lucrează pe Linux.\n- Are un HDD extern\nIată lista:\nNIMIC") == [
        "Lucrează pe Linux", "Are un HDD extern"]
    api = [{"role": "user", "content": "Am Linux"}, {"role": "assistant", "content": "Ok"}]
    got = memory.propose_from(api, lambda msgs: "- Folosește Linux\n- Folosește Linux")
    assert got == ["Folosește Linux"] and memory.table() == []
    pid = memory.pending_choices()[0][1]
    assert memory.resolve_pending([pid], keep=True) == 1
    assert memory.table()[0][1] == "Folosește Linux" and memory.pending_choices() == []
    assert memory.propose_from([], lambda m: "x") == []


def test_chat_sidebar_title_search_rename_delete(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    a = chat.save_chat(None, [{"role": "user", "content": "Cum fac backup la HDD cu rsync zilnic, automat?"},
                              {"role": "assistant", "content": "Cu un timer systemd."}], "")
    b = chat.save_chat(None, [{"role": "user", "content": "Rețetă de pâine"},
                              {"role": "assistant", "content": "Făină, apă"}], "")
    labels = dict((v, k) for k, v in chat.sidebar_choices())
    assert labels[a].startswith("Cum fac backup la HDD cu rsync zilnic, automat? · ") and "azi" in labels[a]
    assert [v for _, v in chat.sidebar_choices("systemd")] == [a]  # caută și în mesaje
    chat.chat_rename(a, "Backup HDD")
    chat.save_chat(a, [{"role": "user", "content": "alt text"}], "")  # titlul rămâne
    assert chat._read(a)["title"] == "Backup HDD"
    assert chat.sidebar_open(a)[5] == "Backup HDD"
    session = {}
    first = chat.sidebar_delete(b, "", session)
    assert "din nou" in first[1] and (tmp_path / f"{b}.json").exists()
    assert "din nou" in chat.sidebar_delete(b, "", {})[1]
    assert chat.sidebar_delete(b, "", session)[2:] == ([], [], None) and not (tmp_path / f"{b}.json").exists()
    now = dt.datetime(2026, 12, 21, 12, 0)
    assert chat.when("2026-12-21 09:05:00", now) == "azi 09:05"
    assert chat.when("2026-12-20 23:00:00", now) == "ieri 23:00"
    assert chat.when("2026-12-18 10:00:00", now) == "vin 18.12"
    assert chat.when("2026-01-02 10:00:00", now) == "02.01.2026"


def test_chat_memory_stop_and_compaction(tmp_path, monkeypatch):
    from hflab import memory
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    for k, v in dict(task="text-generation", kind="openai", vision=False, ctx=600).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    memory.add("Numele meu e Ion")
    seen = []

    def fake_stream(messages, *args):
        seen.append(messages)
        if "Rezumă discuția" in str(messages[-1]["content"]):
            yield "Rezumat scurt.", 3, 0.1
            return
        for i in range(5):
            if i == 2:
                chat.request_stop()
            yield "cuvânt " * (i + 1), i + 1, 0.1
    monkeypatch.setattr(chat._engine, "stream_generate", fake_stream)
    old = [m for i in range(6) for m in ({"role": "user", "content": f"întrebare {i} " + "x" * 300},
                                         {"role": "assistant", "content": "răspuns " + "y" * 300})]
    final = list(chat.chat_fn("Ține minte că prefer Python", [], old, None, "Sys", 64, .3, .9))[-1]
    history, _, stats, api, cid = final
    main = seen[-1]
    assert main[0]["role"] == "system" and "Numele meu e Ion" in main[0]["content"]
    assert api[0]["content"].startswith(chat.SUMMARY_TAG) and len(api) == 2 + 4 + 2  # rezumat + 2 schimburi + nou
    assert "rezumate" in stats and "oprit" in stats and "am reținut" in stats
    assert history[-1]["content"] == "cuvânt cuvânt "  # oprit: al treilea pas nu mai ajunge în chat
    assert "prefer Python" in memory.with_memory("", True)
    d = chat._read(cid)
    assert d["summary"].startswith(chat.SUMMARY_TAG) and d["use_memory"] is True
    # fără memorie: instrucțiunile rămân doar cele ale conversației
    list(chat.chat_fn("salut", [], [], None, "Sys", 64, .3, .9, False))
    assert seen[-1][0]["content"] == "Sys"


def test_chat_retry_and_edit(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    for k, v in dict(task="text-generation", kind="openai", vision=False, ctx=8192).items():
        monkeypatch.setitem(chat.MODEL, k, v)
    seen = []

    def fake_stream(messages, *args):
        seen.append(messages)
        yield f"r{len(seen)}", 1, 0.1
    monkeypatch.setattr(chat._engine, "stream_generate", fake_stream)
    h = [{"role": "user", "content": "unu"}, {"role": "assistant", "content": "A"},
         {"role": "user", "content": "doi"}, {"role": "assistant", "content": "B"}]
    out = list(chat.retry_inplace(h, [], "x", "", 32, .3, .9))[-1]
    assert [m["content"] for m in out[0]] == ["unu", "A", "doi", "r1"]
    assert [m["content"] for m in seen[-1]] == ["unu", "A", "doi"]
    evt = SimpleNamespace(index=0, value="UNU")
    out = list(chat.edit_message(h, [], "x", "", 32, .3, .9, True, "local", "", True, evt))[-1]
    assert [m["content"] for m in out[0]] == ["UNU", "r2"]
    with pytest.raises(Exception):
        list(chat.edit_message(h, [], "x", "", 32, .3, .9, True, "local", "", True, SimpleNamespace(index=9, value="no")))


def test_auto_title_cuts_on_word():
    assert chat.auto_title("unu doi trei patru cinci șase șapte opt nouă zece unsprezece") == \
        "unu doi trei patru cinci șase șapte opt nouă…"
    assert chat.auto_title("") == "Conversație"


def test_document_cards_scoped_search(tmp_path, monkeypatch):
    from hflab import rag
    from types import SimpleNamespace
    monkeypatch.setattr(rag, "KB_DIR", tmp_path / "kb")
    monkeypatch.setattr(rag.Embedder, "embed", _fake_embed)
    monkeypatch.setattr(rag.Embedder, "best", staticmethod(lambda: rag.Embedder("test:fake")))
    name = "Test documente"
    rag.ui_create(name)
    docs = ["<contract>.txt", "ghid.md"]
    for doc in docs:
        (tmp_path / doc).write_text("Informații despre contract și concediu. " * 10)
    result = rag.ui_add(name, [str(tmp_path / d) for d in docs], "")
    assert result[4].count('class="docCard"') == 2
    assert "<contract>" not in result[4]
    library, selected, label, _ = rag.select_document(name, SimpleNamespace(doc=docs[0]))
    assert selected == docs[0] and "&lt;contract&gt;" in label
    assert {hit[2]["doc"] for hit in rag.KB(name).search("contract", document=selected)} == {selected}
    assert len(rag.KB(name).search("contract")) == 2
    assert rag.ui_remove_doc(name, selected)[4].count('class="docCard"') == 1


def test_webui_instances(monkeypatch):
    from hflab import webui
    outs = {"ps": "aurora-ai\tghcr.io/open-webui/open-webui:main-slim\t0.0.0.0:3002->8080/tcp, [::]:3002->8080/tcp\n"
                  "web\tnginx\t0.0.0.0:80->80/tcp\n"
                  "client\tghcr.io/open-webui/open-webui:v0.13\t127.0.0.1:3100->8080/tcp\n",
            "inspect": "PORT=8080\nOLLAMA_BASE_URL=http://host.docker.internal:11434\n"}
    monkeypatch.setattr(webui.subprocess, "run", lambda cmd, **k: SimpleNamespace(
        stdout=outs["ps" if cmd[1] == "ps" else "inspect"]))
    monkeypatch.setattr(webui, "_looks_like_webui", lambda url: False)
    monkeypatch.setattr(webui._prefs, "get", lambda k, d=None: "http://127.0.0.1:3100")
    got = webui.instances(refresh=True)
    assert [(f["name"], f["port"], f["public"], f["ollama"]) for f in got] == [
        ("aurora-ai", 3002, True, "Ollama"), ("client", 3100, False, "Ollama")]
    assert webui.current_url() == "http://127.0.0.1:3100"  # alegerea din Setări
    monkeypatch.setattr(webui._prefs, "get", lambda k, d=None: "http://127.0.0.1:9999")
    assert webui.current_url() == "http://127.0.0.1:3002"  # aleasa nu mai rulează → prima
    assert "doar local" in webui.choices()[1][0]


def test_webui_bridge_forwards_and_503(monkeypatch, tmp_path):
    import http.server
    import socket
    import threading
    import httpx
    from hflab import webui
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"data":[{"id":"model-hflab"}]}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(webui, "LLAMA_PORT", port)
    monkeypatch.setattr(webui, "docker_ip", lambda: "127.0.0.2")
    monkeypatch.setattr(webui._prefs, "put", lambda k, v: None)
    try:
        assert webui.bridge_toggle(True).startswith("🟢")
        assert httpx.get(f"http://127.0.0.2:{port}/v1/models", timeout=3).json()["data"][0]["id"] == "model-hflab"
        srv.shutdown()
        srv.server_close()
        assert httpx.get(f"http://127.0.0.2:{port}/v1/models", timeout=3).status_code == 503
    finally:
        assert webui.bridge_toggle(False).startswith("⚪")
    monkeypatch.setattr(webui, "docker_ip", lambda: None)
    assert "docker0" in webui.bridge_start()
    webui.BRIDGE["error"] = ""


def test_llamacpp_alias_short_name(monkeypatch, tmp_path):
    monkeypatch.setattr(app_manager, "_llamacpp_find", lambda: "/x/llama-server")
    monkeypatch.setattr(app_manager, "_llamacpp_best_device", lambda exe, env, gpus="auto": None)
    cmd, _ = app_manager._llamacpp_start(str(tmp_path / "Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf"))
    assert cmd[cmd.index("--alias") + 1] == "Qwen4-35B-A3B-UD-Q4_K_M"
import hflab.dialog as D
def test_dialog_messages_roles_and_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DIALOG_DIR", tmp_path / "dlg"); monkeypatch.setattr(D, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(D, "NOTES_FILE", tmp_path / "notes.json")
    d = D.new_dialog({"A": {"role": "Profesor", "persona": "răbdător"}, "B": {"role": "Elev", "persona": ""},
                      "subject": "fracții", "goal": "", "length": "scurtă", "first": "A"})
    assert D.next_side(d) == "A"
    d["turns"] += [{"who": "A", "text": "Ce e 1/2?"}, {"who": "B", "text": "Jumătate."},
                   {"who": "user", "text": "Mai greu!"}, {"who": "A", "text": "Dar 3/4?"}]
    assert D.next_side(d) == "B"
    ma = D.messages_for(d, "A")
    assert [m["role"] for m in ma] == ["system", "user", "assistant", "user", "assistant"]
    assert "Elev: Jumătate." in ma[3]["content"] and "[Moderator]: Mai greu!" in ma[3]["content"]
    mb = D.messages_for(d, "B")
    assert [m["role"] for m in mb] == ["system", "user", "assistant", "user"]
    assert D.clean_reply("Elev: Da.\nProfesor: bine", d, "B") == "Da."
    # caiet
    D.notes_add("Profesor", ["Elevul confundă numărătorul", "elevul confundă numărătorul."])
    assert len(D.notes_for("profesor ")) == 1 and "Caietul tău" in D.system_for(d, "A")
    assert "Caietul" not in D.system_for(d, "A", with_notes=False)
    assert D.parse_lines("1. Unu\n- Doi\nNIMIC\nTitlu:") == ["Unu", "Doi"]
    # date de antrenare: doar 👍
    D.save_dialog(d)
    d, msg = D.rate(d, 3, True)
    d, _ = D.rate(d, 1, False)
    assert "1 exemple" in msg
    ex = [json.loads(x) for x in (tmp_path / "data/toate.jsonl").read_text().splitlines()]
    assert ex[0]["messages"][-1] == {"role": "assistant", "content": "Dar 3/4?"} and "Caiet" not in ex[0]["messages"][0]["content"]
    assert (tmp_path / "data/rol_profesor.jsonl").exists()
    assert D.rate(d, 2, True)[1].startswith("Se notează doar")
    chat = D.to_chat(d)
    assert chat[0]["role"] == chat[1]["role"] == "assistant" and chat[2]["role"] == "user" and "moderator" in chat[2]["content"]


def test_dialog_web_search_turns(tmp_path, monkeypatch):
    import hflab.websearch as W
    monkeypatch.setattr(D, "DIALOG_DIR", tmp_path / "dlg")
    monkeypatch.setattr(D, "NOTES_FILE", tmp_path / "notes.json")
    assert W.asked("Bun.\nCAUTĂ: prețul RTX 5090\n", complete=True) == "prețul RTX 5090"
    assert W.asked("a\nCaută: pre", complete=True) is None and W.asked("**CAUTĂ:** x y") == "x y"
    monkeypatch.setattr(W, "research", lambda q: (f"Rezultate pentru {q}: psutil 7.2.2",
                                                    [{"title": "psutil", "url": "https://psutil.io/", "snippet": ""}]))
    base = {"A": {"role": "Reporter", "persona": ""}, "B": {"role": "Expert", "persona": ""},
            "subject": "psutil", "goal": "", "length": "scurtă", "first": "A"}
    d = D.new_dialog({**base, "web": "local"})
    assert "Nu ai acces la internet" in D.system_for(d, "A")
    with pytest.raises(D.gr.Error):
        D.moderate(d, "caută: psutil")
    chat, _, d = D.moderate(d, "caută: psutil", "internet")
    assert d["turns"][-1]["who"] == "web" and "CAUTĂ:" in D.system_for(d, "A")
    assert "Căutare" in chat[-1]["content"] and "psutil.io" in chat[-1]["content"]
    m = D.messages_for(d, "A")
    assert "[Căutare pe internet cerută de moderator]" in m[-1]["content"] and "7.2.2" in m[-1]["content"]
    assert D.rate(d, 0, True)[1].startswith("Se notează doar")


def test_lora_data_import_preview_and_masking(tmp_path, monkeypatch):
    import hflab.lora as L
    from hflab import lora_train as T
    monkeypatch.setattr(L, "UPLOAD_DIR", tmp_path / "up")
    monkeypatch.setattr(L, "DATA_DIR", tmp_path)
    src = tmp_path / "qa.txt"
    src.write_text("Cine ești?\tSunt Zmeura.\nCât fac 2+2?|||Patru.\nrând fără răspuns\n")
    assert "2 exemple" in L.import_file(str(src)) and "1 rânduri ignorate" in L.import_file(str(src))
    alp = tmp_path / "alpaca.jsonl"
    alp.write_text(json.dumps({"instruction": "Tradu", "input": "cat", "output": "pisică"}) + "\n")
    L.import_file(str(alp))
    f = tmp_path / "up" / "alpaca.jsonl"
    assert json.loads(f.read_text())["messages"][0]["content"] == "Tradu\n\ncat"
    assert "Doar 1 răspunsuri diferite" in L.preview([str(f)])
    assert len(L.data_choices()) == 3  # alpaca.jsonl sursă + cele 2 importate

    class Tok:  # tokenizer de jucărie: un token pe caracter
        def apply_chat_template(self, msgs, add_generation_prompt=False, tokenize=False):
            return "".join(f"<{m['role']}>{m['content']}" for m in msgs) + ("<assistant>" if add_generation_prompt else "")

        def __call__(self, text, add_special_tokens=False):
            return {"input_ids": [ord(c) for c in text]}
    msgs = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}]
    ids, lab = T.encode(Tok(), msgs, 100)
    assert "".join(chr(i) for i, l in zip(ids, lab) if l != -100) == "yo"
    ids, lab = T.encode(Tok(), msgs, 5)  # tăiat din stânga: răspunsul rămâne
    assert len(ids) == 5 and "".join(chr(x) for x in lab if x != -100) == "yo"


def test_backup_export_restore_roundtrip(tmp_path, monkeypatch):
    import zipfile
    import hflab.backup as B
    monkeypatch.setattr(B, "BASE", tmp_path)
    monkeypatch.setattr(B, "EXPORT_DIR", tmp_path / "exporturi")
    (tmp_path / "memorie.json").write_text('{"items": [1]}')
    (tmp_path / "dialoguri").mkdir()
    (tmp_path / "dialoguri" / "d1.json").write_text("{}")
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "big.gguf").write_text("x")
    assert set(B.default_selection()) == {"memorie.json", "dialoguri"}
    f, msg = B.export(B.default_selection())
    assert "2 fișiere" in msg and "models/big.gguf" not in zipfile.ZipFile(f).namelist()
    (tmp_path / "memorie.json").write_text('{"items": []}')
    with pytest.raises(B.gr.Error):
        B.restore(f, False)
    with zipfile.ZipFile(f, "a") as z:  # căi periculoase: ignorate
        z.writestr("../evil.txt", "x")
        z.writestr("hflab/ui.py", "x")
    out = B.restore(f, True)
    assert "2 fișiere" in out and json.loads((tmp_path / "memorie.json").read_text()) == {"items": [1]}
    assert not (tmp_path.parent / "evil.txt").exists() and not (tmp_path / "hflab").exists()
    assert len(list((tmp_path / "exporturi").glob("*.zip"))) == 2  # + copia de siguranță


def test_dialog_judge_size_goal_and_summary_context():
    d = D.new_dialog({"A": {"role": "Client", "persona": ""}, "B": {"role": "Consultant", "persona": ""},
                      "subject": "nume", "goal": "un nume final", "length": "scurtă", "first": "A"})
    assert D.model_size("srv::u::qwen3.5:9b") == 9 and D.model_size("srv::u::aurora:latest") == 0
    ch = [("a", "srv::u::aurora:latest"), ("b", "srv::u::qwen3.5:9b"), ("c", "srv::u::qwen2.5-coder:7b")]
    assert D.default_pair(ch)[2] == "srv::u::qwen3.5:9b"
    assert D.DONE in D.system_for(d, "A")
    d["turns"] += [{"who": "A", "text": "x"}, {"who": "summary", "text": "REZUMAT-SECRET"}]
    assert not any("REZUMAT-SECRET" in m["content"] for m in D.messages_for(d, "B"))
    assert "Rezumat" in D.to_chat(d)[-1]["content"]
    d2 = D.new_dialog({**{k: d[k] for k in ("A", "B", "subject", "length", "first")}, "goal": ""})
    assert D.DONE not in D.system_for(d2, "A")


def test_lora_recommend_fits_and_default_prompts(tmp_path):
    import hflab.lora as L
    assert L.fits(1.5, 8.0, 2) and not L.fits(3.1, 8.0, 2)
    assert L.fits(1.5, 16.0, 4) and not L.fits(3.1, 16.0, 4)  # P5000 în fp32
    job = tmp_path / "job"
    job.mkdir()
    data = tmp_path / "d.jsonl"
    data.write_text(json.dumps({"messages": [{"role": "user", "content": "Cine ești?"},
                                             {"role": "assistant", "content": "Zmeura"}]}) + "\n")
    (job / "job.json").write_text(json.dumps({"data": [str(data)], "base": "x", "name": "t"}))
    qs = L.default_prompts(str(job)).splitlines()
    assert qs[0] == "Cine ești?" and qs[1:] == L.GENERAL_CHECK
    from hflab import lora_train as T
    assert not set(L.GENERAL_CHECK) & set(T.GENERAL)  # verificarea folosește întrebări nevăzute la antrenare


def test_lora_engine_choice_and_unsloth_job(tmp_path, monkeypatch):
    import hflab.lora as L
    monkeypatch.setattr(L, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(L, "gpu_cc", lambda: (6, 1))  # P5000
    ok, why = L.unsloth_supported()
    assert not ok and "Standard" in why
    monkeypatch.setattr(L, "unsloth_python", lambda: None)
    assert L.engine_choices()[1] == "peft"
    with pytest.raises(L.gr.Error):  # Unsloth cerut, dar neinstalat: nicio antrenare, niciun folder gol
        L.start("/m", ["/d.jsonl"], "x", "Normal", 1, 256, 1, 1, False, True, "unsloth")
    assert not (tmp_path / "jobs").exists()
    monkeypatch.setattr(L, "gpu_cc", lambda: (8, 9))
    monkeypatch.setattr(L, "unsloth_python", lambda: "/venv/bin/python")
    assert L.engine_choices()[1] == "unsloth"
    assert L.fits(7.6, 8.0, 2, q4=True) and not L.fits(7.6, 8.0, 2)


def test_auto_backup_due_run_and_prune(tmp_path, monkeypatch):
    import hflab.backup as B
    import hflab.prefs as P
    store = {"auto_backup": "zilnic", "auto_backup_keep": 2}
    monkeypatch.setattr(P, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(P, "put", lambda k, v: store.__setitem__(k, v))
    monkeypatch.setattr(B, "BASE", tmp_path)
    monkeypatch.setattr(B, "AUTO_DIR", tmp_path / "exporturi" / "automate")
    (tmp_path / "memorie.json").write_text("{}")
    monkeypatch.setattr(B, "default_selection", lambda: ["memorie.json"])
    assert B.auto_due()  # niciun backup încă
    for _ in range(3):
        B.auto_run()
    assert len(B.auto_list()) == 2  # păstrez doar ultimele 2
    assert not B.auto_due()
    assert B.auto_due(now=time.time() + 86400)
    assert "oprit" in B.auto_save("oprit", 3) and not B.auto_due(now=time.time() + 10 ** 7)


def test_clean_data_and_health_summary(tmp_path, monkeypatch):
    import json as _j
    import hflab.lora as L
    import hflab.lora_train as T
    monkeypatch.setattr(L, "DATA_DIR", tmp_path)
    ex = lambda q, a: _j.dumps({"messages": [{"role": "user", "content": q}, {"role": "assistant", "content": a}]})
    f = tmp_path / "toate.jsonl"
    f.write_text("\n".join([ex("Salut?", "Bună! Cu ce te pot ajuta astăzi?"), ex("Salut?", "Bună!  Cu ce te pot ajuta astăzi?"),
                            ex("Și?", "Da."), ex("Gata?", "Am căzut de acord pe deplin. [GATA]"), "nu e json"]))
    path, rep = L.clean_data([str(f)])
    rows = [_j.loads(x) for x in open(path).read().splitlines()]
    assert len(rows) == 2 and "[GATA]" not in rows[1]["messages"][-1]["content"]
    assert "1 duplicate" in rep and "1 scurte" in rep and "1 invalide" in rep
    ok = [{"q": "a", "after": "x", "knew": True, "knows": True}]
    assert "păstrat" in T.check_summary(ok)
    assert "uitat 1 din 2" in T.check_summary(ok + [{"q": "b", "after": "zmeura", "knew": True, "knows": False}])
    assert not {q for q, _ in T.CHECKS} & set(T.GENERAL)


def test_strata_app_entry_start_command_and_choices(monkeypatch):
    import app_manager as A
    import hf_apps as H
    import hflab.servers as S
    assert H.SERVER_PRESETS["Strata"].endswith(":8180/v1")  # nu 8080: acolo e llama.cpp
    monkeypatch.setattr(A, "_strata_find", lambda: "/x/strata")
    cmd, _ = A.APPS["strata"]["start"]("strata::qwen36::UD-Q4_K_XL")
    assert cmd[:6] == ["/x/strata", "launch", "--family", "qwen36", "--model", "UD-Q4_K_XL"]
    assert "--port" in cmd and cmd[cmd.index("--port") + 1] == "8180" and "--no-tui" in cmd
    assert cmd[cmd.index("--access") + 1] == "local"
    assert all(v.startswith("strata::") for _, v in A.strata_model_choices())
    assert any(v.startswith("strata::") for _, v in S.mgr_model_choices())


def test_dialog_no_think_for_strata():
    import hflab.dialog as D
    assert D.no_think("http://127.0.0.1:8180/v1") == {"reasoning_effort": "none"}
