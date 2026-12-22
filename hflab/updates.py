"""Actualizarea HF Lab din GitHub: versiunea nouă e pornită întâi separat, de probă, iar cea veche rămâne la un buton distanță.

Dacă pornirea reală eșuează totuși, start.sh revine singur la versiunea din .git/hflab-revenire."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

from . import prefs
from .core import BASE

BRANCH = "main"
INFO = {"t": 0.0, "new": [], "error": "", "sha": ""}
LOCK = threading.Lock()
BACK = "hflab-revenire"  # în .git: versiunea la care revine start.sh dacă pornirea nouă eșuează


def git(*args, timeout=60, cwd=None):
    r = subprocess.run(["git", *args], cwd=cwd or BASE, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "git a eșuat")
    return r.stdout.strip()


def managed():
    return (BASE / ".git").is_dir() and bool(shutil.which("git"))


def current():
    try:
        return git("log", "-1", "--format=%h · %cd", "--date=format:%d.%m.%Y")
    except (RuntimeError, OSError):
        return "?"


def check():
    """Întreabă GitHub ce s-a schimbat; reține commiturile noi."""
    INFO.update(t=time.time(), error="")
    try:
        git("fetch", "-q", "origin", BRANCH)
        INFO["sha"] = git("rev-parse", "FETCH_HEAD")
        INFO["new"] = [x for x in git("log", "--format=%s", f"HEAD..{INFO['sha']}").splitlines() if x]
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        INFO.update(new=[], error=str(e))


def check_later():
    """La deschiderea aplicației: verificare în fundal, cel mult o dată la 6 ore."""
    if managed() and time.time() - INFO["t"] > 6 * 3600:
        INFO["t"] = time.time()
        threading.Thread(target=check, daemon=True).start()


def blocked():
    """De ce nu se poate schimba versiunea acum; gol dacă se poate."""
    from . import downloads, face_run
    import app_manager
    if not managed():
        return "HF Lab nu a fost instalat cu git, deci nu se poate actualiza de aici"
    if git("branch", "--show-current") != BRANCH:
        return f"folderul nu e pe ramura {BRANCH}"
    if git("status", "--porcelain", "--untracked-files=no"):
        return "ai modificări proprii în codul HF Lab, nesalvate într-un commit"
    if downloads.DL["status"] == "running" or app_manager.JOB["status"] == "running" or lora_installing():
        return "rulează o descărcare sau o instalare"
    return face_run._busy()


def lora_installing():
    from . import lora
    p = lora.INSTALL["proc"]
    return bool(p and p.poll() is None)


def previous():
    """Versiunea dinaintea ultimei actualizări, dacă mai are sens revenirea."""
    old = prefs.get("previous_version")
    try:
        if old and managed() and git("rev-parse", "HEAD") != old:
            git("merge-base", "--is-ancestor", old, "HEAD")
            return old
    except (RuntimeError, OSError):
        pass
    return None


def status():
    if not managed():
        return "Versiune instalată fără git. Descarcă din nou proiectul ca să se poată actualiza de aici."
    out = f"Versiunea instalată: **{current()}**."
    if INFO["error"]:
        return out + f"\n\n⚠️ Nu am putut verifica pe GitHub: {INFO['error']}"
    if INFO["new"]:
        more = len(INFO["new"]) - 8
        return (out + f"\n\n**Versiune nouă**, cu {'o modificare' if len(INFO['new']) == 1 else str(len(INFO['new'])) + ' modificări'}:\n\n"
                + "\n".join(f"- {x}" for x in INFO["new"][:8]) + (f"\n- și încă {more}" if more > 0 else ""))
    return out + (" Este cea mai nouă." if INFO["sha"] else "")


# ----------------------------------------------------------------------------- proba versiunii noi
def _port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def trial(folder, wait=120):
    """Pornește HF Lab din `folder` pe alt port, cu date și modele goale. Întoarce motivul eșecului sau un text gol."""
    port = _port()
    data = Path(folder) / ".proba"
    data.mkdir(exist_ok=True)
    env = dict(os.environ, HFLAB_PORT=str(port), HFLAB_HOST="127.0.0.1", HFLAB_MODELS=str(data / "models"),
               HFLAB_APPS=str(data / "apps"), HFLAB_WEBUI_NAME="hflab-proba-actualizare", GRADIO_ANALYTICS_ENABLED="False")
    with open(data / "jurnal.log", "w") as out:
        p = subprocess.Popen([sys.executable, "app.py"], cwd=folder, env=env, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
    try:
        end = time.time() + wait
        while time.time() < end:
            if p.poll() is not None:
                break
            try:
                if httpx.get(f"http://127.0.0.1:{port}/", timeout=5).status_code == 200:
                    return ""
            except httpx.HTTPError:
                pass
            time.sleep(1)
        lines = (data / "jurnal.log").read_text(errors="replace").strip().splitlines()
        return "nu pornește: " + (lines[-1][:200] if lines else "fără mesaj")
    finally:
        if p.poll() is None:  # direct SIGKILL: copia de probă nu are voie să oprească serverele tale la ieșire
            os.killpg(p.pid, signal.SIGKILL)
        p.wait(10)


def _pip(*args):
    return subprocess.run([sys.executable, "-m", "pip", *args], capture_output=True, text=True, timeout=1800)


def update():
    """Generator de mesaje; la reușită ultimul începe cu ✅ și aplicația trebuie repornită."""
    if not LOCK.acquire(blocking=False):
        yield "⏳ O actualizare rulează deja."
        return
    folder, freeze = None, None
    try:
        yield "⏳ Verific pe GitHub…"
        why = blocked()
        if why:
            yield f"⚠️ Nu am schimbat nimic: {why}."
            return
        check()
        if INFO["error"] or not INFO["new"]:
            yield status()
            return
        old, new = git("rev-parse", "HEAD"), INFO["sha"]
        try:
            git("merge-base", "--is-ancestor", old, new)
        except RuntimeError:
            yield "⚠️ Nu am schimbat nimic: ai commituri proprii care nu sunt pe GitHub."
            return
        folder = tempfile.mkdtemp(prefix="hflab-nou-")
        git("worktree", "add", "-q", "--detach", folder, new)
        if git("diff", "--name-only", old, new, "--", "requirements.txt"):
            yield "⏳ Instalez bibliotecile cerute de versiunea nouă…"
            freeze = _pip("freeze").stdout
            r = _pip("install", "-r", str(Path(folder) / "requirements.txt"))
            if r.returncode:
                raise RuntimeError("bibliotecile noi nu s-au instalat: " + r.stderr.strip()[-200:])
        yield "⏳ Pornesc versiunea nouă de probă, separat de cea deschisă…"
        why = trial(folder)
        if why:
            raise RuntimeError(f"versiunea nouă {why}")
        why = blocked()
        if why:
            raise RuntimeError(why)
        git("merge", "-q", "--ff-only", new)
        prefs.put("previous_version", old)
        (BASE / ".git" / BACK).write_text(old)
        INFO.update(new=[])
        freeze = None
        yield "✅ Versiunea nouă a trecut proba. Repornesc HF Lab…"
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        if freeze:
            yield "⏳ Pun la loc bibliotecile vechi…"
            with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
                f.write(freeze)
                f.flush()
                back = _pip("install", "-r", f.name)
            e = f"{e}" + ("" if not back.returncode else " · ⚠️ bibliotecile vechi nu s-au refăcut complet; rulează ./install.sh")
        yield f"❌ Am păstrat versiunea veche: {e}"
    finally:
        if folder:
            subprocess.run(["git", "worktree", "remove", "--force", folder], cwd=BASE, capture_output=True)
            shutil.rmtree(folder, ignore_errors=True)
        LOCK.release()


def go_back():
    """Revine la versiunea dinaintea actualizării; `--keep` refuză dacă ar pierde modificări proprii."""
    old = previous()
    if not old:
        return "Nu există o versiune anterioară."
    why = blocked()
    if why:
        return f"⚠️ Nu am schimbat nimic: {why}."
    here = git("rev-parse", "HEAD")
    try:
        if not git("branch", "-r", "--contains", here):
            return "⚠️ Nu am schimbat nimic: ai commituri proprii care nu sunt pe GitHub."
        git("reset", "-q", "--keep", old)
    except RuntimeError as e:
        return f"⚠️ Nu am putut reveni: {e}"
    prefs.put("previous_version", "")
    INFO["t"] = 0.0
    return "✅ Versiunea dinainte e la loc. Repornesc HF Lab…"


# ----------------------------------------------------------------------------- repornire
def restart(delay=1.5):
    """Înlocuiește procesul cu unul nou (același PID, deci merge și din terminal, și ca serviciu)."""
    def go():
        time.sleep(delay)
        from . import compare, engine
        try:
            engine.unload_model()
            for side in compare.CMP:
                compare.cmp_stop(side)
        finally:
            os.execv(BASE / "start.sh", [str(BASE / "start.sh")])
    threading.Thread(target=go, daemon=True).start()


def confirm_start(port, wait=180):
    """După o pornire reușită șterge semnul de revenire. Rulează în fundal, din app.py."""
    marks = [BASE / ".git" / BACK, BASE / ".git" / (BACK + "-incercat")]
    if not marks[0].exists():
        return

    def go():
        end = time.time() + wait
        while time.time() < end:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/", timeout=5).status_code == 200:
                    for m in marks:
                        m.unlink(missing_ok=True)
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
    threading.Thread(target=go, daemon=True).start()
