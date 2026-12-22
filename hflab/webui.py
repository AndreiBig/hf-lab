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


HELP = ("Modelele din **Ollama** apar direct în Open WebUI. Ca să apară și modelul încărcat în HF Lab cu "
        "**llama.cpp** (GGUF de pe disc sau HDD, Strata GGUF, modele mari pe placă + RAM), pornește legătura de mai jos.")


# ----------------------------------------------------------------------------- punte llama.cpp → Open WebUI (Docker)
# llama.cpp din HF Lab ascultă doar pe 127.0.0.1; containerele nu ajung acolo. Puntea ascultă pe adresa plăcii de rețea
# Docker (docker0, de obicei 172.17.0.1, nevăzută din rețeaua locală) și trimite totul la 127.0.0.1:8080.
# În Open WebUI: Admin → Settings → Connections → OpenAI API → http://host.docker.internal:8080/v1
BRIDGE = {"server": None, "ollama": None, "loop": None, "addr": None, "error": ""}
LLAMA_PORT = 8080
CONTAINER_URL = f"http://host.docker.internal:{LLAMA_PORT}/v1"


def docker_ip():
    """Adresa calculatorului pe rețeaua Docker (docker0), ex. 172.17.0.1; None fără Docker."""
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "docker0"], capture_output=True, text=True,
                             timeout=3).stdout
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", out)
        return m.group(1) if m else None
    except Exception:
        return None


async def _pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _handle(c_reader, c_writer, port=None):
    import asyncio
    try:
        s_reader, s_writer = await asyncio.open_connection("127.0.0.1", port or LLAMA_PORT)
    except OSError:  # niciun model încărcat în HF Lab
        body = b'{"error":{"message":"HF Lab: niciun model incarcat in llama.cpp"}}'
        c_writer.write(b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\nContent-Length: "
                       + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
        await c_writer.drain()
        c_writer.close()
        return
    await asyncio.gather(_pipe(c_reader, s_writer), _pipe(s_reader, c_writer))


def _local_ollama():
    """Portul lui Ollama, dacă ascultă doar pe acest calculator (instalarea obișnuită); altfel None."""
    from urllib.parse import urlsplit
    import hf_apps
    url = urlsplit(hf_apps._ollama_url())
    return (url.port or 11434) if url.hostname in ("127.0.0.1", "localhost") else None


def bridge_start():
    """Pornește puntea (o singură dată per proces). Întoarce textul de stare."""
    import asyncio
    import threading
    if BRIDGE["server"]:
        return bridge_status()
    ip = docker_ip()
    if not ip:
        BRIDGE["error"] = "Docker nu are rețeaua docker0 pe acest calculator."
        return bridge_status()
    ready = threading.Event()

    def run():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            BRIDGE["server"] = loop.run_until_complete(asyncio.start_server(_handle, ip, LLAMA_PORT))
            BRIDGE.update(loop=loop, addr=f"{ip}:{LLAMA_PORT}", error="")
        except OSError as e:
            BRIDGE["error"] = (f"adresa {ip}:{LLAMA_PORT} e ocupată (probabil puntea rulează deja în altă "
                               f"fereastră HF Lab, ceea ce e în regulă)" if e.errno == 98 else str(e))
            ready.set()
            return
        port = _local_ollama()
        if port:  # Ollama ascultă doar pe 127.0.0.1: containerele ajung la el tot prin punte
            try:
                BRIDGE["ollama"] = loop.run_until_complete(asyncio.start_server(
                    lambda r, w: _handle(r, w, port), ip, port))
            except OSError:
                pass
        ready.set()
        loop.run_forever()
    threading.Thread(target=run, daemon=True, name="webui-bridge").start()
    ready.wait(5)
    return bridge_status()


def bridge_stop():
    srv, loop = BRIDGE["server"], BRIDGE["loop"]
    if srv and loop:
        loop.call_soon_threadsafe(srv.close)
        if BRIDGE.get("ollama"):
            loop.call_soon_threadsafe(BRIDGE["ollama"].close)
        loop.call_soon_threadsafe(loop.stop)
    BRIDGE.update(server=None, ollama=None, loop=None, addr=None, error="")
    return bridge_status()


def bridge_status():
    if BRIDGE["server"]:
        return (f"🟢 Legătura e activă pe `{BRIDGE['addr']}` (doar pentru containerele Docker, nu pentru rețea).\n\n"
                f"În Open WebUI, o singură dată: **Admin → Settings → Connections → OpenAI API → +**, "
                f"URL `{CONTAINER_URL}`, cheie `hflab` (orice text). Apoi modelul încărcat în HF Lab apare în lista de "
                "modele din Open WebUI; când schimbi modelul în HF Lab, Open WebUI îl folosește pe cel nou.")
    if BRIDGE["error"]:
        return f"⚠️ {BRIDGE['error']}"
    return "⚪ Legătura e oprită: Open WebUI vede doar modelele din Ollama."


def bridge_toggle(on):
    _prefs.put("webui_bridge", bool(on))
    return bridge_start() if on else bridge_stop()
