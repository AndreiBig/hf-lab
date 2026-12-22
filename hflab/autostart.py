"""Pornirea automată a HF Lab la autentificare, ca serviciu systemd al utilizatorului (fără parolă de administrator)."""
import os
import subprocess
from pathlib import Path

from .core import BASE

NAME = "hflab.service"
KEEP = ("HFLAB_HOST", "HFLAB_PORT", "HFLAB_MODELS", "HFLAB_APPS", "HFLAB_WEBUI_NAME")


def unit_path():
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd/user" / NAME


def _quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def unit_text():
    env = "".join(f"Environment={_quote(f'{k}={os.environ[k]}')}\n" for k in KEEP if os.environ.get(k))
    # $ e special doar în ExecStart; WorkingDirectory ia calea fără ghilimele
    return (f"[Unit]\nDescription=HF Lab\nStartLimitIntervalSec=300\nStartLimitBurst=5\n\n"
            f"[Service]\nWorkingDirectory={str(BASE).replace('%', '%%')}\n{env}"
            f"ExecStart={_quote(BASE / 'start.sh').replace('$', '$$')}\nRestart=on-failure\nRestartSec=5\nTimeoutStopSec=30\n\n"
            f"[Install]\nWantedBy=default.target\n")


def _ctl(*args):
    try:
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "", str(e))


def available():
    return _ctl("show-environment").returncode == 0


def enabled():
    return unit_path().exists() and _ctl("is-enabled", NAME).stdout.strip() == "enabled"


def ours():
    """Serviciul instalat pornește chiar folderul acesta?"""
    try:
        return _quote(BASE / "start.sh").replace("$", "$$") in unit_path().read_text()
    except OSError:
        return False


def switch(on):
    """Pornește sau oprește pornirea automată. Aplicația care rulează acum nu e atinsă."""
    if not available():
        return "⚠️ Pornirea automată are nevoie de systemd, care nu răspunde pe acest calculator."
    if on:
        path = unit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(unit_text())
        _ctl("daemon-reload")
        r = _ctl("enable", NAME)
    else:
        if unit_path().exists() and not ours():
            return "⚠️ Serviciul hflab pornește alt folder HF Lab; nu l-am schimbat."
        r = _ctl("disable", NAME)
    if r.returncode:
        return f"⚠️ Nu am putut schimba pornirea automată: {r.stderr.strip()[-200:]}"
    return status()


def status():
    if not available():
        return "Pornirea automată nu e disponibilă: systemd nu răspunde."
    if not enabled():
        return "HF Lab pornește doar manual, cu `./start.sh`."
    if not ours():
        return "⚠️ La autentificare pornește alt folder HF Lab. Bifează din nou ca să pornească acesta."
    return "HF Lab pornește singur după ce te autentifici și revine singur dacă se oprește cu eroare."
