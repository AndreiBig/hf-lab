"""Contul Hugging Face (token)."""
import gc
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
import gradio as gr
import httpx
import psutil
from huggingface_hub import HfApi, hf_hub_download
import app_manager
import library
import hf_apps
from huggingface_hub.utils import GatedRepoError, RepositoryNotFoundError, HfHubHTTPError

from hflab.core import *  # noqa: F401,F403


# ----------------------------------------------------------------------------- cont
def do_login(token, save):
    token = (token or "").strip()
    if not token:
        STATE["token"] = None
        return "Fără token — doar modele publice, ne-gated."
    try:
        info = HfApi(token=token).whoami()
        STATE["token"] = token
        if save:
            from huggingface_hub import login
            login(token=token, add_to_git_credential=False)
        return f"✅ Logat ca **{info.get('name')}**" + (" (token salvat pe disc)" if save else " (doar pentru sesiunea asta)")
    except Exception as e:
        return f"❌ Token invalid: {friendly_error(e)}"


def try_saved_token():
    try:
        from huggingface_hub import get_token
        t = get_token()
        if t and not STATE["token"]:
            STATE["token"] = t
    except Exception:
        pass
    if STATE["token"]:
        try:
            return f"✅ Logat ca **{HfApi(token=STATE['token']).whoami().get('name')}** (token găsit)"
        except Exception:
            STATE["token"] = None
    return "Nelogat — poți căuta și descărca modele publice."
