"""Verificarea calculatorului, cu un Dell T7910 simulat (Quadro P5000, două procesoare, 256 GB RAM)."""
import copy

import pytest

from hflab import check

DELL = {
    "errors": {}, "slots": 1, "ollama": "0.40.21", "docker": "ok",
    "cards": [{"name": "Quadro P5000", "driver": "580.95.05", "cc": [6, 1], "total": 16.0, "free": 15.5}],
    "torch": {"version": "2.14.1+cu126", "cuda": "12.6", "archs": ["sm_50", "sm_60"], "available": True,
              "cards": [{"name": "Quadro P5000", "ok": True, "ms": 1.2}]},
    "llama": {"exe": True, "runs": True, "version": "b13554", "variant": "cuda-12.8", "wanted": "cuda-12.8",
              "devices": ["CUDA0 Quadro P5000"]},
    "llama_python": {"code": 0, "version": "0.3.38"},
    "cpu": {"name": "Xeon E5-2690 v4", "sockets": 2, "cores": 28, "avx2": True, "nodes": 2, "ram": 251.0, "ram_free": 240.0},
    "files": {"free": 900.0, "lost": [], "ffmpeg": True},
}


@pytest.fixture
def dell():
    return copy.deepcopy(DELL)


def by_title(facts):
    return {row[1]: row for row in check.judge(facts)}


def test_healthy_dell_has_nothing_to_repair(dell):
    rows = by_title(dell)
    assert not [r for r in rows.values() if r[0] in ("bad", "warn")]
    assert "2.14" in rows["PyTorch"][2]
    assert "580" in rows["Placă și driver"][2] and "NUMA" in rows["Procesor"][2]
    assert rows["Unsloth"][0] == "info" and rows["Strata"][0] == "info"
    assert "1.5B" in rows["Antrenare"][2]  # în fp32
    assert check.headline(list(rows.values())) == "Totul merge pe acest calculator"


def test_wrong_pytorch_is_found_by_the_real_computation(dell):
    dell["torch"].update(version="2.11.0+cu128", cards=[{
        "name": "Quadro P5000", "error": "CUDA error: no kernel image is available for execution on the device"}])
    rows = by_title(dell)
    assert rows["PyTorch"][0] == "bad" and rows["PyTorch"][3].endswith("/cu126")
    assert "Antrenare" not in rows  # nu promite ce nu poate merge
    dell["torch"]["cards"][0]["error"] = "CUDA out of memory. Tried to allocate 4 MiB"
    assert by_title(dell)["PyTorch"][0] == "warn"
    dell["torch"] = {"error": "ModuleNotFoundError: No module named 'torch'"}
    assert by_title(dell)["PyTorch"][3].endswith("/cu126")


def test_driver_problems(dell):
    old = copy.deepcopy(dell)
    old["cards"][0]["driver"] = "470.256.02"
    assert by_title(old)["Placă și driver"][0] == "bad"
    dell.update(cards=[], torch={"version": "2.14.1+cu126", "available": False, "cards": []})
    rows = by_title(dell)  # placa montată, dar nevăzută de driver
    assert rows["Driver NVIDIA"][0] == "bad" and "580" in rows["Driver NVIDIA"][3]
    dell["slots"] = 0
    assert not [r for r in check.judge(dell) if r[0] == "bad"]  # fără placă totul poate merge pe procesor


def test_llama_variant_copied_from_a_newer_computer(dell):
    dell["llama"]["variant"] = "cuda-13.5"
    assert by_title(dell)["llama.cpp"][0] == "bad"
    dell["llama"].update(variant="cuda-12.8", devices=[])
    assert "nu vede placa" in by_title(dell)["llama.cpp"][2]


def test_failed_reading_does_not_stop_the_rest(monkeypatch):
    def boom():
        raise OSError("nu se poate citi")
    for name in ("_cards", "_slots", "_torch", "_llama", "_llama_python", "_ollama", "_cpu", "_files", "_docker"):
        monkeypatch.setattr(check, name, boom)
    rows = check.judge(check.collect())
    assert any("neterminată" in r[1] for r in rows) and any(r[1] == "PyTorch" and r[0] == "bad" for r in rows)


def test_report_is_escaped_and_hides_the_home_folder(dell):
    dell["files"]["lost"] = [str(check.Path.home() / "<b>modele")]
    dell["torch"] = {"error": "x"}
    rows = check.judge(dell)
    assert rows[0][0] == "bad"  # întâi ce trebuie reparat
    text, page = check.as_text(rows), check.as_html(rows)
    assert str(check.Path.home()) not in text + page and "~/<b>modele" in text
    assert "<b>modele" not in page and "<code>.venv/bin/python" in page


def test_downloads_work_when_github_api_is_limited(monkeypatch):
    import httpx

    import app_manager as m
    base = "https://github.com/ggml-org/llama.cpp/releases"
    name = "llama-b20-bin-ubuntu-cuda-12.8-x64.tar.gz"
    pages = {base + "/expanded_assets/b19": (404, ""), base + "/latest": (302, ""), base + "/expanded_assets/v1": (200, "fără fișiere"),
             base + ".atom": (200, f'<link href="{base}/tag/b20"/><link href="{base}/tag/b19"/>'),
             base + "/expanded_assets/b20": (200, f'<a href="/ggml-org/llama.cpp/releases/download/b20/{name}">')}

    def get(url, **kwargs):
        code, text = (403, "rate limit") if "api.github.com" in url else pages[url]
        return httpx.Response(code, text=text, headers={"location": base + "/tag/v1"} if code == 302 else {},
                              request=httpx.Request("GET", url))
    monkeypatch.setattr(m.httpx, "get", get)
    assert m.github_asset("ggml-org/llama.cpp", lambda n: "cuda-12.8" in n) == (f"{base}/download/b20/{name}", name, "b20")
    assert m.github_latest("ggml-org/llama.cpp") == "v1"
    with pytest.raises(RuntimeError):
        m.github_asset("ggml-org/llama.cpp", lambda n: False)
