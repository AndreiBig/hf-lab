"""Open WebUI local: găsește instanțele pornite (Docker sau instalare pip) pentru butonul din Testare."""
import re
import subprocess

import httpx

import hflab.prefs as _prefs

_CACHE = {}


def _docker_instances():
    try:
        out = subprocess.run(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Ports}}"],
                             capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return []
    found = []
    for line in out.splitlines():
        name, image, ports = (line.split("\t") + ["", ""])[:3]
        if "open-webui" not in image:
            continue
        m = re.search(r"(?:(\d+\.\d+\.\d+\.\d+|\[::\]):)?(\d+)->8080/tcp", ports)
        if not m:
            continue
        port, public = m.group(2), (m.group(1) or "0.0.0.0") in ("0.0.0.0", "[::]")
        ollama = ""
        try:
            env = subprocess.run(["docker", "inspect", name, "--format", "{{range .Config.Env}}{{println .}}{{end}}"],
                                 capture_output=True, text=True, timeout=5).stdout
            ollama = "Ollama" if re.search(r"^OLLAMA_BASE_URLS?=.+", env, re.M) else ""
        except Exception:
            pass
        found.append({"name": name, "url": f"http://127.0.0.1:{port}", "port": int(port), "public": public,
                      "ollama": ollama})
    return found


def _looks_like_webui(url):
    try:
        r = httpx.get(url, timeout=1.5)
        return r.status_code == 200 and "Open WebUI" in r.text
    except Exception:
        return False


def instances(refresh=False):
    """[{name, url, port, public, ollama}] — Docker întâi, apoi o instalare pip pe porturile obișnuite."""
    if refresh or "list" not in _CACHE:
        found = _docker_instances()
        ports = {f["port"] for f in found}
        for port in (3000, 8888):  # `open-webui serve --port 3000` (8080 e ocupat de llama.cpp în HF Lab)
            if port not in ports and _looks_like_webui(f"http://127.0.0.1:{port}"):
                found.append({"name": "open-webui", "url": f"http://127.0.0.1:{port}", "port": port, "public": False,
                              "ollama": ""})
        _CACHE["list"] = sorted(found, key=lambda f: f["port"])
    return _CACHE["list"]


def choices(refresh=False):
    return [(f"{f['name']} · port {f['port']}" + (" · vizibil în rețea" if f["public"] else " · doar local")
             + (" · legat de Ollama" if f["ollama"] else ""), f["url"]) for f in instances(refresh)]


def current_url(refresh=False):
    """Instanța aleasă în Setări, dacă rulează; altfel prima găsită; None dacă nu e niciuna."""
    urls = [f["url"] for f in instances(refresh)]
    saved = _prefs.get("webui_url")
    return saved if saved in urls else (urls[0] if urls else None)


def button_update(refresh=True):
    import gradio as gr
    url = current_url(refresh)
    return gr.update(link=url, visible=bool(url))


HELP = ("Modelele din **Ollama** apar direct în Open WebUI. Modelele pornite cu **llama.cpp** în HF Lab ascultă doar "
        "pe acest calculator (127.0.0.1:8080), așa că Open WebUI din Docker nu le vede; ca să le vezi și acolo, "
        "le poți adăuga în Ollama.")
