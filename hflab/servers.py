"""Servere locale și managerul de aplicații."""
import time
from pathlib import Path
import gradio as gr
import httpx
import app_manager
import hf_apps

from hflab.core import *  # noqa: F401,F403
import hflab.engine as _engine
import hflab.local as _local


# ----------------------------------------------------------------------------- servere locale
def preset_url(label):
    return hf_apps.SERVER_PRESETS.get(label, "")


def server_list_models(url):
    models = hf_apps.server_models(url, timeout=3)
    if models is None:
        return gr.update(choices=[], value=None), f"⚪ Nu răspunde nimic la `{url}`. Pornește aplicația / serverul."
    return (gr.update(choices=models, value=models[0] if models else None),
            f"🟢 Server pornit · {len(models)} modele")


def input_modalities(url, model):
    """Folosește capabilitățile publicate. Lipsa metadatelor nu exclude un format."""
    try:
        response = httpx.get(url.rstrip("/") + "/models", timeout=2)
        response.raise_for_status()
        for row in response.json().get("data", []):
            if row.get("id") == model:
                types = (row.get("architecture") or {}).get("input_modalities")
                if isinstance(types, list) and types:
                    return {"audio": "audio" in types, "vision": "image" in types}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    return {}


def server_connect(url, model, key):
    if not url or not model:
        return "Alege serverul și modelul.", *_engine.task_visibility(None)
    capabilities = input_modalities(url, model)
    _engine.unload_model()
    MODEL.update(kind="openai", obj={"url": url, "model": model, "key": (key or "").strip() or None},
                 name=model, task="text-generation", device=f"server {url}",
                 vision=capabilities.get("vision"), audio=capabilities.get("audio"))
    return (f"✅ Conectat la **{model}** pe `{url}`. Testează-l în tab-urile 🧪 Testare (chat) și ⏱️ Benchmark.",
            *_engine.task_visibility("text-generation"))


def mgr_model_choices():
    """Modele locale utile pentru servere: GGUF (llama.cpp) și foldere Transformers (vLLM/SGLang)."""
    out = []
    for label, name in _local.local_choices():
        p = MODELS_DIR / name  # pentru căi absolute (HDD) rămâne calea absolută
        if name.endswith(".gguf") or (p / "config.json").exists():
            out.append((label, str(p)))
    return out + app_manager.strata_model_choices()


def mgr_action(action, keys, model, purge, variant="auto", session=None):
    keys = list(keys or [])
    if action == "cancel":
        return app_manager.cancel_job()
    if not keys:
        return "☝️ Bifează întâi una sau mai multe aplicații din listă."
    opts = {"purge": bool(purge), "variant": variant or "auto"}
    A = app_manager.APPS
    if action == "install":
        todo = [k for k in keys if not app_manager.find(k)]
        skip = [A[k]["label"] for k in keys if k not in todo]
        if not todo:
            return "Toate aplicațiile bifate sunt deja instalate."
        msg = app_manager.run_queue([(k, "Instalare", (lambda k=k: A[k]["install"](opts))) for k in todo])
        return msg + (f" (deja instalate: {', '.join(skip)})" if skip else "")
    if action == "update":
        todo = [k for k in keys if app_manager.find(k)]
        if not todo:
            return "Niciuna dintre aplicațiile bifate nu e instalată."
        for k in todo:
            if A[k].get("start") and app_manager.server_running(k):
                app_manager.stop(k)
        return app_manager.run_queue([(k, "Actualizare", (lambda k=k: A[k]["install"](opts))) for k in todo]) + \
            " Datele și modelele aplicațiilor rămân."
    if action == "uninstall":
        todo = [k for k in keys if app_manager.find(k)]
        if not todo:
            return "Niciuna dintre aplicațiile bifate nu e instalată."
        names = ", ".join(A[k]["label"] for k in todo)
        session = session if session is not None else {}
        request = (tuple(todo), opts["purge"])
        ck, t = session.pop("confirm", (None, 0))
        if ck != request or time.monotonic() - t > 15:
            session["confirm"] = (request, time.monotonic())
            extra = " împreună cu datele/modelele lor" if purge else ""
            return f"⚠️ Sigur dezinstalezi **{names}**{extra}? Apasă din nou 🗑️ Dezinstalează în 15 secunde ca să confirmi."
        for k in todo:
            app_manager.stop(k)
        return app_manager.run_queue([(k, "Dezinstalare", (lambda k=k: A[k]["uninstall"](opts))) for k in todo])
    msgs = []
    for k in keys:
        if action == "start":
            m = model
            if A[k].get("needs_model") == "gguf" and not (m or "").endswith(".gguf"):
                ggufs = [v for _, v in mgr_model_choices() if v.endswith(".gguf")]
                if not ggufs:
                    msgs.append(f"❌ {A[k]['label']}: nu ai niciun model GGUF descărcat (vezi 🔎 Caută & descarcă).")
                    continue
                m = ggufs[0]
                msgs.append(f"ℹ️ {A[k]['label']}: n-ai ales model, folosesc `{Path(m).name}`.")
            if A[k].get("needs_model") == "strata" and not (m or "").startswith("strata::"):
                m = app_manager.strata_model_choices()[0][1]
                msgs.append(f"ℹ️ Strata: n-ai ales un model „⚡ Strata”, pornesc `{m.split('::', 1)[1]}`.")
            if A[k].get("needs_model") == "hf" and not m:
                msgs.append(f"❌ {A[k]['label']}: alege un model (folder local sau org/model).")
                continue
            msgs.append(app_manager.start(k, m))
        elif action == "stop":
            msgs.append(app_manager.stop(k))
    return "\n\n".join(msgs)


def mgr_refresh_all(keys):
    snap = app_manager.status_snapshot()
    # doar etichetele se schimbă; nu trimitem valoarea, ca să nu anulăm o bifă făcută chiar atunci
    return (gr.update(choices=app_manager.checkbox_choices(snap)),
            app_manager.status_rows(snap))


def mgr_poll(keys, seen, ticks):
    """Timer: bara de progres, jurnalul și (la final de acțiune) tabelul cu stări."""
    job = app_manager.JOB
    color = {"running": "#f97316", "done": "#22c55e", "error": "#ef4444"}.get(job["status"], "#6b7280")
    if job["status"] == "idle":
        bar = ""
    else:
        pct = job["progress"]
        width = f"{pct:.0f}%" if pct is not None else ("100%" if job["status"] != "running" else "35%")
        anim = "" if pct is not None or job["status"] != "running" else "animation:hfpulse 1.2s infinite alternate;"
        title = f"{job['action']} {app_manager.APPS[job['app']]['label']}"
        state = {"running": (f"{pct:.0f}%" if pct is not None else "în lucru…"), "done": "gata", "error": "eșuat"}
        bar = (f"<style>@keyframes hfpulse{{from{{opacity:.4}}to{{opacity:1}}}}</style>"
               f"<div style='font-weight:600;margin-bottom:4px'>{title} — {state[job['status']]}</div>"
               f"<div style='background:#374151;border-radius:6px;height:14px;overflow:hidden'>"
               f"<div style='width:{width};background:{color};height:100%;{anim}'></div></div>")
    text = "\n".join(job["log"][-60:])
    for k in list(keys or [])[:2]:  # jurnalul serverelor bifate care rulează
        if app_manager.server_running(k):
            text += f"\n\n── jurnal server {app_manager.APPS[k]['label']} ──\n" + app_manager.server_log(k, 15)
    ticks = (ticks + 1) % 4
    pick, table = gr.update(), gr.update()
    if seen != job["seq"] or ticks == 0:  # la final de acțiune + la fiecare 4 secunde
        pick, table = mgr_refresh_all(keys)
    return bar, text, pick, table, job["seq"], ticks
