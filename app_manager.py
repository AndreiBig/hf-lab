"""
Manager pentru aplicațiile locale: instalează, dezinstalează, pornește și oprește.

- Aplicațiile „fără parolă” se instalează în ~/.local/share/hflab/apps (nu ating sistemul).
- Cele care au nevoie de drepturi de administrator (Ollama, Docker Model Runner) folosesc `pkexec`:
  sistemul îți cere parola într-o fereastră proprie. Dacă nu există ecran (acces prin rețea),
  jurnalul arată comanda de rulat manual cu sudo.
"""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import tarfile
import threading
import time
from pathlib import Path

import httpx

HOME = Path.home()
APPS_DIR = Path(os.environ.get("HFLAB_APPS", HOME / ".local/share/hflab/apps"))
APPS_DIR.mkdir(parents=True, exist_ok=True)
LOCAL_BIN = HOME / ".local/bin"

JOB = {"status": "idle", "app": None, "action": "", "log": [], "progress": None, "proc": None, "seq": 0,
       "cancel": threading.Event()}
SERVERS = {}  # cheie aplicație -> Popen


# ----------------------------------------------------------------------------- utilitare
def log(line):
    JOB["log"].append(line.rstrip())
    JOB["log"] = JOB["log"][-400:]


def which(*names, extra=()):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for p in extra:
        for hit in glob.glob(str(p), recursive=True):
            if os.access(hit, os.X_OK):
                return hit
    return None


def run(cmd, env=None, cwd=None, shell=False):
    """Rulează o comandă, cu ieșirea în jurnal. Ridică eroare dacă eșuează."""
    log("$ " + (cmd if isinstance(cmd, str) else " ".join(str(c) for c in cmd)))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=cwd,
                         shell=shell, bufsize=1)
    JOB["proc"] = p
    for line in p.stdout:
        for part in line.replace("\r", "\n").split("\n"):
            if part.strip():
                log(part)
        if JOB["cancel"].is_set():
            p.terminate()
            raise RuntimeError("Anulat.")
    p.wait()
    JOB["proc"] = None
    if p.returncode != 0:
        raise RuntimeError(f"comanda a ieșit cu codul {p.returncode}")


def run_root(script):
    """Rulează un script ca administrator prin pkexec (fereastră de parolă a sistemului)."""
    if not shutil.which("pkexec") or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        log("Nu pot cere parola grafic (fără ecran sau fără pkexec). Rulează manual în terminal:")
        log(f"sudo sh -c '{script}'")
        raise RuntimeError("necesită rulare manuală cu sudo")
    log("🔐 Sistemul îți cere parola de administrator într-o fereastră separată…")
    run(["pkexec", "sh", "-c", script])


def download(url, dest, label=""):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"⬇️ {label or url}")
    tmp = dest.with_name(dest.name + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, connect=15)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        done, last = 0, 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1024 * 1024):
                f.write(chunk)
                done += len(chunk)
                if total:
                    JOB["progress"] = done * 100 / total
                    if JOB["progress"] - last >= 10:
                        last = JOB["progress"]
                        log(f"   {JOB['progress']:.0f}% ({done / 1e6:.0f}/{total / 1e6:.0f} MB)")
                if JOB["cancel"].is_set():
                    raise RuntimeError("Anulat.")
    tmp.replace(dest)
    JOB["progress"] = None
    return dest


def github_asset(repo, match):
    # „latest” poate fi un release fără fișiere (ex. llama.cpp) → căutăm în ultimele release-uri
    r = httpx.get(f"https://api.github.com/repos/{repo}/releases?per_page=10", timeout=20,
                  headers={"Accept": "application/vnd.github+json"})
    if r.status_code in (403, 429):  # 60 de cereri pe oră pentru toată rețeaua: citim paginile obișnuite
        return _github_page_asset(repo, match)
    r.raise_for_status()
    rels = [x for x in r.json() if not x.get("draft")]
    for rel in [x for x in rels if not x.get("prerelease")] + [x for x in rels if x.get("prerelease")]:
        for a in rel.get("assets", []):
            if match(a["name"]):
                return a["browser_download_url"], a["name"], rel.get("tag_name")
    raise RuntimeError(f"Nu am găsit un fișier potrivit în ultima versiune {repo}")


def github_latest(repo):
    """Eticheta ultimei versiuni, din redirecționarea paginii (fără limita API-ului)."""
    r = httpx.get(f"https://github.com/{repo}/releases/latest", timeout=20)
    found = re.search(r"/releases/tag/([^/?#]+)$", r.headers.get("location", ""))
    return found[1] if found else None


def _github_page_asset(repo, match):
    """Ca `github_asset`, din paginile publice. Întâi versiunea „latest”, apoi cele mai noi."""
    feed = httpx.get(f"https://github.com/{repo}/releases.atom", timeout=20, follow_redirects=True)
    feed.raise_for_status()
    tags = [github_latest(repo)] + re.findall(r'href="https://github\.com/[^"]+/releases/tag/([^"/]+)"', feed.text)
    for tag in dict.fromkeys(t for t in tags if t):
        page = httpx.get(f"https://github.com/{repo}/releases/expanded_assets/{tag}", timeout=20, follow_redirects=True)
        if page.status_code != 200:
            continue
        for path in re.findall(rf'href="(/{re.escape(repo)}/releases/download/[^"]+)"', page.text, re.I):
            name = path.rsplit("/", 1)[-1]
            if match(name):
                return "https://github.com" + path, name, tag
    raise RuntimeError(f"Nu am găsit un fișier potrivit în ultimele versiuni {repo}")


def has_vulkan():
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
        return "libvulkan.so.1" in out
    except Exception:
        return False


def npm_cmd():
    """npm de sistem sau cel adus de instalatorul Pi (~/.local/share/pi-node)."""
    return which("npm", extra=[HOME / ".local/share/pi-node/**/bin/npm"])


def write_info(key, **kw):
    d = APPS_DIR / key
    d.mkdir(parents=True, exist_ok=True)
    (d / "hflab.json").write_text(json.dumps({**kw, "installed": time.strftime("%Y-%m-%d %H:%M")}))


def read_info(key):
    try:
        return json.loads((APPS_DIR / key / "hflab.json").read_text())
    except Exception:
        return {}


def venv_install(key, packages):
    d = APPS_DIR / key
    run(["python3", "-m", "venv", str(d / "venv")])
    pip = [str(d / "venv/bin/python"), "-m", "pip"]
    run(pip + ["install", "--upgrade", "pip"])
    run(pip + ["install", "--upgrade"] + packages)  # rulat din nou = actualizare
    write_info(key, packages=packages)


# ----------------------------------------------------------------------------- definiții
def nvidia_info():
    """(driver_major, compute_capability) pentru prima placă NVIDIA, sau None."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=driver_version,compute_cap", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0]
        drv, cc = [x.strip() for x in out.split(",")]
        return int(drv.split(".")[0]), float(cc)
    except Exception:
        return None


def llamacpp_variant(choice="auto"):
    """Varianta potrivită: cuda-13.5 (RTX 20xx+ cu driver nou), cuda-12.8 (și plăci mai vechi), vulkan, cpu."""
    if choice and choice != "auto":
        return choice
    nv = nvidia_info()
    if nv:
        drv, cc = nv
        if cc >= 7.5 and drv >= 580:
            return "cuda-13.5"
        if drv >= 525 and cc >= 5.0:
            return "cuda-12.8"
    return "vulkan" if has_vulkan() else "cpu"


VARIANT_LABEL = {"cuda-13.5": "NVIDIA CUDA 13.5", "cuda-12.8": "NVIDIA CUDA 12.8 (și plăci mai vechi)",
                 "vulkan": "GPU prin Vulkan", "cpu": "doar CPU"}


def _llamacpp_install(opts):
    variant = llamacpp_variant((opts or {}).get("variant", "auto"))
    suffix = {"vulkan": "vulkan-x64", "cpu": "x64"}.get(variant, f"{variant}-x64")
    url, name, tag = github_asset("ggml-org/llama.cpp", lambda n: re.fullmatch(rf"llama-b\d+-bin-ubuntu-{suffix}\.tar\.gz", n))
    log(f"Versiune {tag}, varianta {VARIANT_LABEL.get(variant, variant)}")
    d = APPS_DIR / "llama.cpp"
    archives = [download(url, APPS_DIR / name, name)]
    if variant.startswith("cuda"):  # bibliotecile CUDA vin separat (nu trebuie instalat CUDA în sistem)
        rt = f"cudart-llama-{tag}-bin-ubuntu-{variant}-x64.tar.gz"
        log("Descarc și bibliotecile CUDA (~440 MB, o singură dată per versiune)…")
        archives.append(download(url.rsplit("/", 1)[0] + "/" + rt, APPS_DIR / rt, rt))
    log("Dezarhivez…")
    new = APPS_DIR / "llama.cpp.new"
    if new.exists():
        shutil.rmtree(new)
    for arc in archives:
        with tarfile.open(arc) as t:
            t.extractall(new, filter="data")
        arc.unlink()
    exe = next(new.glob("**/llama-server"), None)
    libs = ":".join([str(exe.parent)] + glob.glob(str(new / "cudart-*"))) if exe else ""
    test = exe and subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60,
                                  env=dict(os.environ, LD_LIBRARY_PATH=libs))
    if not test or test.returncode != 0:
        shutil.rmtree(new)
        raise RuntimeError("versiunea nouă nu pornește pe acest calculator; am păstrat-o pe cea veche")
    if d.exists():  # versiunea veche se șterge abia după ce cea nouă e gata
        shutil.rmtree(d)
    new.rename(d)
    write_info("llama.cpp", version=tag, variant=variant)


def _llamacpp_find():
    return which("llama-server", extra=[APPS_DIR / "llama.cpp/**/llama-server"])


def numa_nodes():
    try:
        return len([d for d in os.listdir("/sys/devices/system/node") if re.fullmatch(r"node\d+", d)]) or 1
    except OSError:
        return 1


# setări pentru următoarea pornire llama.cpp (din UI): ctx 0 / ngl -1 = automat (--fit)
LLAMA_OPTS = {"ctx": 0, "ngl": -1, "numa": numa_nodes() > 1, "threads": 0, "port": 8080, "kv": "f16", "draft": "",
              "gpus": "auto", "split": "", "load": ""}


def _llamacpp_start(model, port=None, opts=None):
    exe = _llamacpp_find()
    if not model or not model.endswith(".gguf"):
        raise RuntimeError("Alege un model GGUF local (din models/ sau de pe HDD).")
    libdirs = [str(Path(exe).parent)] + glob.glob(str(APPS_DIR / "llama.cpp" / "cudart-*"))
    env = dict(os.environ, LD_LIBRARY_PATH=":".join(libdirs + [os.environ.get("LD_LIBRARY_PATH", "")]))
    # fără -ngl: llama.cpp (--fit, implicit) pune pe GPU cât încape și restul în RAM
    o = opts or LLAMA_OPTS
    import library
    alias = library.SHARD.sub("", Path(model).name).removesuffix(".gguf")  # nume scurt (ex. în Open WebUI)
    cmd = [exe, "-m", model, "--host", "127.0.0.1", "--port", str(port or o["port"]), "--jinja", "--alias", alias]
    if int(o.get("ctx") or 0) > 0:
        cmd += ["-c", str(int(o["ctx"]))]
    if int(o.get("ngl", -1)) >= 0:
        cmd += ["-ngl", str(int(o["ngl"]))]
    if int(o.get("threads") or 0) > 0:
        cmd += ["-t", str(int(o["threads"]))]
    if o.get("numa"):
        cmd += ["--numa", "distribute"]
    if o.get("load"):  # „none” = citește tot modelul în RAM (mai rapid când experții MoE rămân pe procesor)
        cmd += ["--load-mode", o["load"]]
    if o.get("kv") and o["kv"] != "f16":  # context comprimat: încape de ~2× mai mult în aceeași memorie
        cmd += ["-ctk", o["kv"], "-ctv", o["kv"], "-fa", "on"]
    if o.get("draft"):  # decodare speculativă: modelul mic propune, cel mare verifică
        cmd += ["-md", o["draft"], "-ngld", "99", "--spec-type", "draft-simple"]
        if o.get("kv") and o["kv"] != "f16":
            cmd += ["-ctkd", o["kv"], "-ctvd", o["kv"]]
    mm = library.mmproj_for(model)
    if mm:
        cmd += ["--mmproj", mm]
    dev = _llamacpp_best_device(exe, env, o.get("gpus", "auto"))
    if dev:
        cmd += ["--device", dev]
    if o.get("split") and dev and "," in dev:  # mai multe plăci: cât din model pe fiecare (ex. 3,1)
        cmd += ["--split-mode", "layer", "-ts", str(o["split"])]
    return cmd, env


_DEVS = {}


def llamacpp_devices(exe=None, env=None):
    """[(nume, descriere)] plăcile pe care le vede llama.cpp (memorat, rularea durează ~1 s)."""
    import re
    exe = exe or _llamacpp_find()
    if not exe:
        return []
    if exe not in _DEVS:
        if env is None:
            libdirs = [str(Path(exe).parent)] + glob.glob(str(APPS_DIR / "llama.cpp" / "cudart-*"))
            env = dict(os.environ, LD_LIBRARY_PATH=":".join(libdirs))
        try:
            out = subprocess.run([exe, "--list-devices"], capture_output=True, text=True, env=env, timeout=30).stdout
        except Exception:
            return []
        _DEVS[exe] = re.findall(r"^\s+(\w+\d+): (.+?) \(", out, re.M)
    return _DEVS[exe]


def _llamacpp_best_device(exe, env, gpus="auto"):
    """Plăcile dedicate (NVIDIA/AMD/Arc), nu cea integrată sau emularea software.

    gpus: "auto" = toate plăcile dedicate (modelul se împarte între ele), sau numele uneia (ex. CUDA1)."""
    import re
    devs = llamacpp_devices(exe, env)
    dedicated = [n for n, d in devs if re.search(r"NVIDIA|GeForce|Radeon RX|Radeon Pro|Arc|Quadro|Tesla|RTX", d)]
    if gpus and gpus != "auto":
        return gpus if gpus in [n for n, _ in devs] else (dedicated[0] if dedicated else None)
    if dedicated:
        return ",".join(dedicated)
    good = [n for n, d in devs if "llvmpipe" not in d]
    return good[0] if good else None


def _appimage_install(key, url_fn, label):
    def inst(opts):
        url, name = url_fn()
        d = APPS_DIR / key
        for old in d.glob("*.AppImage"):
            old.unlink()
        f = download(url, d / name, name)
        f.chmod(0o755)
        write_info(key, file=name)
    return inst


def _lmstudio_url():
    r = httpx.head("https://lmstudio.ai/download/latest/linux/x64", follow_redirects=False, timeout=20)
    url = r.headers.get("location") or "https://lmstudio.ai/download/latest/linux/x64"
    return url, url.rsplit("/", 1)[-1] if url.endswith(".AppImage") else "LM-Studio.AppImage"


def _jan_url():
    url, name, _ = github_asset("janhq/jan", lambda n: n.endswith("_amd64.AppImage"))
    return url, name


def _appimage_find(key):
    return lambda: next((str(p) for p in (APPS_DIR / key).glob("*.AppImage")), None)


def _appimage_start(key):
    def start(model, port=None):
        exe = _appimage_find(key)()
        # rulează fără FUSE (pe unele distribuții libfuse2 lipsește)
        return [exe, "--no-sandbox"], dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1")
    return start


def _lemonade_install(opts):
    url, name, tag = github_asset("lemonade-sdk/lemonade", lambda n: n.startswith("lemonade-embeddable")
                                  and n.endswith("ubuntu-x64.tar.gz"))
    d = APPS_DIR / "lemonade"
    if d.exists():
        shutil.rmtree(d)
    arc = download(url, APPS_DIR / name, name)
    with tarfile.open(arc) as t:
        t.extractall(d, filter="data")
    arc.unlink()
    write_info("lemonade", version=tag)


def _ollama_uninstall(opts):
    script = ("systemctl stop ollama 2>/dev/null; systemctl disable ollama 2>/dev/null; "
              "rm -f /etc/systemd/system/ollama.service; systemctl daemon-reload; "
              "rm -f $(command -v ollama) /usr/local/bin/ollama /usr/bin/ollama; rm -rf /usr/local/lib/ollama")
    if opts.get("purge"):
        script += ("; rm -rf /usr/share/ollama /etc/systemd/system/ollama.service.d; "
                   "userdel ollama 2>/dev/null; groupdel ollama 2>/dev/null")
    else:
        log("Modelele Ollama (/usr/share/ollama) rămân pe disc. Bifează „șterge și datele” ca să le ștergi.")
    run_root(script)


def _openclaw_install(opts):
    npm = npm_cmd()
    if not npm:
        raise RuntimeError("OpenClaw are nevoie de Node.js 22+. Instalează întâi „Pi” (aduce Node.js) "
                           "sau Node.js din nodejs.org, apoi încearcă din nou.")
    env = dict(os.environ, PATH=str(Path(npm).parent) + ":" + os.environ["PATH"])
    run([npm, "install", "-g", "--prefix", str(HOME / ".local"), "openclaw@latest"], env=env)


def _openclaw_uninstall(opts):
    npm = npm_cmd()
    if npm:
        env = dict(os.environ, PATH=str(Path(npm).parent) + ":" + os.environ["PATH"])
        run([npm, "uninstall", "-g", "--prefix", str(HOME / ".local"), "openclaw"], env=env)
    if opts.get("purge"):
        shutil.rmtree(HOME / ".openclaw", ignore_errors=True)


def _hermes_uninstall(opts):
    shutil.rmtree(HOME / ".hermes/hermes-agent", ignore_errors=True)
    (LOCAL_BIN / "hermes").unlink(missing_ok=True)
    if opts.get("purge"):
        shutil.rmtree(HOME / ".hermes", ignore_errors=True)
    log("Hermes Agent eliminat.")


def _rm_app_dir(key):
    def un(opts):
        d = APPS_DIR / key
        if d.exists():
            shutil.rmtree(d)
        log(f"Șters {d}")
    return un


# ----------------------------------------------------------------------------- Strata (modele MoE mari: placă + RAM + SSD)
STRATA_PORT = 8180  # 8080 e al llama.cpp din HF Lab; 8095–8097 le folosesc proiectele Aurora (CRM, panou)
STRATA_DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share")) / "strata"
STRATA_RELEASE = "https://github.com/Niko1221/Strata/releases/latest/download"
# (familie, mărime, eticheta, GB de descărcat după `strata launch --plan`, pentru ce calculator)
STRATA_MODELS = [
    ("inkling-2-mini", "SQ-10", "Inkling-2-Mini SQ-10", 11.7, "placă 4–12 GB + RAM (laptop)"),
    ("inkling-2-mini", "SQ-15", "Inkling-2-Mini SQ-15", 15.5, "placă 16 GB (P5000) sau 12 GB + RAM"),
    ("inkling-2-mini", "SQ-20", "Inkling-2-Mini SQ-20", 20.6, "placă 24 GB"),
    ("qwen36", "UD-Q4_K_XL", "Qwen3.6-35B-A3B UD-Q4_K_XL", 22.9, "32+ GB RAM"),
    ("coder", "IQ1_M", "Qwen3.8-Flash-Next Coder IQ1_M (cod)", 59.6, "48+ GB RAM (Dell)"),
    ("qwen", "q2_0", "Qwen3.8-Flash-Next Q2_0", 67.6, "48+ GB RAM (Dell)"),
    ("qwen", "iq3_s", "Qwen3.8-Flash-Next IQ3_S (calitate maximă)", 88.8, "64+ GB RAM (Dell)"),
]


def _strata_find():
    exe = LOCAL_BIN / "strata"
    return str(exe) if exe.exists() and os.access(exe, os.X_OK) else None


def _strata_install(opts):
    """Instalatorul oficial (doar în ~/.local), verificat cu SHA256SUMS din aceeași versiune."""
    d = APPS_DIR / "strata"
    d.mkdir(parents=True, exist_ok=True)
    download(f"{STRATA_RELEASE}/install.sh", d / "install.sh", "instalatorul Strata")
    download(f"{STRATA_RELEASE}/SHA256SUMS.txt", d / "SHA256SUMS.txt", "sumele de control")
    import hashlib
    want = next((ln.split()[0] for ln in (d / "SHA256SUMS.txt").read_text().splitlines()
                 if ln.strip().endswith(" install.sh")), None)
    got = hashlib.sha256((d / "install.sh").read_bytes()).hexdigest()
    if not want or want != got:
        raise RuntimeError("instalatorul descărcat nu corespunde sumei de control a versiunii; nu l-am rulat")
    log("Suma de control a instalatorului: ok.")
    old = installed_version("strata")
    run(["sh", str(d / "install.sh")], cwd=str(d))
    try:
        run([str(LOCAL_BIN / "strata"), "--version"])
    except Exception:
        if old:
            _strata_link(old)
            log(f"Am revenit la versiunea {old}.")
        raise
    if old and old != installed_version("strata"):
        write_info("strata", previous=old)


def _strata_link(version):
    """Pune versiunea dată ca versiune curentă (instalatorul le păstrează pe cele vechi alături)."""
    target = STRATA_DATA / "terminal" / version
    if not (target / "bin/strata").is_file():
        raise RuntimeError(f"versiunea {version} nu mai este pe disc")
    tmp = STRATA_DATA / "terminal/current.nou"
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(target)
    os.replace(tmp, STRATA_DATA / "terminal/current")


def previous_version(key):
    """Versiunea la care se poate reveni după o actualizare, dacă mai e pe disc."""
    old = read_info(key).get("previous") if key == "strata" else None
    ok = old and old != installed_version(key) and (STRATA_DATA / "terminal" / old / "bin/strata").is_file()
    return old if ok else None


def go_back(key):
    old = previous_version(key)
    if not old:
        return "Nu există o versiune anterioară."
    return start_job(key, "Revenire", lambda: _strata_link(old))


def _strata_uninstall(opts):
    exe = _strata_find()
    if exe:
        subprocess.run([exe, "launch", "--stop"], capture_output=True, timeout=60)
    (LOCAL_BIN / "strata").unlink(missing_ok=True)
    shutil.rmtree(STRATA_DATA / "terminal", ignore_errors=True)
    shutil.rmtree(APPS_DIR / "strata", ignore_errors=True)
    if opts.get("purge"):
        shutil.rmtree(STRATA_DATA, ignore_errors=True)
        log(f"Șters {STRATA_DATA} (motoare, modele, setări Strata).")
    else:
        log(f"Strata dezinstalat. Modelele descărcate au rămas în {STRATA_DATA}.")


def strata_model_choices():
    return [(f"⚡ Strata · {lab} · ~{gb:g} GB · {fit}", f"strata::{fam}::{size}")
            for fam, size, lab, gb, fit in STRATA_MODELS]


def _strata_start(model, port=None):
    fam, size = "inkling-2-mini", "SQ-10"
    if model and str(model).startswith("strata::"):
        fam, size = str(model).split("::")[1:3]
    return ([_strata_find(), "launch", "--family", fam, "--model", size, "--context", "32k",
             "--port", str(port or STRATA_PORT), "--access", "local", "--yes", "--no-tui"],
            dict(os.environ, NO_COLOR="1"))


def _strata_stop():
    exe = _strata_find()
    if not exe:
        return False
    r = subprocess.run([exe, "launch", "--stop"], capture_output=True, text=True, timeout=90)
    log((r.stdout or r.stderr or "").strip()[-300:])
    return r.returncode == 0


# ----------------------------------------------------------------------------- Open WebUI (container Docker, doar local)
WEBUI_BOX = os.environ.get("HFLAB_WEBUI_NAME", "hflab-open-webui")  # doar containerul acesta e administrat de HF Lab
WEBUI_IMAGE = "ghcr.io/open-webui/open-webui"
WEBUI_WAIT = 300  # secunde pentru prima pornire


def _docker(*args, timeout=60):
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _webui_box(name=None):
    """„running”, „exited” etc. sau None dacă nu există containerul."""
    r = _docker("container", "inspect", name or WEBUI_BOX, "--format", "{{.State.Status}}", timeout=5)
    return r.stdout.strip() if r and r.returncode == 0 else None


def _free_port(ports):
    import socket
    for port in ports:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                pass
    raise RuntimeError("nu am găsit un port liber pentru Open WebUI")


def _webui_run_cmd(image, port):
    """Publicat doar pe 127.0.0.1; Ollama și llama.cpp din HF Lab se văd prin host.docker.internal."""
    import hf_apps
    from urllib.parse import urlsplit
    host = urlsplit(hf_apps._ollama_url())
    ollama = "host.docker.internal" if host.hostname in ("127.0.0.1", "localhost") else host.hostname
    return ["docker", "run", "-d", "--name", WEBUI_BOX, "--restart", "unless-stopped",
            "-p", f"127.0.0.1:{port}:8080", "--add-host", "host.docker.internal:host-gateway",
            "-v", f"{WEBUI_BOX}:/app/backend/data",
            "-e", f"OLLAMA_BASE_URL=http://{ollama}:{host.port or 11434}",
            "-e", "OPENAI_API_BASE_URL=http://host.docker.internal:8080/v1", "-e", "OPENAI_API_KEY=hflab", image]


def _webui_wait(port):
    end = time.time() + WEBUI_WAIT
    while time.time() < end:
        if JOB["cancel"].is_set():
            raise RuntimeError("Anulat.")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if _webui_box() not in ("running", "restarting", "created"):
            break
        time.sleep(1)
    raise RuntimeError("Open WebUI nu a pornit (vezi `docker logs " + WEBUI_BOX + "`)")


def _webui_install(opts):
    """Instalare sau actualizare; la eșec revine la containerul vechi. Conturile și conversațiile stau în volum."""
    if not shutil.which("docker"):
        raise RuntimeError("Docker lipsește; instalează-l cu: sudo apt install docker.io")
    r = _docker("info", "--format", "{{.ServerVersion}}")
    if not r or r.returncode != 0:
        raise RuntimeError("Docker nu răspunde sau utilizatorul tău nu e în grupul „docker”")
    tag = github_latest("open-webui/open-webui")
    if not tag:
        raise RuntimeError("nu am putut afla ultima versiune Open WebUI de pe GitHub; încearcă mai târziu")
    image = f"{WEBUI_IMAGE}:{tag}-slim"
    log(f"Versiune {tag}")
    run(["docker", "pull", image])
    old = WEBUI_BOX + "-vechi"
    if _webui_box():
        if _webui_box(old):
            run(["docker", "rm", "-f", old])
        run(["docker", "stop", WEBUI_BOX])
        run(["docker", "rename", WEBUI_BOX, old])
    port = read_info("openwebui").get("port") or _free_port(range(3000, 3100))
    try:
        run(_webui_run_cmd(image, port))
        log("Aștept prima pornire (poate dura un minut-două)…")
        _webui_wait(port)
    except Exception:
        _docker("rm", "-f", WEBUI_BOX)
        if _webui_box(old):
            _docker("rename", old, WEBUI_BOX)
            _docker("start", WEBUI_BOX)
            log("Am revenit la versiunea dinainte.")
        raise
    if _webui_box(old):
        run(["docker", "rm", old])
    write_info("openwebui", version=tag, port=port)
    from hflab import webui
    webui.instances(True)
    webui.bridge_toggle(True)  # ca Open WebUI să vadă și modelul din llama.cpp


def _webui_uninstall(opts):
    _docker("rm", "-f", WEBUI_BOX)
    shutil.rmtree(APPS_DIR / "openwebui", ignore_errors=True)
    if opts.get("purge"):
        _docker("volume", "rm", WEBUI_BOX)
        log("Șterse și conturile și conversațiile din Open WebUI.")
    else:
        log(f"Conturile și conversațiile au rămas în volumul Docker „{WEBUI_BOX}”.")


def _webui_stop():
    r = _docker("stop", WEBUI_BOX)
    return bool(r and r.returncode == 0)


_DOCKER_CACHE = {"t": 0, "ok": False}


def _docker_model_ok():
    if time.time() - _DOCKER_CACHE["t"] < 60:
        return _DOCKER_CACHE["ok"]
    try:
        ok = subprocess.run(["docker", "model", "version"], capture_output=True, timeout=8).returncode == 0
    except Exception:
        ok = False
    _DOCKER_CACHE.update(t=time.time(), ok=ok)
    return ok


APPS = {
    "llama.cpp": dict(
        label="llama.cpp", root=False, size="~30 MB",
        note="Server OpenAI + interfață web. Pe GPU prin Vulkan (merge pe NVIDIA/AMD/Intel), altfel CPU.",
        install=_llamacpp_install, uninstall=_rm_app_dir("llama.cpp"), find=_llamacpp_find,
        start=_llamacpp_start, needs_model="gguf"),
    "ollama": dict(
        label="Ollama", root=True, size="~1.5 GB",
        note="Serviciu de sistem. Instalarea/dezinstalarea cere parola de administrator.",
        install=lambda o: run_root("curl -fsSL https://ollama.com/install.sh | sh"),
        uninstall=_ollama_uninstall, find=lambda: which("ollama"),
        start_root="systemctl start ollama", stop_root="systemctl stop ollama"),
    "lmstudio": dict(
        label="LM Studio", root=False, size="~1 GB",
        note="Aplicație grafică (AppImage). Serverul îl pornești din LM Studio → Developer → Start server.",
        install=_appimage_install("lmstudio", _lmstudio_url, "LM Studio"), uninstall=_rm_app_dir("lmstudio"),
        find=_appimage_find("lmstudio"), start=_appimage_start("lmstudio"), gui=True),
    "jan": dict(
        label="Jan", root=False, size="~700 MB",
        note="Aplicație grafică (AppImage). Activează serverul local din Settings → Local API Server.",
        install=_appimage_install("jan", _jan_url, "Jan"), uninstall=_rm_app_dir("jan"),
        find=_appimage_find("jan"), start=_appimage_start("jan"), gui=True),
    "vllm": dict(
        label="vLLM", root=False, size="~8 GB",
        note="Server rapid pentru GPU NVIDIA cu compute ≥ 7.0 (RTX 20xx+). Pe Quadro vechi din T7910 nu merge.",
        install=lambda o: venv_install("vllm", ["vllm"]), uninstall=_rm_app_dir("vllm"),
        find=lambda: which(extra=[APPS_DIR / "vllm/venv/bin/vllm"]) or which("vllm"),
        start=lambda m, port=8000: ([str(APPS_DIR / "vllm/venv/bin/vllm"), "serve", m, "--port", str(port)],
                                    None),
        needs_model="hf"),
    "sglang": dict(
        label="SGLang", root=False, size="~8 GB",
        note="Server rapid pentru GPU NVIDIA moderne.",
        install=lambda o: venv_install("sglang", ["sglang[all]"]), uninstall=_rm_app_dir("sglang"),
        find=lambda: (str(APPS_DIR / "sglang/venv/bin/python")
                      if glob.glob(str(APPS_DIR / "sglang/venv/lib/python*/site-packages/sglang")) else None),
        start=lambda m, port=30000: ([str(APPS_DIR / "sglang/venv/bin/python"), "-m", "sglang.launch_server",
                                      "--model-path", m, "--port", str(port)], None),
        needs_model="hf"),
    "docker-model-runner": dict(
        label="Docker Model Runner", root=True, size="~50 MB",
        note="Plugin Docker. Cere parola și repo-ul apt oficial Docker (docker-ce).",
        install=lambda o: run_root("apt-get update && apt-get install -y docker-model-plugin"),
        uninstall=lambda o: run_root("apt-get remove -y docker-model-plugin"),
        find=lambda: "docker model" if _docker_model_ok() else None),
    "lemonade": dict(
        label="Lemonade", root=False, size="~10 MB",
        note="Server local (lemond); descarcă singur backend-urile la prima pornire.",
        install=_lemonade_install, uninstall=_rm_app_dir("lemonade"),
        find=lambda: which("lemond", extra=[APPS_DIR / "lemonade/**/lemond"]),
        start=lambda m, port=None: ([which("lemond", extra=[APPS_DIR / "lemonade/**/lemond"])], None)),
    "openwebui": dict(
        label="Open WebUI", root=False, size="~900 MB",
        note="Interfață de chat în browser, prin Docker, accesibilă doar de pe acest calculator. Vede modelele din "
             "Ollama și modelul încărcat cu llama.cpp. La prima deschidere îți faci un cont local.",
        install=_webui_install, uninstall=_webui_uninstall, find=lambda: WEBUI_BOX if _webui_box() else None,
        start=lambda m, port=None: (["docker", "start", WEBUI_BOX], None), stop_cmd=_webui_stop,
        running=lambda: _webui_box() == "running"),
    "strata": dict(
        label="Strata", root=False, size="~100 MB + modele",
        note=f"Modele MoE mari pe placă + RAM + SSD (API OpenAI pe portul {STRATA_PORT}). Alege modelul „⚡ Strata” "
             "la Pornește; prima pornire descarcă motorul și modelul. Pe P5000 (Pascal) e experimental.",
        install=_strata_install, uninstall=_strata_uninstall, find=_strata_find, start=_strata_start,
        stop_cmd=_strata_stop, needs_model="strata"),
    "hermes-agent": dict(
        label="Hermes Agent", root=False, size="~300 MB",
        note="Agent în terminal (instalatorul oficial). Rulează-l cu `hermes` într-un terminal.",
        install=lambda o: run("curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- --skip-setup",
                              shell=True),
        uninstall=_hermes_uninstall, find=lambda: which("hermes", extra=[LOCAL_BIN / "hermes"]), cli="hermes"),
    "pi": dict(
        label="Pi", root=False, size="~150 MB",
        note="Agent de programare în terminal (instalatorul oficial; aduce și Node.js).",
        install=lambda o: run("curl -fsSL https://pi.dev/install.sh | sh", shell=True),
        uninstall=lambda o: run("curl -fsSL https://pi.dev/install.sh | sh -s -- uninstall", shell=True),
        find=lambda: which("pi", extra=[LOCAL_BIN / "pi", HOME / ".local/share/pi*/**/bin/pi"]), cli="pi"),
    "openclaw": dict(
        label="OpenClaw", root=False, size="~200 MB",
        note="Agent (npm). Are nevoie de Node.js 22+ (îl poate folosi pe cel adus de Pi).",
        install=_openclaw_install, uninstall=_openclaw_uninstall,
        find=lambda: which("openclaw", extra=[LOCAL_BIN / "openclaw"]), cli="openclaw"),
}

MAC_ONLY = ["Llama", "Draw Things", "DiffusionBee", "JoyFusion", "MLX LM"]


# ----------------------------------------------------------------------------- stare
def find(key):
    try:
        return APPS[key]["find"]()
    except Exception:
        return None


def _procs(key):
    """Procesele pornite din folderul aplicației (rămân găsite și după repornirea HF Lab)."""
    import psutil
    root = str(APPS_DIR / key)
    out = []
    for pr in psutil.process_iter(["cmdline"]):
        try:
            cmd = pr.info["cmdline"] or []
            if cmd and cmd[0].startswith(root):
                # serverele llama.cpp pe alte porturi (⚖️ Două modele) nu sunt „serverul principal”
                if key == "llama.cpp" and "--port" in cmd and cmd[cmd.index("--port") + 1] != "8080":
                    continue
                out.append(pr)
        except Exception:
            pass
    return out


def server_running(key):
    if APPS.get(key, {}).get("running"):
        return APPS[key]["running"]()
    p = SERVERS.get(key)
    return (p is not None and p.poll() is None) or bool(_procs(key))


def server_url(key):
    import hf_apps
    return hf_apps.SERVER_PRESETS.get(APPS[key]["label"])


def server_state(key, installed):
    a = APPS[key]
    if not installed:
        return "—"
    if a.get("cli"):
        return "💻 agent în terminal"
    url = server_url(key)
    import hf_apps
    if url and hf_apps.server_models(url, timeout=0.4) is not None:
        return "🟢 pornit"
    if server_running(key):
        if a.get("running"):
            return "🟢 pornit"
        return "🪟 deschisă (pornește serverul din aplicație)" if a.get("gui") else "⏳ pornește…"
    return "⚪ oprit"


LABEL_TO_KEY = {a["label"]: k for k, a in APPS.items()}


def status_snapshot():
    """{key: (instalat_text, server_text)} — calculat o singură dată pe reîmprospătare."""
    snap = {}
    for key, a in APPS.items():
        path = find(key)
        info = read_info(key)
        ver = " · ".join(x for x in (info.get("version"), {"cuda-13.5": "CUDA", "cuda-12.8": "CUDA 12",
                                                           "vulkan": "Vulkan", "cpu": "CPU"}.get(info.get("variant", ""))) if x)
        inst = ("✅ instalat" + (f" ({ver})" if ver else "")) if path else "nu e instalat"
        snap[key] = (inst, server_state(key, bool(path)))
    return snap


def status_rows(snap=None):
    """Rânduri pentru tabel: [aplicație, instalat, server, instalare, mărime, detalii]."""
    snap = snap or status_snapshot()
    rows = []
    for key, a in APPS.items():
        inst, srv = snap[key]
        rows.append([a["label"], inst, srv, "🔐 cere parola" if a["root"] else "fără parolă", a["size"], a["note"]])
    for label in MAC_ONLY:
        rows.append([label, "—", "—", "doar macOS", "", "Nu rulează pe Linux / T7910."])
    return rows


# ----------------------------------------------------------------------------- actualizări
LATEST = {"t": 0, "versions": {}}
LATEST_SRC = {"llama.cpp": lambda: github_asset("ggml-org/llama.cpp", lambda n: "bin-ubuntu" in n)[2],
              "jan": lambda: github_asset("janhq/jan", lambda n: n.endswith("_amd64.AppImage"))[2],
              "strata": lambda: _strata_latest(), "unsloth": lambda: _get_json("https://pypi.org/pypi/unsloth/json")["info"]["version"],
              "openwebui": lambda: github_latest("open-webui/open-webui")}
MIN_STEP = {"llama.cpp": 100}  # llama.cpp are mai multe versiuni pe zi: anunțăm abia după ~100 de versiuni


def _get_json(url):
    r = httpx.get(url, timeout=20, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def _strata_latest():
    r = httpx.get(f"{STRATA_RELEASE}/install-manifest.txt", timeout=20, follow_redirects=True)
    r.raise_for_status()
    return next(ln.split()[1] for ln in r.text.splitlines() if ln.startswith("linux-x86_64 "))


def installed_version(key):
    if key == "strata":
        cur = STRATA_DATA / "terminal/current"
        return cur.resolve().name if cur.exists() else None
    if key == "unsloth":
        hits = glob.glob(str(APPS_DIR / "unsloth/venv/lib/python*/site-packages/unsloth-*.dist-info"))
        return Path(hits[0]).name.removeprefix("unsloth-").removesuffix(".dist-info") if hits else None
    return read_info(key).get("version")


def newer(new, cur, step=1):
    a, b = ([int(x) for x in re.findall(r"\d+", str(v))] for v in (new, cur))
    return bool(a and b) and (a[0] - b[0] >= step if step > 1 else a > b)


def _refresh_latest():
    for key, fn in LATEST_SRC.items():
        try:
            LATEST["versions"][key] = fn()
        except Exception:
            pass


def update_available(key):
    """Versiunea nouă (dacă e mai nouă decât cea instalată). Verificat în fundal cel mult o dată la 6 ore."""
    if time.time() - LATEST["t"] > 6 * 3600:
        LATEST["t"] = time.time()
        threading.Thread(target=_refresh_latest, daemon=True).start()
    new, cur = LATEST["versions"].get(key), installed_version(key)
    return new if new and cur and newer(new, cur, MIN_STEP.get(key, 1)) else None


def update(key, opts=None):
    a = APPS[key]
    if not find(key):
        return f"{a['label']} nu e instalat."
    if a.get("start") and server_running(key):
        stop(key)
    return start_job(key, "Actualizare", lambda: a["install"](opts or {}))


def checkbox_choices(snap=None):
    """Căsuțe de bifat: eticheta conține starea live, valoarea e cheia aplicației."""
    snap = snap or status_snapshot()
    out = []
    for key, a in APPS.items():
        inst, srv = snap[key]
        icon = "✅" if inst.startswith("✅") else "⬜"
        state = srv if inst.startswith("✅") else "neinstalat"
        new = update_available(key) if inst.startswith("✅") else None
        out.append((f"{icon} {a['label']} · {state}" + (f" · ⬆️ nou: {new}" if new else ""), key))
    return out


# ----------------------------------------------------------------------------- acțiuni (în fundal)
def _job(key, action, fn):
    JOB.update(status="running", app=key, action=action, progress=None)
    JOB["cancel"].clear()
    label = APPS[key]["label"]
    log(f"▶ {action} {label}…")
    try:
        fn()
        log(f"✅ Gata: {action} {label}.")
        JOB["status"] = "done"
    except Exception as e:
        log(f"❌ {action} {label} a eșuat: {e}")
        JOB["status"] = "error"
    finally:
        JOB["seq"] += 1  # fiecare fereastră își reîmprospătează tabelul când vede un seq nou


def start_job(key, action, fn):
    if JOB["status"] == "running":
        return f"Așteaptă: rulează deja „{JOB['action']} {APPS[JOB['app']]['label']}”."
    JOB["log"] = []
    JOB["status"] = "running"
    threading.Thread(target=_job, args=(key, action, fn), daemon=True).start()
    return f"⏳ {action} {APPS[key]['label']}…"


def run_queue(tasks):
    """Rulează pe rând (key, acțiune, funcție) într-un singur fir de fundal."""
    if JOB["status"] == "running":
        return f"Așteaptă: rulează deja „{JOB['action']} {APPS[JOB['app']]['label']}”."

    def worker():
        for key, action, fn in tasks:
            _job(key, action, fn)
    JOB["log"] = []
    JOB["status"] = "running"
    threading.Thread(target=worker, daemon=True).start()
    return "⏳ " + ", ".join(f"{a} {APPS[k]['label']}" for k, a, _ in tasks) + "…"


def install(key, opts=None):
    if find(key):
        return f"{APPS[key]['label']} e deja instalat. Pentru actualizare: dezinstalează și instalează din nou."
    return start_job(key, "Instalare", lambda: APPS[key]["install"](opts or {}))


def uninstall(key, opts=None):
    if not find(key):
        return f"{APPS[key]['label']} nu e instalat."
    stop(key)
    return start_job(key, "Dezinstalare", lambda: APPS[key]["uninstall"](opts or {}))


def start(key, model=None):
    a = APPS[key]
    if not find(key):
        return f"{a['label']} nu e instalat."
    if a.get("start_root"):
        return start_job(key, "Pornire", lambda: run_root(a["start_root"]))
    if a.get("cli"):
        return f"{a['label']} e un agent în terminal: deschide un terminal și rulează `{a['cli']}`."
    if not a.get("start"):
        return f"{a['label']} pornește automat (n-are server separat)."
    if server_running(key):
        return f"{a['label']} rulează deja."
    try:
        cmd, env = a["start"](model)
    except Exception as e:
        return f"❌ {e}"
    logf = open(APPS_DIR / f"{key}.log", "w")
    SERVERS[key] = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env,
                                    start_new_session=True)
    return (f"🟢 {a['label']} pornit (`{' '.join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))}`). "
            + ("Fereastra aplicației se deschide pe ecran." if a.get("gui") else
               "Starea trece pe 🟢 pornit în câteva secunde, când modelul e încărcat."))


def stop(key):
    a = APPS[key]
    if a.get("stop_root"):
        if JOB["status"] == "running":
            return "Așteaptă să se termine acțiunea curentă."
        return start_job(key, "Oprire", lambda: run_root(a["stop_root"]))
    p = SERVERS.pop(key, None)
    stopped = False
    if a.get("stop_cmd"):  # server care rulează independent (ex. Strata: `strata launch --stop`)
        if p and p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
        return f"⏹️ {a['label']} oprit." if a["stop_cmd"]() else f"{a['label']} nu rulează."
    if p and p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(10)
        except Exception:
            os.killpg(p.pid, signal.SIGKILL)
        stopped = True
    for pr in _procs(key):  # pornit dintr-o sesiune anterioară a HF Lab
        try:
            pr.terminate()
            pr.wait(10)
        except Exception:
            try:
                pr.kill()
            except Exception:
                pass
        stopped = True
    return f"⏹️ {a['label']} oprit." if stopped else f"{a['label']} nu rulează (din HF Lab)."


def server_log(key, lines=30):
    f = APPS_DIR / f"{key}.log"
    if not f.exists():
        return ""
    return "\n".join(f.read_text(errors="replace").splitlines()[-lines:])


def cancel_job():
    if JOB["status"] != "running":
        return "Nu rulează nimic."
    JOB["cancel"].set()
    if JOB.get("proc"):
        JOB["proc"].terminate()
    return "Se anulează…"
