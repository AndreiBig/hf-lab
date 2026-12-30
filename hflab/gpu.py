"""Citirea plăcii NVIDIA prin nvidia-smi, într-un singur loc. O placă care nu răspunde nu oprește nimic în aplicație."""
import subprocess
import sys
import time

RETRY = 30  # secunde până la o nouă încercare, cât timp placa nu răspunde
_BAD = {"until": 0.0, "text": "", "said": ""}
MISMATCH = ("Driverul NVIDIA a fost actualizat, dar cel vechi încă rulează. Repornește calculatorul; "
            "până atunci placa video poate să nu fie folosită.")


def explain(output):
    """Mesajul nvidia-smi, pe înțeles."""
    text = (output or "").strip()
    if "version mismatch" in text.lower():
        return MISMATCH
    if "communicate with the nvidia driver" in text.lower():
        return "Driverul NVIDIA nu este pornit. Repornește calculatorul; dacă nu ajută, reinstalează driverul."
    return "Placa video nu răspunde" + (f": {text.splitlines()[0][:160]}" if text else ".")


def _failed(text):
    _BAD.update(until=time.time() + RETRY, text=text)
    if text and text != _BAD["said"]:  # o singură dată în jurnal, nu la fiecare 3 secunde
        _BAD["said"] = text
        print(f"HF Lab: {text}", file=sys.stderr, flush=True)
    return []


def query(fields, index=None, timeout=5):
    """[[valoare, …], …], un rând pentru fiecare placă; [] fără placă sau dacă nu răspunde."""
    if time.time() < _BAD["until"]:
        return []
    cmd = ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"]
    if index is not None:
        cmd.insert(1, f"--id={index}")
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return _failed("")  # calculator fără NVIDIA: nu e o problemă
    except subprocess.TimeoutExpired:
        return _failed("Placa video răspunde prea greu.")
    except OSError as error:
        return _failed(f"Nu pot porni nvidia-smi: {error}")
    if done.returncode:
        return _failed(explain(done.stdout + done.stderr))
    _BAD.update(until=0.0, text="", said="")
    return [[value.strip() for value in line.split(",")] for line in done.stdout.splitlines() if line.strip()]


def problem():
    """De ce nu se vede placa, sau gol dacă totul e bine (ori nu există placă)."""
    return _BAD["text"]


def number(value):
    """„[N/A]” și restul valorilor lipsă devin None."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def memory(what="free"):
    """Memoria tuturor plăcilor, în octeți; None dacă nu se poate citi."""
    values = [number(row[0]) for row in query(f"memory.{what}")]
    values = [v for v in values if v is not None]
    return sum(values) * 1024 ** 2 if values else None
