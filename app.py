"""
HF Lab — interfață locală pentru căutat, descărcat și testat modele Hugging Face.
Gândită pentru o stație de lucru (ex. Dell Precision T7910), merge pe CPU și/sau GPU NVIDIA.
Pornire:  ./start.sh   (sau: .venv/bin/python app.py)
"""

import os

from hflab import account, chat, compare, core, downloads, engine, hdd, local, quality, search, servers, status, tools, ui  # noqa: F401
from hflab.ui import build_ui

# compatibilitate: `import app; app.load_model(...)` merge în continuare
for _m in (account, chat, compare, core, downloads, engine, hdd, local, quality, search, servers, status, tools, ui):
    globals().update({k: v for k, v in vars(_m).items() if not k.startswith('__')})


def _cleanup():
    """La închiderea HF Lab oprim serverele llama.cpp pornite de Testare / ⚖️ Două modele."""
    try:
        engine.unload_model()
        compare.cmp_stop("A")
        compare.cmp_stop("B")
    except Exception:
        pass


if __name__ == "__main__":
    import atexit
    import signal
    atexit.register(_cleanup)
    signal.signal(signal.SIGTERM, lambda *a: (_cleanup(), os._exit(0)))
    import hflab.backup as _backup
    _backup.start_scheduler()  # backup automat (Setări → Export / import date)
    import hflab.night as _night
    _night.start_scheduler()  # coada de noapte (Teste)
    import hflab.updates as _updates
    _updates.confirm_start(int(os.environ.get("HFLAB_PORT", "7860")))
    _updates.check_later()
    host = os.environ.get("HFLAB_HOST", "127.0.0.1")
    port = int(os.environ.get("HFLAB_PORT", "7860"))
    import hflab.stale as _stale
    demo = build_ui().queue()
    guard, app_kwargs = _stale.protect(demo)  # refuză paginile rămase deschise de la altă versiune
    demo.launch(server_name=host, server_port=port, inbrowser=False, css=status.CSS + ui.CSS, js=ui.hud.JS,
                            app_kwargs=app_kwargs,
                            head=guard + "<style>" + (ui.hud.WEB / "responsive.css").read_text() + (ui.hud.WEB / "experience.css").read_text()
                                 + (ui.hud.WEB / "menu.css").read_text() + (ui.hud.WEB / "buttons.css").read_text()
                                 + (ui.hud.WEB / "layout.css").read_text()
                                 + (ui.hud.WEB / "aurora.css").read_text() + (ui.hud.WEB / "cinematic.css").read_text()
                                 + (ui.hud.WEB / "neural.css").read_text()
                                 + (ui.hud.WEB / "projections.css").read_text()
                                 + (ui.hud.WEB / "orbital.css").read_text() + "</style>")
