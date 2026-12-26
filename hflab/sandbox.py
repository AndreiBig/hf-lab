"""Rulează cod scris de un model într-un mediu închis (bubblewrap): fără fișierele tale, fără internet, fără loc de scris."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HELP = "sudo apt install bubblewrap"
_READY = {"ok": False}
START = ("import resource as r\nr.setrlimit(r.RLIMIT_NPROC, (16, 16))\n"
         "exec(compile(open('/cod.py', encoding='utf-8').read(), 'cod', 'exec'), {'__name__': '__main__'})")


class Unavailable(RuntimeError):
    pass


def _command(path):
    python = os.path.realpath(sys.executable)
    cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--ro-bind", "/usr", "/usr"]
    for name in ("bin", "lib", "lib64"):
        if os.path.islink(f"/{name}"):
            cmd += ["--symlink", f"usr/{name}", f"/{name}"]
        elif os.path.isdir(f"/{name}"):
            cmd += ["--ro-bind", f"/{name}", f"/{name}"]
    base = os.path.realpath(sys.base_prefix)
    if not Path(base).is_relative_to("/usr"):  # Python instalat separat: doar folderul lui, doar citire
        cmd += ["--ro-bind", base, base]
    return cmd + ["--proc", "/proc", "--dev", "/dev", "--ro-bind", str(path), "/cod.py", "--remount-ro", "/dev",
                  "--remount-ro", "/", "--chdir", "/", python, "-I", "-c", START]


def _limits():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 ** 2, 512 * 1024 ** 2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024 ** 2, 1024 ** 2))


def _run(code, timeout):
    with tempfile.TemporaryDirectory() as d:
        path, output = Path(d) / "cod.py", Path(d) / "iesire.txt"
        path.write_text(code, encoding="utf-8", errors="replace")
        with output.open("wb") as out:  # în fișier, ca limita de 1 MB să oprească și afișarea fără sfârșit
            done = subprocess.run(_command(path), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL,
                                  timeout=timeout, preexec_fn=_limits)
        return done.returncode, output.read_text(encoding="utf-8", errors="replace")


def ready():
    """True dacă mediul închis chiar pornește aici (se reverifică până reușește)."""
    if not _READY["ok"] and shutil.which("bwrap"):
        try:
            _READY["ok"] = _run("print('OK')", 10) == (0, "OK\n")
        except (OSError, subprocess.SubprocessError):
            pass
    return _READY["ok"]


def run(code, timeout=10):
    """(cod de ieșire, ce a afișat). Fără mediu închis nu rulează nimic."""
    if not ready():
        raise Unavailable("Testele de cod au nevoie de bubblewrap, ca să nu ajungă la fișierele tale.")
    try:
        return _run(code, timeout)
    except subprocess.TimeoutExpired:
        return 124, ""
