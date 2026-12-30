"""O placă video care nu răspunde: mesaj clar, o singură dată, fără să oprească paginile."""
import subprocess

import pytest

from hflab import check, gpu, hud, local, status


@pytest.fixture
def smi(monkeypatch):
    state = {"calls": 0, "result": subprocess.CompletedProcess([], 0, "", "")}
    monkeypatch.setattr(gpu, "_BAD", {"until": 0.0, "text": "", "said": ""})
    monkeypatch.setattr(local, "_MEM", {})

    def run(cmd, **kw):
        state["calls"] += 1
        if isinstance(state["result"], Exception):
            raise state["result"]
        return state["result"]
    monkeypatch.setattr(gpu.subprocess, "run", run)
    return state


BROKEN = subprocess.CompletedProcess([], 18, "Failed to initialize NVML: Driver/library version mismatch\nNVML library version: 595.112\n", "")


def test_updated_driver_asks_for_a_restart_once(smi, capsys):
    smi["result"] = BROKEN
    assert "sample" in hud.telemetry() and status.gpu_mem() is None and gpu.memory() is None
    assert smi["calls"] == 1  # nu mai întreabă placa la fiecare 3 secunde
    assert "Repornește calculatorul" in status.status_html()
    gpu._BAD["until"] = 0
    hud.telemetry()
    assert smi["calls"] == 2 and capsys.readouterr().err.count("Repornește") == 1


def test_card_comes_back(smi):
    smi["result"] = BROKEN
    assert local.mem_totals()[0] == 0 and not local._MEM  # nu ține minte că placa ar lipsi
    gpu._BAD["until"] = 0
    smi["result"] = subprocess.CompletedProcess([], 0, "8188\n", "")
    assert local.mem_totals()[0] == 8188 * 1024 ** 2 and not gpu.problem()


def test_missing_values_and_no_card(smi):
    smi["result"] = subprocess.CompletedProcess([], 0, "12, 100, 8188, 45, [N/A]\n", "")
    assert "&quot;watts&quot;: null" in hud.telemetry() and "&quot;GPU&quot;: 12.0" in hud.telemetry()
    smi["result"] = FileNotFoundError()
    assert gpu.query("memory.free") == [] and gpu.problem() == ""


def test_check_does_not_ask_to_reinstall_the_driver(monkeypatch):
    monkeypatch.setattr(check, "_run", lambda *a, **k: BROKEN)
    with pytest.raises(RuntimeError) as error:
        check._cards()
    found = check.judge({"slots": 1, "errors": {"cards": f"RuntimeError: {error.value}"[:200]}, "torch": {"error": "x"}})
    driver = [r for r in found if r[1] == "Driver NVIDIA"]
    assert len(driver) == 1 and driver[0][3].startswith("Repornește calculatorul")
