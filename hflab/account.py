"""Contul Hugging Face (token)."""
from huggingface_hub import HfApi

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
