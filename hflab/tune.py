"""Reglaj automat: pornește modelul cu câteva setări llama.cpp, măsoară viteza reală și le păstrează pe cele mai bune."""
import os
import signal
import subprocess
import threading
import time

import httpx
import psutil

import app_manager as manager
from . import engine, local, prefs
from .core import MODELS_DIR

PORT = 8087
STOP = threading.Event()
LOCK = threading.Lock()
CTX = (8192, 16384, 32768, 65536)
LIMIT = 12 * 60  # după atâtea secunde nu mai pornesc încercări noi
KEYS = ("nctx", "ngl", "kv", "draft", "threads", "numa")
PROMPT = ("HF Lab este o aplicație locală pentru modele de limbaj. " * 40
          + "\nScrie o funcție Python care citește un fișier CSV și calculează media fiecărei coloane, apoi explic-o.\n")


def _key(model):
    return str(MODELS_DIR / model)


def settings(model):
    """Setările măsurate pentru model pe calculatorul acesta, sau None."""
    t = (prefs.get("tuned") or {}).get(_key(model))
    return t if t and t.get("machine") == prefs.machine() else None


def active(model):
    return settings(model) if prefs.get("profile") == "tuned" else None


def card_options(model):
    """Opțiunile llama.cpp pentru pornirea de pe card: cele reglate, altfel cele din Testare."""
    t = settings(model) or {k: prefs.get(k) for k in KEYS}
    where, _, ram = engine.placement(model)
    draft = engine.pick_draft(model, t["draft"])[0] if where == "gpu" else None
    numa = t["numa"] if t["numa"] is not None else manager.numa_nodes() > 1
    return dict(ctx=int(t["nctx"] or 0), ngl=int(t["ngl"] if t["ngl"] is not None else -1), kv=t["kv"], draft=draft or "",
                threads=int(t["threads"] or 0), numa=bool(numa), port=8080, load="none" if ram else "",
                gpus=prefs.get("gpus", "auto"), split=prefs.get("split", ""))


def _run(path, conf, load):
    """O încercare: (tok/s, tok/s la citirea promptului) sau None dacă nu pornește ori nu încape."""
    draft = engine.pick_draft(path, conf["draft"])[0] or ""
    opts = dict(ctx=conf["nctx"], ngl=conf["ngl"], kv=conf["kv"], draft=draft, threads=conf["threads"], numa=conf["numa"],
                load=load, port=PORT, gpus=prefs.get("gpus", "auto"), split=prefs.get("split", ""))
    cmd, env = manager._llamacpp_start(str(path), PORT, opts)
    url = f"http://127.0.0.1:{PORT}"
    with open(manager.APPS_DIR / "reglaj.log", "w") as out:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    try:
        end = time.time() + 900
        while True:
            if STOP.is_set():
                raise InterruptedError
            if p.poll() is not None or time.time() > end:
                return None
            try:
                if httpx.get(url + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.5)
        if conf["ngl"] > 0 and 0 < engine.gpu_free_bytes() < 300 * 2 ** 20:
            return None  # fără rezervă pe placă, ecranul și restul programelor ar avea de suferit
        rates, n = [], 8
        for _ in range(3):  # prima e doar încălzire și spune cât de lungi să fie celelalte (~8 s fiecare)
            body = {"prompt": PROMPT, "n_predict": n, "ignore_eos": True, "temperature": 0, "cache_prompt": False}
            r = _ask(url, body, p)
            if r is None:
                return None
            rates.append((r["predicted_per_second"], r["prompt_per_second"]))
            n = min(128, max(24, int(rates[0][0] * 8)))
        return tuple(sum(x) / 2 for x in zip(*rates[1:]))
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait(10)


def _ask(url, body, proc):
    """Cererea rulează într-un fir separat, ca anularea să nu aștepte un model lent."""
    box = {}

    def go():
        try:
            box["r"] = httpx.post(url + "/completion", json=body, timeout=600).json()["timings"]
        except (httpx.HTTPError, ValueError, KeyError):
            pass
    t = threading.Thread(target=go, daemon=True)
    t.start()
    while t.is_alive():
        if STOP.is_set():
            raise InterruptedError
        t.join(.3)
    return box.get("r") if proc.poll() is None else None


def _label(c):
    ngl = "toate pe placă" if c["ngl"] > 0 else "straturi automat"
    return (f"context {c['nctx']} · {ngl} · {c['threads']} fire" + (" · NUMA" if c["numa"] else "")
            + (" · ajutător" if c["draft"] else ""))


def search(path, measure):
    """Generator de (setări, rezultat) pentru fiecare încercare; întoarce (cele mai bune setări, viteza lor, viteza inițială)."""
    phys = psutil.cpu_count(logical=False) or 4
    meta = engine.gguf_meta(path)
    top = meta.get(f"{meta.get('general.architecture', '')}.context_length") or CTX[-1]
    ladder = [c for c in CTX if c <= top] or [int(top)]
    t0 = time.time()
    best = dict(nctx=ladder[0], ngl=-1, kv="q8_0", draft="", threads=phys, numa=manager.numa_nodes() > 1)

    def attempt(**change):
        conf = {**best, **change}
        out = measure(conf)
        return conf, out

    conf, first = attempt()
    yield conf, first
    if not first:
        return None, 0, 0
    speed, base = first[0], first[0]
    full = False
    if engine.placement(path)[0] == "gpu":  # încape pe placă: cel mai mare context care nu încetinește
        for ctx in ladder:
            if time.time() - t0 > LIMIT:
                break
            conf, r = attempt(nctx=ctx, ngl=99)
            yield conf, r
            if not r or r[0] < speed * .9:
                break
            best, speed, full = conf, max(speed, r[0]), True
        if full and time.time() - t0 < LIMIT and engine.pick_draft(path, "auto")[0]:
            conf, r = attempt(draft="auto")
            yield conf, r
            if r and r[0] > speed * 1.1:
                best, speed = conf, r[0]
    if not full:  # o parte rămâne pe procesor: contează firele și împărțirea pe procesoare
        tries = [{"threads": n} for n in sorted({max(1, phys // 2), psutil.cpu_count() or phys} - {phys})]
        if manager.numa_nodes() > 1:
            tries.append({"numa": not best["numa"]})
        if len(ladder) > 1:
            tries.append({"nctx": ladder[1]})
        for change in tries:
            if time.time() - t0 > LIMIT:
                break
            conf, r = attempt(**change)
            yield conf, r
            if r and r[0] > speed * (.9 if "nctx" in change else 1.05):
                best, speed = conf, r[0]
    return best, speed, base


def tune(model):
    """Pentru buton: generator de Markdown. Golește întâi memoria, ca măsurătoarea să fie corectă."""
    from . import downloads, face_run, loading
    path = MODELS_DIR / (model or "")
    if not model or not str(model).endswith(".gguf") or model not in {v for _, v in local.local_choices()}:
        yield "Alege întâi un model GGUF în „Model local”."
        return
    if not manager.find("llama.cpp"):
        yield "⚠️ Instalează întâi llama.cpp din Personalizare → Interfețe."
        return
    why = face_run._busy() or ("rulează o descărcare sau o instalare" if downloads.DL["status"] == "running"
                               or manager.JOB["status"] == "running" else "")
    if why:
        yield f"⚠️ Nu am început reglajul: {why}."
        return
    if not LOCK.acquire(blocking=False):
        yield "⏳ Un reglaj rulează deja."
        return
    STOP.clear()
    rows = []
    try:
        yield "⏳ Golesc memoria…"
        text = loading.free_all()
        if text.startswith("⚠️"):
            yield text
            return
        time.sleep(2)
        load = "none" if engine.placement(path)[2] else ""
        result, box = None, {}

        def work():
            try:
                gen = search(path, lambda c: (box.update(now=c), _run(path, c, load))[1])
                while True:
                    try:
                        rows.append(next(gen))
                        box["now"] = None
                    except StopIteration as end:
                        box["result"] = end.value
                        return
            except InterruptedError:
                box["stopped"] = True
            except Exception as e:  # noqa: BLE001 - ajunge în mesajul de pe ecran
                box["error"] = str(e)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        while t.is_alive():
            now = box.get("now")
            yield f"⏳ Încercarea {len(rows) + 1}: {_label(now) if now else 'pregătesc…'}\n\n" + table(rows)
            t.join(1)
        if box.get("stopped"):
            yield "Reglaj oprit; setările au rămas cum erau.\n\n" + table(rows)
            return
        if box.get("error"):
            yield f"❌ Reglajul a eșuat: {box['error']}\n\n" + table(rows)
            return
        result, speed, base = box["result"]
        if not result:
            yield "❌ Modelul nu a pornit nici cu setările automate. Vezi `reglaj.log` din folderul aplicațiilor.\n\n" + table(rows)
            return
        prefs.put("tuned", {**(prefs.get("tuned") or {}), _key(model): {
            **result, "rate": round(speed, 1), "machine": prefs.machine(), "date": time.strftime("%Y-%m-%d")}})
        prefs.put("profile", "tuned")
        yield (f"✅ **{engine.short_name(model)}**: {speed:.1f} tok/s cu {_label(result)}. "
               f"Pornirea automată de la început avea {base:.1f} tok/s. Setările se aplică la fiecare încărcare a modelului.\n\n"
               + table(rows))
    finally:
        STOP.set()  # dacă pagina s-a închis, încercarea curentă se oprește și ea
        LOCK.release()


def table(rows):
    if not rows:
        return ""
    return "| Setări | Generare | Citirea promptului |\n|---|---|---|\n" + "\n".join(
        f"| {_label(c)} | " + (f"{r[0]:.1f} tok/s | {r[1]:.0f} tok/s |" if r else "nu încape | |") for c, r in rows)


def cancel():
    if LOCK.locked():
        STOP.set()


def status(model):
    t = settings(model) if model and str(model).endswith(".gguf") else None
    return (f"Reglat pe {t['date']}: {t['rate']:g} tok/s · {_label(t)}." if t
            else "Modelul ales nu a fost încă reglat pe acest calculator." if model else "")
