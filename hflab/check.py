"""Verificarea calculatorului: ce merge aici, ce nu și cum se repară. Din Setări → Sistem sau, dacă aplicația nu pornește:
`.venv/bin/python -m hflab.check`. `collect` doar citește și face un calcul scurt pe placă; `judge` trage concluziile."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path

from . import gpu, sandbox

BASE = Path(__file__).resolve().parent.parent
TORCH = "https://download.pytorch.org/whl/"
LABEL = {"ok": "Merge", "warn": "Atenție", "bad": "De reparat", "info": "Bine de știut"}
MARK = {"ok": "✓", "warn": "!", "bad": "✗", "info": "i"}

# într-un proces separat: un PyTorch nepotrivit poate opri tot procesul, iar memoria plăcii se eliberează la final
PROBE = """
import json, time
out = {}
try:
    import torch
    out.update(version=torch.__version__, cuda=torch.version.cuda, archs=torch.cuda.get_arch_list(), cards=[])
    out["available"] = torch.cuda.is_available()
    for i in range(torch.cuda.device_count() if out["available"] else 0):
        card = {"name": torch.cuda.get_device_name(i)}
        try:
            x = torch.ones(1024, 1024, device=f"cuda:{i}")
            card["ok"] = float((x @ x)[0, 0]) == 1024.0
            t = time.time()
            for _ in range(20):
                y = x @ x
            torch.cuda.synchronize(i)
            card["ms"] = round((time.time() - t) * 50, 2)
        except Exception as e:
            card["error"] = str(e).strip().splitlines()[0][:300]
        out["cards"].append(card)
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:300]
print("HFLAB" + json.dumps(out))
"""


# ----------------------------------------------------------------------------- ce este pe calculator
def _run(cmd, timeout=20, env=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _cards():
    r = _run(["nvidia-smi", "--query-gpu=name,driver_version,compute_cap,memory.total,memory.free",
              "--format=csv,noheader,nounits"])
    if r and r.returncode:
        raise RuntimeError(gpu.explain(r.stdout + r.stderr))
    out = []
    for line in (r.stdout.splitlines() if r and r.returncode == 0 else []):
        try:
            name, driver, cc, total, free = [x.strip() for x in line.split(",")]
            out.append({"name": name, "driver": driver, "cc": [int(x) for x in cc.split(".")],
                        "total": float(total) / 1024, "free": float(free) / 1024})
        except ValueError:
            continue
    return out


def _slots():
    """Câte plăci video NVIDIA sunt montate, chiar dacă driverul nu le vede."""
    count = 0
    for d in Path("/sys/bus/pci/devices").glob("*"):
        try:
            count += (d / "vendor").read_text().strip() == "0x10de" and (d / "class").read_text().startswith("0x03")
        except OSError:
            continue
    return count


def _torch():
    r = _run([sys.executable, "-c", PROBE], timeout=90)
    if r is None:
        return {"error": "calculul de probă nu s-a terminat în 90 de secunde"}
    line = next((x for x in r.stdout.splitlines() if x.startswith("HFLAB")), None)
    return json.loads(line[5:]) if line else {"error": f"procesul de probă s-a oprit (cod {r.returncode})"}


def _llama():
    import app_manager as manager
    exe = manager._llamacpp_find()
    if not exe:
        return {}
    info = manager.read_info("llama.cpp") if Path(exe).is_relative_to(manager.APPS_DIR) else {}
    manager._DEVS.pop(exe, None)  # citire proaspătă
    env = dict(os.environ, LD_LIBRARY_PATH=":".join(
        [str(Path(exe).parent)] + [str(p) for p in (manager.APPS_DIR / "llama.cpp").glob("cudart-*")]))
    r = _run([exe, "--version"], env=env)
    return {"exe": True, "runs": bool(r and r.returncode == 0), "version": info.get("version"),
            "variant": info.get("variant"), "wanted": manager.llamacpp_variant(),
            "devices": [f"{a} {b}" for a, b in manager.llamacpp_devices(exe, env)]}


def _llama_python():
    r = _run([sys.executable, "-c", "import llama_cpp; llama_cpp.llama_backend_init(); print(llama_cpp.__version__)"], 60)
    return {"code": r.returncode if r else None, "version": r.stdout.strip() if r and r.returncode == 0 else ""}


def _ollama():
    try:
        import httpx
        import hf_apps
        url = hf_apps._ollama_url().rstrip("/").removesuffix("/v1")
        return httpx.get(url + "/api/version", timeout=3).json().get("version")
    except Exception:  # noqa: BLE001 — nepornit sau neinstalat
        return None


def _cpu():
    names, sockets, flags = "", set(), ""
    try:
        for line in open("/proc/cpuinfo"):
            key, _, value = line.partition(":")
            key = key.strip()
            if key == "model name":
                names = value.strip()
            elif key == "physical id":
                sockets.add(value.strip())
            elif key == "flags" and not flags:
                flags = value
    except OSError:
        pass
    import psutil
    memory = psutil.virtual_memory()
    import app_manager as manager
    return {"name": names, "sockets": max(1, len(sockets)), "cores": psutil.cpu_count(logical=False) or psutil.cpu_count(),
            "avx2": " avx2" in f" {flags}", "nodes": manager.numa_nodes(),
            "ram": memory.total / 2**30, "ram_free": memory.available / 2**30}


def _files():
    import library
    models = Path(os.environ.get("HFLAB_MODELS", BASE / "models"))
    return {"free": shutil.disk_usage(models if models.exists() else BASE).free / 1e9,
            "lost": [p for p in library.libraries() if not Path(p).is_dir()],
            "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
            "sandbox": sandbox.ready()}


def _docker():
    if not shutil.which("docker"):
        return "missing"
    r = _run(["docker", "version", "--format", "{{.Server.Version}}"], 8)
    return "ok" if r and r.returncode == 0 else "refused"


def collect():
    """Toate citirile, în paralel (câteva secunde). O citire care nu merge nu le oprește pe celelalte."""
    jobs = {"cards": _cards, "slots": _slots, "torch": _torch, "llama": _llama, "llama_python": _llama_python,
            "ollama": _ollama, "cpu": _cpu, "files": _files, "docker": _docker}
    facts = {"errors": {}}
    with ThreadPoolExecutor(len(jobs)) as pool:
        running = {name: pool.submit(job) for name, job in jobs.items()}
        for name, future in running.items():
            try:
                facts[name] = future.result()
            except Exception as error:  # noqa: BLE001
                facts[name], facts["errors"][name] = None, f"{type(error).__name__}: {error}"[:200]
    return facts


# ----------------------------------------------------------------------------- ce înseamnă
def torch_index(card):
    """Pascal și mai vechi merg doar cu varianta CUDA 12.6 (ultima care le mai cuprinde)."""
    return TORCH + ("cu126" if card["cc"][0] < 7 else "cu128")


def _gb(value):
    return f"{value:.0f}" if value >= 20 else f"{value:.1f}".replace(".", ",")


def judge(f):
    """[(stare, titlu, explicație, reparație)] din citiri; nu atinge calculatorul."""
    out = []

    def add(state, title, text, fix=""):
        out.append((state, title, text, fix))
    cards, cpu, files = f.get("cards") or [], f.get("cpu"), f.get("files")
    card = cards[0] if cards else None
    old = bool(card and card["cc"][0] < 7)

    # --- placa și driverul
    if not card:
        if f.get("slots") and gpu.MISMATCH in (f.get("errors") or {}).get("cards", ""):
            add("bad", "Driver NVIDIA", "Driverul a fost actualizat, dar cel vechi încă rulează, deci placa nu se vede.",
                "Repornește calculatorul. Nu este nevoie să reinstalezi nimic.")
        elif f.get("slots"):
            add("bad", "Driver NVIDIA", "Placa este montată, dar driverul nu o vede, deci totul ar merge doar pe procesor.",
                "Instalează driverul din Administratorul de drivere, apoi repornește calculatorul. Pentru Quadro P5000 alege "
                "seria 580: seriile mai noi nu mai recunosc plăcile Pascal.")
        else:
            add("info", "Placă video", "Nu am găsit o placă NVIDIA. Modelele rulează pe procesor.")
    else:
        major = int(card["driver"].split(".")[0])
        names = " · ".join(f"{c['name']} ({_gb(c['total'])} GB)" for c in cards)
        if major < 525:
            add("bad", "Placă și driver", f"{names}. Driverul {card['driver']} este prea vechi pentru PyTorch și llama.cpp.",
                "Instalează driverul din seria 580 din Administratorul de drivere, apoi repornește calculatorul.")
        else:
            add("ok", "Placă și driver", f"{names} · driver {card['driver']}."
                + (" Rămâi la seria 580: este ultima care recunoaște plăcile Pascal." if old and major >= 580 else ""))
        if card["free"] < min(2, card["total"] * .25):
            add("warn", "Memoria plăcii", f"Liberi doar {_gb(card['free'])} din {_gb(card['total'])} GB: ceva folosește deja placa.",
                "Golește modelul din Dashboard sau oprește programul care ocupă placa, apoi verifică din nou.")

    # --- PyTorch
    t = f.get("torch") or {"error": f["errors"].get("torch", "nu am putut verifica") if f.get("errors") else "nu am putut verifica"}
    fix = (f'.venv/bin/python -m pip install --force-reinstall torch --index-url {torch_index(card)}' if card else "")
    works = False
    if t.get("error"):
        add("bad", "PyTorch", f"Nu pornește: {t['error']}", fix or "./install.sh")
    elif not card:
        add("ok", "PyTorch", f"Versiunea {t['version']}, pe procesor.")
    elif not t.get("available"):
        add("bad", "PyTorch", f"Versiunea {t['version']} nu vede placa video.", fix)
    else:
        broken = [c for c in t["cards"] if c.get("error") or not c.get("ok")]
        works = not broken
        if works:
            add("ok", "PyTorch", f"Versiunea {t['version']}: calculul de probă pe placă a reușit "
                                 f"({t['cards'][0].get('ms', 0):g} ms pe pas)."
                                 + (" Nu trece peste 2.14: este ultima versiune gata făcută pentru plăcile Pascal." if old else ""))
        elif "out of memory" in (broken[0].get("error") or "").lower():
            add("warn", "PyTorch", "Placa este prea plină pentru calculul de probă.",
                "Golește modelul din Dashboard, apoi verifică din nou.")
        elif re.search(r"no kernel image|not compatible", broken[0].get("error") or "", re.I):
            add("bad", "PyTorch", f"Versiunea {t['version']} nu cuprinde generația plăcii ({broken[0]['name']}). Modelele "
                                  "Transformers, imaginile și antrenarea nu vor merge.", fix)
        else:
            add("bad", "PyTorch", f"Calculul de probă a eșuat pe {broken[0]['name']}: {broken[0].get('error') or 'rezultat greșit'}", fix)

    # --- llama.cpp
    ll = f.get("llama") or {}
    again = "Interfețe → llama.cpp: dezinstalează, apoi instalează din nou. Se alege singură varianta potrivită plăcii."
    if not ll.get("exe"):
        add("warn", "llama.cpp", "Nu este instalat. Este motorul cel mai rapid pentru modelele GGUF.",
            "Interfețe → llama.cpp → Instalează.")
    elif not ll.get("runs"):
        add("bad", "llama.cpp", "Este instalat, dar nu pornește pe acest calculator.", again)
    elif old and ll.get("variant") == "cuda-13.5":
        add("bad", "llama.cpp", "Varianta instalată (CUDA 13) nu merge pe plăcile Pascal.", again)
    elif card and not any("CUDA" in d or "NVIDIA" in d for d in ll["devices"]):
        add("bad", "llama.cpp", "Pornește, dar nu vede placa video: ar rula doar pe procesor.", again)
    else:
        seen = f"vede {len(ll['devices'])} plăci" if len(ll["devices"]) > 1 else "vede placa" if ll["devices"] else "pe procesor"
        add("ok", "llama.cpp", " · ".join(x for x in (ll.get("version"), ll.get("variant"), seen) if x) + ".")
    lp = f.get("llama_python") or {}
    if lp.get("code") == 0:
        add("ok", "GGUF în aplicație", f"llama-cpp-python {lp['version']} pornește.")
    else:
        add("warn", "GGUF în aplicație", "llama-cpp-python nu pornește" + (" pe acest procesor" if lp.get("code") == -4 else "")
            + ". Modelele GGUF merg în continuare prin llama.cpp.")

    # --- celelalte motoare
    if f.get("ollama"):
        add("ok", "Ollama", f"Răspunde, versiunea {f['ollama']}.")
    else:
        add("info", "Ollama", "Nu răspunde. Este opțional.")
    if card and works:
        try:
            from . import lora
            best = [r for r in lora.RECOMMENDED if lora.fits(r[1], card["total"], 2 if card["cc"][0] >= 8 else 4)]
            add("ok" if best else "warn", "Antrenare", f"Motorul Standard: până la {best[-1][0].split('/')[-1]}." if best else
                "Placa are prea puțină memorie pentru modelele de bază recomandate.")
        except ImportError as error:
            add("bad", "Antrenare", f"Lipsește un pachet: {error}", ".venv/bin/python -m pip install -r requirements.txt")
    if old:
        add("info", "Unsloth", "Nu merge pe această placă (cere RTX 20xx sau mai nouă). Folosește motorul Standard din Antrenare.")
        add("info", "Strata", "Pe plăcile Pascal este experimental: încearcă întâi un model mic.")
    elif card:
        add("ok", "Unsloth și Strata", "Placa este suportată de amândouă.")

    # --- procesor, memorie, disc
    if cpu:
        text = f"{cpu['name']} · {cpu['sockets']} × procesor, {cpu['cores']} nuclee."
        if cpu["nodes"] > 1:
            text += " Memoria este împărțită între procesoare; llama.cpp pornește automat cu setarea NUMA."
        add("ok" if cpu["avx2"] else "warn", "Procesor", text + ("" if cpu["avx2"] else " Nu are AVX2: GGUF va merge foarte încet."))
        fast = max(0, card["total"] - 1.5) if card else 0
        size = f"GGUF până la ~{_gb(fast)} GB rapid, pe placă; " if fast else "GGUF "
        add("ok" if cpu["ram"] >= 15 else "warn", "Ce modele încap",
            f"{_gb(cpu['ram'])} GB RAM. {size}până la ~{_gb(fast + cpu['ram'] * .75)} GB folosind și memoria RAM, mai lent. "
            "Lista completă: Caută modele → Recomandate pentru acest calculator.")
    if files:
        free = files["free"]
        add("bad" if free < 5 else "warn" if free < 30 else "ok", "Loc pentru modele", f"{_gb(free)} GB liberi.",
            "Modele instalate → Curățenie pe disc arată ce ocupă loc." if free < 30 else "")
        if files["lost"]:
            add("warn", "Biblioteci de modele", "Nu găsesc: " + ", ".join(files["lost"]) + ".",
                "Conectează discul sau scoate folderul din lista de biblioteci.")
        if not files["ffmpeg"]:
            add("warn", "FFmpeg", "Lipsește: sunetul și clipurile video din chat nu vor merge.", "sudo apt install ffmpeg")
        if files.get("sandbox") is False:
            add("warn", "Teste de cod", "Mediul închis (bubblewrap) lipsește sau este blocat: întrebările de cod din testul de "
                "calitate nu vor fi rulate.", sandbox.HELP)
    docker = f.get("docker")
    if docker == "refused":
        add("warn", "Docker", "Este instalat, dar nu răspunde sau contul tău nu are acces. Open WebUI are nevoie de el. "
            "Dacă lipsește accesul, dă comanda, apoi ieși din cont și intră din nou.", "sudo usermod -aG docker $USER")
    else:
        add("ok" if docker == "ok" else "info", "Docker", "Răspunde (pentru Open WebUI)." if docker == "ok" else
            "Nu este instalat. Trebuie doar pentru Open WebUI.")
    for name, error in (f.get("errors") or {}).items():
        if gpu.MISMATCH in error:
            continue  # spus deja la driver
        if name != "torch":
            add("warn", f"Verificare neterminată: {name}", error)
    return sorted(out, key=lambda row: ("bad", "warn", "ok", "info").index(row[0]))


# ----------------------------------------------------------------------------- afișare
def headline(rows):
    bad, warn = (sum(r[0] == s for r in rows) for s in ("bad", "warn"))
    if bad:
        return f"{bad} de reparat" + (f", {warn} de urmărit" if warn else "")
    return f"Totul important merge, {warn} de urmărit" if warn else "Totul merge pe acest calculator"


def _private(text):
    return text.replace(str(Path.home()), "~")


def as_text(rows):
    lines = [f"HF Lab · verificarea calculatorului · {time.strftime('%Y-%m-%d %H:%M')}", headline(rows), ""]
    for state, title, text, fix in rows:
        lines.append(f"[{MARK[state]}] {title}: {text}")
        if fix:
            lines.append(f"    → {fix}")
    return _private("\n".join(lines))


def as_html(rows):
    def item(row):
        state, title, text, fix = row
        command = bool(re.match(r"(\.venv/|\./|sudo )", fix))
        repair = (f'<p class="checkFix">{"În terminal, din folderul HF Lab:" if command else escape(fix)}'
                  + (f'<code>{escape(fix)}</code>' if command else "") + '</p>') if fix else ""
        return (f'<li data-state="{state}"><b class="checkMark" aria-label="{LABEL[state]}">{MARK[state]}</b>'
                f'<div><strong>{escape(title)}</strong><p>{escape(_private(text))}</p>{repair}</div></li>')
    worst = "bad" if any(r[0] == "bad" for r in rows) else "warn" if any(r[0] == "warn" for r in rows) else "ok"
    return (f'<div class="checkHead" data-state="{worst}" role="status">{escape(headline(rows))}</div>'
            f'<ul class="checkList">{"".join(map(item, rows))}</ul>')


def ui_check():
    rows = judge(collect())
    return as_html(rows), as_text(rows)


if __name__ == "__main__":
    found = judge(collect())
    print(as_text(found))
    sys.exit(any(r[0] == "bad" for r in found))
