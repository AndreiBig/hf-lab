"""Pagini rămase deschise de la o versiune mai veche.

Pagina Gradio cheamă funcțiile după numărul lor de ordine. După o actualizare numerele se mută, deci o pagină veche ar
porni altă funcție decât butonul apăsat. Fiecare pagină își trimite semnătura; serverul refuză ce vine din altă versiune.
"""
import hashlib
import json
from pathlib import Path

from starlette.middleware import Middleware
from starlette.responses import JSONResponse

ROOT = Path(__file__).parent
HEADER = "x-hflab-layout"
MESSAGE = "HF Lab a fost actualizat. Reîncarcă pagina ca să continui."


def signature(blocks):
    """Aceeași la reporniri fără schimbări; alta când se schimbă codul sau ordinea componentelor și a funcțiilor."""
    digest = hashlib.sha256()
    for file in sorted(ROOT.glob("*.py")):
        digest.update(file.name.encode() + file.read_bytes())
    parts = [[(key, type(block).__name__) for key, block in blocks.blocks.items()],
             [(key, fn.name, fn.targets, [c._id for c in fn.inputs], [c._id for c in fn.outputs])
              for key, fn in blocks.fns.items()]]
    digest.update(json.dumps(parts, default=str).encode())
    return digest.hexdigest()[:16]


class Guard:
    def __init__(self, app, current):
        self.app, self.current = app, current

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST" and any(
                part in scope["path"] for part in ("/queue/join", "/run/", "/api/predict")):
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
            sent = headers.get(HEADER)
            # programele (gradio_client) nu trimit semnătura; un browser fără ea are o pagină dinainte de această verificare
            if sent != self.current and (sent or "sec-fetch-site" in headers):
                await JSONResponse({"detail": MESSAGE, "error": MESSAGE}, 409, {HEADER: self.current})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def protect(blocks):
    """(script pentru <head>, app_kwargs pentru launch)"""
    current = signature(blocks)
    script = (ROOT / "web" / "stale.js").read_text().replace("__LAYOUT__", current).replace("__MESSAGE__", MESSAGE)
    return f"<script>{script}</script>", {"middleware": [Middleware(Guard, current=current)]}
