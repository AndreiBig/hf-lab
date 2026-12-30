"""Coada de noapte: descărcări, benchmark, clasament, loturi și antrenări, una după alta, cu raport la final.

Lista stă în coada.json, deci rămâne și după repornirea aplicației. Lucrările pornesc doar dacă apeși „Pornește acum”
sau dacă ai pus o oră."""
import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta

import gradio as gr

from . import batch, codetest, downloads, engine as _engine, lora, quality, ranking, tools, work
from .confirmation import confirmed
from .core import BASE, friendly_error

STORE = BASE / "coada.json"
REPORTS = BASE / "rapoarte"
KINDS = {"download": "Descărcare", "bench": "Benchmark de viteză", "quality": "Test de calitate", "code": "Teste de cod", "rank": "Clasament pe întrebările tale",
         "batch": "Lucru în lot", "train": "Antrenare LoRA"}
STATES = {"wait": "în așteptare", "run": "rulează", "done": "gata", "fail": "eșuat", "stop": "oprit"}
STOP = threading.Event()
RUN = {"thread": None, "awake": None, "note": "", "timer": None}
LOCK = threading.RLock()
LATE = timedelta(hours=8)  # calculatorul era închis la ora aleasă: mai pornește doar în acest interval


def load():
    try:
        data = json.loads(STORE.read_text())
        jobs = [j for j in data["jobs"] if j["kind"] in KINDS and j["state"] in STATES]
        return {"at": data.get("at") or "", "jobs": jobs}
    except (OSError, ValueError, KeyError, TypeError):
        return {"at": "", "jobs": []}


def _save(data):
    temp = STORE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    temp.replace(STORE)


def _update(job_id, **values):
    with LOCK:
        data = load()
        for j in data["jobs"]:
            if j["id"] == job_id:
                j.update(values)
        _save(data)


def running():
    return bool(RUN["thread"] and RUN["thread"].is_alive())


def add(kind, title, args):
    with LOCK:
        data = load()
        if any(j["state"] == "wait" and j["kind"] == kind and j["args"] == args for j in data["jobs"]):
            return "Lucrarea este deja în coadă."
        data["jobs"].append({"id": uuid.uuid4().hex[:8], "kind": kind, "title": title[:120], "args": args, "state": "wait", "note": ""})
        _save(data)
        waiting = sum(j["state"] == "wait" for j in data["jobs"])
    return (f"🌙 Pus în coada de noapte: **{title}** ({waiting} în așteptare). "
            + (f"Pornește la {when(data['at'])}." if data["at"] else "Alege ora sau pornește din Teste → Coada de noapte."))


# ----------------------------------------------------------------------------- butoanele „Pune în coada de noapte”
def _need(value, text):
    if not value:
        raise gr.Error(text, print_exception=False)


def add_download(repo, files, dest):
    _need((repo or "").strip(), "Alege întâi un model.")
    return add("download", repo.strip(), {"repo": repo.strip(), "files": list(files or []), "dest": dest or ""})


def _names(models):
    return ", ".join(_engine.short_name(m) for m in models)


def add_bench(models, prompt, tokens, runs, *settings):
    _need(models, "Bifează cel puțin un model.")
    return add("bench", _names(models), {"models": list(models), "prompt": prompt, "tokens": int(tokens), "runs": int(runs),
                                         "settings": list(settings)})


def add_quality(models, *settings):
    _need(models, "Bifează cel puțin un model.")
    return add("quality", _names(models), {"models": list(models), "settings": list(settings)})


def add_code(models, *settings):
    _need(models, "Alege cel puțin un model.")
    return add("code", _names(models), {"models": list(models), "settings": list(settings)})


def add_rank(models, judge, *settings):
    _need(models, "Bifează cel puțin un model.")
    _need(ranking.questions(), "Scrie și salvează întâi întrebările tale.")
    return add("rank", _names(models), {"models": list(models), "judge": judge or "", "settings": list(settings)})


def add_batch(folder, deep, instruction, cols, model, again, *settings):
    _need((instruction or "").strip(), "Scrie ce să facă modelul cu fiecare fișier.")
    _need(model, "Pentru coada de noapte alege modelul din listă: cel încărcat acum poate fi altul la noapte.")
    try:
        files = batch.scan(folder, deep)
    except (RuntimeError, OSError) as error:
        raise gr.Error(str(error), print_exception=False) from None
    _need(files, "Nu am găsit poze sau texte în folder.")
    return add("batch", f"{folder.strip()} ({len(files)} fișiere)", {
        "folder": folder, "deep": bool(deep), "instruction": instruction, "cols": cols, "model": model, "again": bool(again),
        "settings": list(settings)})


def add_train(base, files, name, preset, epochs, max_len, size, accum, free_ollama, general, engine):
    _need(base, "Alege modelul de bază.")
    _need(files, "Alege datele de antrenare.")
    return add("train", (name or "").strip() or f"pe {os.path.basename(str(base))}", {
        "base": base, "files": list(files), "name": name, "preset": preset, "epochs": epochs, "max_len": max_len, "batch": size,
        "accum": accum, "free_ollama": bool(free_ollama), "general": bool(general), "engine": engine})


# ----------------------------------------------------------------------------- execuția
def _pause(seconds):
    if STOP.wait(seconds):
        raise InterruptedError


def _last(generator):
    """Consumă o lucrare care raportează pe parcurs; ultimul text e rezultatul."""
    note = ""
    for item in generator:
        note = item[-1] if isinstance(item[-1], str) else note
        RUN["note"] = note
        if STOP.is_set():
            generator.close()
            raise InterruptedError
    return note


def _download(a):
    while downloads.DL["status"] == "running" or downloads.DL["queue"]:  # nu mă amestec în ce ai pornit tu
        RUN["note"] = "aștept să se termine descărcarea pornită din Caută modele"
        _pause(2)
    said = downloads.start_download(a["repo"], a["files"], a["dest"])
    worker = downloads.DL["thread"]
    if not said.startswith("⏳"):
        raise RuntimeError(said)
    while worker.is_alive():
        d = downloads.DL
        RUN["note"] = f"{100 * d['done'] / d['total']:.0f}% · {d['speed'] / 1e6:.0f} MB/s" if d["total"] else d["msg"]
        if STOP.wait(1):
            downloads.stop_download()
            worker.join(30)
            raise InterruptedError
    if downloads.DL["repo"] == a["repo"] and downloads.DL["status"] != "done":
        raise RuntimeError(downloads.DL["msg"])
    return downloads.DL["msg"]


def _train(a):
    while lora.running():
        RUN["note"] = "aștept să se termine antrenarea pornită din Antrenare"
        _pause(2)
    _engine.unload_model()
    lora.start(a["base"], a["files"], a["name"], a["preset"], a["epochs"], a["max_len"], a["batch"], a["accum"], a["free_ollama"],
               a["general"], a["engine"])
    job = lora.JOB["dir"]
    while lora.running():
        steps = lora.read_log(job)
        RUN["note"] = next((f"pasul {s['step']} / {s.get('steps', '?')}" for s in reversed(steps) if "step" in s), "se pregătește")
        if STOP.wait(2):
            lora.stop()
            lora.JOB["proc"].wait(300)
            raise InterruptedError
    text = lora.status(str(job))[0]
    if lora.JOB["proc"].returncode or not (job / "adaptor").exists():
        raise RuntimeError(text[:600] or "Antrenarea s-a oprit cu eroare.")
    return text


def _failed(note):
    """Lucrările de testare își scriu singure erorile; aici aflu dacă a reușit măcar ceva."""
    return note.lstrip().startswith(("⚠️", "❌")) and "✅" not in note


def execute(job):
    a = job["args"]
    s = a.get("settings")
    if job["kind"] == "download":
        return _download(a)
    if job["kind"] == "train":
        return _train(a)
    if job["kind"] == "bench":
        note = _last(tools.run_compare(a["models"], a["prompt"], a["tokens"], a["runs"], *s, progress=lambda *x, **k: None))
    elif job["kind"] == "quality":
        note = _last(quality.ui_quality_compare(a["models"], *s, progress=lambda *x, **k: None))
    elif job["kind"] == "code":
        note = _last(codetest.run(a["models"], s))
    elif job["kind"] == "rank":
        note = _last(ranking.run(a["models"], a["judge"], s))
    else:
        note = _last(batch.run(a["folder"], a["deep"], a["instruction"], a["cols"], a["model"], a["again"], s))
    if _failed(note):
        raise RuntimeError(note.lstrip("⚠️❌ "))
    return note


def _awake(on):
    """Ține calculatorul treaz cât așteaptă sau lucrează coada (dacă sistemul permite)."""
    proc = RUN["awake"]
    if on and not (proc and proc.poll() is None):
        try:  # tail se închide singur dacă aplicația dispare
            RUN["awake"] = subprocess.Popen(["systemd-inhibit", "--what=sleep:idle", "--who=HF Lab", "--why=Coada de noapte", "--mode=block",
                                             "tail", f"--pid={os.getpid()}", "-f", "/dev/null"], stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            RUN["awake"] = None
    elif not on and proc:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, 15)
                proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        RUN["awake"] = None


def _report(done, started):
    REPORTS.mkdir(exist_ok=True)
    took = (time.time() - started) / 60
    good = sum(j["state"] == "done" for j in done)
    lines = [f"# Raportul cozii · {time.strftime('%d.%m.%Y %H:%M')}", "", f"{good} din {len(done)} lucrări reușite, în {took:.0f} minute.", ""]
    for j in done:
        lines += [f"## {'✅' if j['state'] == 'done' else '⏹' if j['state'] == 'stop' else '❌'} {KINDS[j['kind']]}: {j['title']}", "",
                  f"{j['minutes']:.0f} minute", "", j["note"] or "-", ""]
    path = REPORTS / f"{time.strftime('%Y%m%d-%H%M%S')}.md"
    path.write_text("\n".join(lines))
    return path


def _loop(claimed):
    work.NOW["night"] = threading.get_ident()
    done, started = [], time.time()
    try:
        _awake(True)
        while not STOP.is_set():
            job = next((j for j in load()["jobs"] if j["state"] == "wait"), None)
            if not job:
                break
            t0, RUN["note"] = time.time(), "pornește"
            _update(job["id"], state="run", note="")
            try:
                state, note = "done", execute(job)
            except InterruptedError:
                state, note = "stop", "Oprit de tine. O poți relua din listă."
            except Exception as error:  # o lucrare ratată nu le oprește pe celelalte
                state, note = "fail", (str(error) if isinstance(error, gr.Error) else friendly_error(error))[:1500]
            _update(job["id"], state=state, note=str(note))
            done.append({**job, "state": state, "note": str(note), "minutes": (time.time() - t0) / 60})
    finally:
        if done:
            _report(done, started)
        work.NOW["night"] = None
        work.release(claimed)
        RUN["note"] = ""
        if not load()["at"]:
            _awake(False)


def start():
    with LOCK:
        if running():
            return "Coada rulează deja."
        data = load()
        if not any(j["state"] == "wait" for j in data["jobs"]):
            return "Nu este nicio lucrare în așteptare."
        try:
            claimed = work.claim("coada de noapte")
        except RuntimeError as error:
            return f"⚠️ {error}"
        data["at"] = ""
        _save(data)
        STOP.clear()
        RUN["thread"] = threading.Thread(target=_loop, args=(claimed,), name="hflab-night", daemon=True)
        RUN["thread"].start()
    return "▶️ Coada a pornit."


def stop():
    if not running():
        return "Coada nu rulează."
    STOP.set()
    batch.STOP.set()
    ranking.STOP.set()
    codetest.STOP.set()
    return "⏹ Opresc lucrarea curentă. Celelalte rămân în așteptare."


def when(at):
    try:
        t = datetime.fromisoformat(at)
    except ValueError:
        return "-"
    return t.strftime("%H:%M" if t.date() == datetime.now().date() else "%d.%m, %H:%M")


def schedule(text):
    """„23:30” → prima dată când va fi ora aceasta; gol = fără pornire automată."""
    text = (text or "").strip()
    with LOCK:
        data = load()
        if not text:
            data["at"] = ""
            _save(data)
            if not running():
                _awake(False)
            return "Pornirea la oră fixă este oprită."
        m = re.fullmatch(r"([01]?\d|2[0-3])[:.]([0-5]\d)", text)
        _need(m, "Scrie ora ca 23:30.")
        now = datetime.now()
        at = now.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
        at += timedelta(days=at <= now)
        data["at"] = at.isoformat()
        _save(data)
    _awake(True)
    return f"🌙 Coada pornește la {when(data['at'])}. Lasă calculatorul pornit și HF Lab deschis ca serviciu; pagina poate fi închisă."


def tick(now=None):
    """Verificarea de fundal: a venit ora?"""
    data, now = load(), now or datetime.now()
    if not data["at"] or running():
        return False
    at = datetime.fromisoformat(data["at"])
    if now < at:
        return False
    if now - at > LATE or not any(j["state"] == "wait" for j in data["jobs"]):
        with LOCK:
            data["at"] = ""
            _save(data)
        _awake(False)
        return False
    return start().startswith("▶️")  # ocupat de o lucrare pornită de tine: mai încearcă peste 30 s


def start_scheduler(every=30):
    """Pornit o singură dată, din app.py. O lucrare întreruptă de închiderea aplicației revine în așteptare."""
    if RUN["timer"]:
        return
    with LOCK:
        data = load()
        for j in data["jobs"]:
            if j["state"] == "run":
                j.update(state="wait", note="întreruptă de închiderea aplicației")
        _save(data) if data["jobs"] or data["at"] else None
    if data["at"]:
        _awake(True)

    def loop():
        while True:
            try:
                tick()
            except Exception as error:
                RUN["note"] = str(error)[:200]
            time.sleep(every)
    RUN["timer"] = threading.Thread(target=loop, name="hflab-night-timer", daemon=True)
    RUN["timer"].start()


# ----------------------------------------------------------------------------- pagina
def choices():
    icons = {"wait": "🕓", "run": "▶️", "done": "✅", "fail": "❌", "stop": "⏹"}
    return [(f"{icons[j['state']]} {KINDS[j['kind']]}: {j['title']} · {STATES[j['state']]}", j["id"]) for j in load()["jobs"]]


def view():
    data = load()
    now = next((j for j in data["jobs"] if j["state"] == "run"), None)
    waiting = sum(j["state"] == "wait" for j in data["jobs"])
    text = (f"▶️ **{KINDS[now['kind']]}: {now['title']}**\n\n{RUN['note']}" if now and running() else
            f"🌙 Pornește la **{when(data['at'])}** · {waiting} în așteptare" if data["at"] else
            f"{waiting} lucrări în așteptare" if waiting else
            "Nimic în așteptare. Ce s-a făcut e în listă și în raport." if data["jobs"] else
            "Coada este goală. Butoanele „Pune în coada de noapte” sunt în Caută modele, Benchmark, Lucru în lot și Antrenare.")
    bad = [f"- {j['title']}: {j['note'].splitlines()[0][:200]}" for j in data["jobs"] if j["state"] == "fail" and j["note"]]
    return text + ("\n\n**Probleme**\n" + "\n".join(bad) if bad else "")


def reports():
    return [(datetime.strptime(p.stem, "%Y%m%d-%H%M%S").strftime("%d.%m.%Y, %H:%M"), str(p))
            for p in sorted(REPORTS.glob("[0-9]*-[0-9]*.md"), reverse=True)][:30]


def read_report(path):
    if path not in [v for _, v in reports()]:
        return ""
    with open(path) as f:
        return f.read()


def change(op, ids, session):
    """Mută sus, pune din nou în așteptare sau scoate lucrările bifate."""
    ids = set(ids or [])
    _need(ids, "Bifează lucrările din listă.")
    if op == "remove" and not confirmed(session, tuple(sorted(ids))):
        return "⚠️ Apasă din nou în 15 s ca să scoți lucrările bifate din coadă. Rezultatele deja făcute rămân."
    with LOCK:
        data = load()
        picked = [j for j in data["jobs"] if j["id"] in ids and j["state"] != "run"]
        rest = [j for j in data["jobs"] if j not in picked]
        if op == "remove":
            data["jobs"] = rest
        elif op == "again":
            for j in picked:
                j.update(state="wait", note="")
        else:
            at = next((i for i, j in enumerate(rest) if j["state"] == "wait"), len(rest))
            data["jobs"] = rest[:at] + picked + rest[at:]
        _save(data)
    return {"remove": "Scoase din coadă.", "again": "Puse din nou în așteptare.", "up": "Mutate la început."}[op]
