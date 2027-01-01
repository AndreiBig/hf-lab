"""Interfața Gradio."""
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
import hflab.account as _account
import hflab.chat as _chat
import hflab.memory as _memory
import hflab.ollama as _ollama
import hflab.webui as _webui
import hflab.backup as _backup
import hflab.compare as _compare
import hflab.downloads as _downloads
import hflab.engine as _engine
import hflab.hdd as _hdd
import hflab.local as _local
import hflab.search as _search
import hflab.servers as _servers
import hflab.tools as _tools
import hflab.quality as _quality
import hflab.prefs as _prefs
import hflab.status as _status
import hflab.rag as _rag
import hflab.recommend as _recommend


# ----------------------------------------------------------------------------- UI
from .polling import view_entry, view_timer
from . import neural, hud, catalog, console as ops, visuals, interfaces, loading, face_run, face_setup, disk, autostart, updates, tune, studio, night, work_ui
CSS = hud.CSS + (hud.WEB / "chatlist.css").read_text() + (hud.WEB / "dialog.css").read_text() + (hud.WEB / "interfaces.css").read_text()

# titlurile secțiunilor (Modele, Chat AI, Train AI, Sistem) sunt în web/lab.js, la „groups”
MENU = [("dashboard", "Dashboard"),
        ("cauta", "Caută modele"), ("modele", "Modele instalate"), ("teste", "Teste"), ("interfete", "Interfețe"),
        ("testare", "Testare / Chat AI"),
        ("dialog", "Dialog AI"), ("documente", "Documente"), ("antrenare", "Antrenare"),
        ("settings", "Setări")]


def pane_switch(*panes):
    """Comutatorul de sus al unui tab: arată câte o coloană (elem_id) din cele date."""
    buttons = "".join(f'<button type="button" data-pane="{key}" aria-pressed="{str(not i).lower()}">{title}</button>'
                      for i, (key, title) in enumerate(panes))
    gr.HTML(f'<div class="lookTabs">{buttons}</div>', js_on_load=(hud.WEB / "looktabs.js").read_text())


def build_ui():
    chatbot_kw = {"type": "messages"} if GRADIO_MAJOR < 6 else {}
    phys = psutil.cpu_count(logical=False) or 4

    _engine.SPEED.update(kv=_prefs.get("kv"), draft=_prefs.get("draft"), free_ollama=_prefs.get("free_ollama", True),
                         gpus=_prefs.get("gpus", "auto"), split=_prefs.get("split", ""))
    with gr.Blocks(title="HF Lab — testare modele") as demo:
        gr.HTML('<header id="mast"><b>HF LAB</b><time></time></header>')
        sample = gr.HTML(elem_id="feed")
        demo.load(hud.telemetry, None, sample)
        status_bar = gr.HTML(_status.status_html())
        system_timer = gr.Timer(3)

        scan_timer = gr.Timer(5.0)  # aici, nu în „Servere”: un temporizator dintr-o pagină nedeschisă nu pornește
        with gr.Column(elem_id="sections"):
            with gr.Tabs(elem_id="labNavigation") as tabs:
                tab = {key: gr.Tab(title, id=key) for key, title in MENU}
            # Mount expensive controls once, outside Gradio's lazy tab bodies.
            # view_entry and view_timer still fetch only for the selected route.
            for key, _ in MENU:
                if key == "dashboard":
                    continue
                tab[key] = gr.Column(elem_id=f"view-{key}", elem_classes=["labView", "tabitem"], min_width=0)
            face_tab, tests_tab, settings_tab = tab["interfete"], tab["teste"], tab["settings"]
            with tests_tab:
                pane_switch(("comparePane", "Compară modele"), ("benchPane", "Benchmark"),
                            ("batchPane", "Lucru în lot"), ("nightPane", "Coada de noapte"))
            with settings_tab:
                pane_switch(("prefsPane", "Preferințe"), ("lookPane", "Aspect"), ("accountPane", "Cont"), ("systemPane", "Sistem"))
            with face_tab:  # întâi cardurile, apoi setările avansate ale serverelor
                face_area = gr.Column(elem_id="facePane")
                srv_area = gr.Accordion("Servere: configurare și administrare avansată", open=False, elem_id="serverArea")

            with tab["dashboard"]:
                flight = gr.HTML((hud.WEB / "dashboard.html").read_text(), js_on_load=(hud.WEB / "dashboard.js").read_text().replace("// COSMOS", (hud.WEB / "cosmos.js").read_text()))
                services = gr.HTML(elem_id="localDocks", js_on_load=(hud.WEB / "docks.js").read_text())
                gr.Button("Administrează serverele", elem_id="toNodes").click(
                    lambda: (gr.Tabs(selected="interfete"), gr.update(open=True)), None, [tabs, srv_area]).then(
                    None, js="() => window.hfScroll('#serverArea')")
            # --- Cont
            with settings_tab, gr.Column(elem_id="accountPane"):
                gr.HTML(visuals.banner("account", "IDENTITATE", "Cont Hugging Face", "Conectează contul pentru acces la modele private și restricționate."))
                with gr.Row(elem_classes=["opsArea"], elem_id="accessDesk"):
                    with gr.Column(elem_classes=["opsPanel"]):
                        gr.HTML('<h3>Autentificare</h3>')
                        login_status = gr.Markdown()
                        token_in = gr.Textbox(label="Token Hugging Face (opțional, pentru modele gated/private)",
                                              type="password", placeholder="hf_…")
                        save_tok = gr.Checkbox(label="Salvează token-ul pe acest calculator", value=False)
                        gr.Button("Conectează", variant="primary").click(_account.do_login, [token_in, save_tok], login_status)
                        gr.Markdown("Token-ul se creează la huggingface.co → Settings → Access Tokens (tip *Read*).")

                    with gr.Column(elem_classes=["opsPanel", "identityInfo"]):
                        gr.HTML('<div class="opsIcon">' + ops.icon("profile") + '</div><h3>Acces la modele</h3>'
                                '<p>Poți căuta și descărca modele publice fără token. Pentru modele private sau '
                                'cu acces restricționat, conectează contul autorizat.</p>'
                                '<a href="https://huggingface.co/settings/tokens" target="_blank" rel="noopener noreferrer">'
                                'Gestionează tokenurile pe Hugging Face ↗</a>')

            # --- Căutare & descărcare
            with tab["cauta"]:
                gr.HTML(visuals.banner("search", "HUGGING FACE", "Caută modele",
                                       "Explorează catalogul după categorie, format și dimensiune."))
                with gr.Row(elem_id="queryBar", equal_height=True):
                    q = gr.Textbox(show_label=False, container=False, placeholder="Nume, autor sau organizație…",
                                   scale=5, min_width=160)
                    search_btn = gr.Button("Caută", variant="primary", min_width=90, scale=1)
                cat_f = gr.Radio(list(CATEGORIES), value="🔎 Toate", label="Categorie", show_label=False,
                                 elem_id="categories")
                cat_note = gr.Markdown()
                with gr.Accordion("Filtre avansate", open=False, elem_id="searchFilters"):
                    with gr.Row():
                        task_f = gr.Dropdown(SEARCH_TASKS, value="(oricare)", label="Tip de model")
                        gguf_f = gr.Dropdown(_search.FORMAT_FILTERS, value="", label="Format")
                        app_f = gr.Dropdown(hf_apps.APP_CHOICES, value="", label="Aplicație")
                    with gr.Row():
                        size_f = gr.Dropdown(_search.size_filter_choices(), value="", label="Mărime de descărcat")
                        lim = gr.Slider(10, 100, value=30, step=10, label="Rezultate")
                        diff_f = gr.Checkbox(label="Doar Diffusers", value=False)
                _dc = dest_choices()
                _dd = dest_default()
                with gr.Row(elem_id="transferBar"):
                    dl_dest = gr.Dropdown(_dc, value=_dd if _dd in [v for _, v in _dc] else "", allow_custom_value=True,
                                          label="Destinația descărcărilor", scale=4)
                    with gr.Column(scale=3, min_width=240):
                        dl_bar = gr.HTML()
                        with gr.Row():
                            dl_stop = gr.Button("Stop", size="sm", min_width=52)
                            dl_resume = gr.Button("Reia", size="sm", min_width=52)
                            dl_clearq = gr.Button("Golește coada", size="sm", min_width=105)
                dl_msg = gr.Markdown()
                dl_test = gr.Button("Testează acum modelul descărcat", variant="primary", visible=False)
                dl_timer = view_timer("cauta")
                with gr.Accordion("Detalii, fișiere și descărcare manuală", open=False, elem_id="filePanel") as file_panel:
                    with gr.Row():
                        repo = gr.Textbox(label="Repo selectat", placeholder="org/model", scale=3)
                        details_btn = gr.Button("Detalii", scale=1)
                    gguf_pick = gr.CheckboxGroup(label="Fișiere GGUF (gol = alegere automată, preferă Q4_K_M)", choices=[])
                    with gr.Row():
                        dl_btn = gr.Button("Descarcă selecția", variant="primary")
                        dl_night = gr.Button("Pune în coada de noapte")
                    dl_night_msg = gr.Markdown()
                    with gr.Row():
                        send_app = gr.Dropdown([("Ollama", "ollama"), ("Docker Model Runner", "docker-model-runner")],
                                               value="ollama", label="Trimite GGUF-ul direct în aplicație", scale=3)
                        send_btn = gr.Button("Trimite", scale=1)
                    send_msg = gr.Markdown()
                    apps_md = gr.Markdown(sanitize_html=False)
                    details = gr.Markdown()

                with gr.Accordion("Recomandate pentru acest calculator", open=False):
                    rec_btn = gr.Button("Arată modelele potrivite pentru placa și memoria mea", variant="primary")
                    rec_msg = gr.Markdown()
                    rec_df = gr.Dataframe(headers=_recommend.HEADERS, interactive=False, wrap=True, max_height=420)
                    rec_btn.click(_recommend.ui_recommend, None, [rec_df, rec_msg])

                    def rec_pick(rows, evt: gr.SelectData):
                        try:
                            rid = rows.iloc[evt.index[0]]["model"] if hasattr(rows, "iloc") else rows[evt.index[0]][1]
                        except Exception:
                            return gr.update(), gr.update()
                        return rid, gr.Accordion(open=True)
                    rec_df.select(rec_pick, rec_df, [repo, file_panel]).then(
                        _search.repo_details, repo, [details, gguf_pick, apps_md])

                search_msg = gr.Markdown()
                ids = gr.State([])
                results = gr.HTML(catalog.landing(), elem_id="catalog", js_on_load=(hud.WEB / "catalog.js").read_text())
                search_in = [q, task_f, gguf_f, lim, app_f, cat_f, diff_f, size_f]
                search_out = [results, search_msg, ids]
                def bind_search(event):
                    event(catalog.find, search_in, search_out, show_progress="minimal",
                          concurrency_id="catalog", concurrency_limit=1)
                bind_search(search_btn.click)
                bind_search(q.submit)
                bind_search(cat_f.input(_search.on_category, cat_f, [task_f, cat_note, diff_f]).then)
                bind_search(results.suggestion(catalog.suggestion, None, q).then)
                for control in (size_f, task_f, gguf_f, app_f, diff_f):
                    bind_search(control.input)
                results.inspectmodel(catalog.inspect_model, ids, [repo, file_panel, gguf_pick, details, apps_md]).success(
                    _search.repo_details, repo, [details, gguf_pick, apps_md])
                results.fetchmodel(catalog.download, [ids, dl_dest], dl_msg, concurrency_id="download", concurrency_limit=1)
                repo.input(lambda: (gr.update(choices=[], value=[]), "", "", ""),
                           None, [gguf_pick, details, apps_md, send_msg], show_progress="hidden")
                details_btn.click(_search.repo_details, repo, [details, gguf_pick, apps_md])
                gguf_pick.input(_search.apps_for_pick, [repo, gguf_pick], apps_md)
                send_btn.click(_search.send_to_app, [repo, gguf_pick, send_app], send_msg)

            # --- Modele locale
            with tab["modele"]:
                gr.HTML(visuals.banner("library", "BIBLIOTECĂ", "Modele instalate",
                                       "Alege un model pentru chat, comparații sau teste de viteză."))
                deck_bar = gr.HTML(interfaces.library_bar(), elem_id="deckBar",
                                   js_on_load=(hud.WEB / "interfaces.js").read_text())
                deck_bar_seen, deck_state = gr.State(""), gr.State("")
                library_timer = view_timer("modele")
                deck = gr.HTML(js_on_load=(hud.WEB / "galaxy.js").read_text() + (hud.WEB / "library.js").read_text(), elem_id="library")
                act_msg = gr.Markdown()
                with gr.Accordion("Administrare locală și selecție manuală", open=False):
                    local_info = gr.Markdown()
                    with gr.Row():
                        act_pick = gr.Dropdown(_local.local_choices(), value=None, allow_custom_value=True, scale=4,
                                               label="Model", info="🟢 încape pe placă · 🟡 placă + RAM (mai lent) · "
                                                                   "🔴 prea mare · 💽 pe HDD · ⚡ copie pe SSD")
                        with gr.Column(scale=2, min_width=220):
                            act_test = gr.Button("Testează (încarcă acum)", variant="primary")
                            with gr.Row():
                                act_bench = gr.Button("Benchmark", size="sm")
                                act_cmp = gr.Button("Compară", size="sm")
                    local_df = gr.Dataframe(headers=["model", "task", "format", "mărime"], interactive=False)
                    with gr.Row():
                        del_name = gr.Textbox(label="Șterge model (org/model)", scale=3, elem_id="deleteRepo")
                        del_btn = gr.Button("Șterge", variant="stop", scale=1, elem_id="deleteRepoButton")
                    refresh_local = gr.Button("Reîmprospătează")
                    del_msg = gr.Markdown()
                    local_df.change(hud.cards, None, deck, show_progress="hidden")
                    refresh_local.click(_local.local_table, None, [local_df, local_info])
                    removal = del_btn.click(_local.delete_local, del_name, [del_msg, local_df, local_info])

                with gr.Accordion("Curățenie pe disc", open=False, elem_id="diskArea") as disk_area:
                    disk_view = gr.HTML(js_on_load=(hud.WEB / "disk.js").read_text())
                    disk_msg = gr.Markdown()

                    def on_wipe(evt: gr.EventData):
                        ok, text = disk.wipe(evt.id)
                        return ("✅ " if ok else "⚠️ ") + text, disk.html()

                    disk_area.expand(disk.html, None, disk_view)
                    disk_view.wipe(on_wipe, None, [disk_msg, disk_view], show_progress="hidden",
                                   concurrency_id="disk", concurrency_limit=1).then(hud.cards, None, deck, show_progress="hidden")

                with gr.Accordion("Explorator HDD și biblioteci externe", open=False):
                    _drives = library.drives()
                    with gr.Row():
                        hdd_drive = gr.Dropdown(_drives, value=_drives[0] if _drives else None, label="Disc / bibliotecă",
                                                allow_custom_value=True, scale=2, min_width=220)
                        hdd_path = gr.Textbox(value=_drives[0] if _drives else "", label="Folder curent (poți scrie o cale)",
                                              scale=4)
                        hdd_up = gr.Button("Sus", scale=0, min_width=90)
                        hdd_scan = gr.Button("Scanează", variant="primary", scale=0, min_width=120)
                    hdd_sub = gr.Dropdown([], label="📁 Intră în subfolder", allow_custom_value=True)
                    hdd_msg = gr.Markdown()
                    hdd_df = gr.Dataframe(headers=["categorie", "model", "format", "mărime", "vision", "memorie",
                                                   "încărcare"], interactive=False, wrap=True,
                                          column_widths=["14%", "30%", "13%", "12%", "8%", "14%", "9%"])
                    with gr.Row():
                        hdd_pick = gr.Dropdown([], label="Model ales", allow_custom_value=True, scale=3)
                        hdd_test = gr.Button("Folosește în Testare", variant="primary", scale=1)
                        hdd_llama = gr.Button("Pornește cu llama.cpp (GPU)", scale=1)
                        hdd_del = gr.Button("Șterge de pe disc", variant="stop", scale=1)
                    with gr.Row():
                        hdd_ssd = gr.Button("Copiază pe SSD pentru teste rapide")
                        hdd_ver = gr.Button("Verifică integritatea")
                        ssd_clear = gr.Button("Golește copiile de pe SSD")
                    hdd_act = gr.Markdown()
                    ssd_md = gr.Markdown(_hdd.ssd_cache_info())
                    ver_df = gr.Dataframe(headers=["fișier", "mărime", "rezultat"], visible=False, interactive=False)
                    hdd_ver.click(_hdd.hdd_verify, hdd_pick, [hdd_act, ver_df])
                    with gr.Row():
                        lib_add_btn = gr.Button("Salvează folderul curent ca bibliotecă")
                        lib_rm_btn = gr.Button("Scoate folderul curent din biblioteci")
                    lib_md = gr.Markdown(_hdd.libraries_md())

                    browse_out = [hdd_path, hdd_sub, hdd_df, hdd_pick, hdd_msg]
                    hdd_drive.change(lambda d: _hdd.browse_go(d)[:5], hdd_drive, browse_out)
                    hdd_scan.click(lambda p: _hdd.browse_go(p)[:5], hdd_path, browse_out)
                    hdd_path.submit(lambda p: _hdd.browse_go(p)[:5], hdd_path, browse_out)
                    hdd_up.click(lambda p: _hdd.browse_up(p)[:5], hdd_path, browse_out)
                    hdd_sub.input(lambda p, s: _hdd.browse_into(p, s)[:5], [hdd_path, hdd_sub], browse_out)
                    hdd_llama.click(_hdd.hdd_llamacpp, hdd_pick, hdd_act)
                    demo.load(lambda p: _hdd.browse_go(p)[:5] if p else (gr.update(),) * 5, hdd_path, browse_out)

            # --- Testare
            with tab["testare"]:
                gr.HTML('<div id="studioHead"><div><small>HF LAB &nbsp; / &nbsp; STUDIO</small>'
                        '<h1>Testare / Chat AI</h1></div><div id="studioModel">Niciun model încărcat</div></div>')
                load_bar = gr.HTML(loading.html(), elem_id="loadBar")
                load_seen = gr.State("")
                view_timer("testare").tick(loading.tick, load_seen, [load_bar, load_seen], show_progress="hidden")
                with gr.Row(elem_id="studio", equal_height=False):
                    with gr.Column(scale=3, min_width=265, elem_id="modelRail"):
                        gr.HTML((hud.WEB / "chat-avatar.html").read_text(), elem_id="avatarPanel",
                                js_on_load=(hud.WEB / "chat-avatar.js").read_text())
                        local_pick = gr.Dropdown(_local.local_choices(), value=None, allow_custom_value=True,
                                                 label="Model local", elem_id="studioPick")
                        load_btn = gr.Button("Încarcă modelul", variant="primary", elem_id="studioLoad")
                        with gr.Row():
                            unload_btn = gr.Button("Eliberează memoria", size="sm", min_width=128, scale=2)
                            ref_btn = gr.Button("Actualizează", size="sm", min_width=94)
                        load_msg = gr.Markdown(elem_id="studioLoadInfo")
                        with gr.Accordion("Motor și dispozitiv", open=False):
                            task_pick = gr.Dropdown(CHAT_TASKS + IMAGE_GEN_TASKS + list(GENERIC_TASKS),
                                                    value="text-generation", label="Tip de model")
                            dev_pick = gr.Radio(["auto", "cuda", "cpu"], value="auto", label="Dispozitiv")
                            engine = gr.Radio(ENGINES, value=ENGINES[0], label="Motor GGUF",
                                              info="llama.cpp acceptă GPU și imagini cu mmproj. Prima instalare este automată (~30 MB).")
                        with gr.Accordion("Context și resurse", open=False):
                            with gr.Row():
                                nctx = gr.Slider(0, 131072, value=0, step=1024,
                                                 label="Context (tokeni) · 0 = automat (cât încape în memorie)")
                                ngl = gr.Slider(-1, 200, value=-1, step=1,
                                                label="Straturi pe placa video · -1 = automat, 0 = doar procesor")
                            with gr.Row():
                                threads = gr.Slider(1, psutil.cpu_count(), value=phys, step=1, label="Thread-uri CPU")
                                _nodes = app_manager.numa_nodes()
                                numa = gr.Checkbox(value=_nodes > 1, label=f"NUMA: împarte lucrul pe procesoare "
                                                   f"(util pe T7910 cu 2 Xeon; detectat: {_nodes} nod(uri))")
                            with gr.Row():
                                kv_pick = gr.Dropdown(_engine.KV_CHOICES, value=_engine.SPEED["kv"],
                                                      label="Memorie pentru context (llama.cpp)")
                                draft_pick = gr.Dropdown(_engine.draft_choices(), value="", allow_custom_value=True,
                                                         label="Model ajutător (decodare speculativă: mai rapid la cod / text "
                                                               "previzibil; trebuie să fie din aceeași familie)")
                            kv_pick.change(lambda v: _engine.SPEED.update(kv=v or "f16"), kv_pick, None)
                            draft_pick.change(lambda v: _engine.SPEED.update(draft=v or ""), draft_pick, None)
                            draft_pick.focus(lambda v: gr.update(choices=_engine.draft_choices(), value=v), draft_pick, draft_pick)
                            draft_dl = gr.Button("Descarcă ajutătorul potrivit pentru modelul ales", size="sm")
                            profile = gr.Radio(_engine.PROFILE_CHOICES, value=_prefs.get("profile", "custom"),
                                               label="Profil")
                            with gr.Row():
                                tune_btn = gr.Button("Reglează automat modelul ales", size="sm", min_width=170)
                                tune_stop = gr.Button("Oprește reglajul", size="sm", min_width=120, visible=False)
                            tune_msg = gr.Markdown("Pornește modelul de câteva ori, măsoară viteza și reține cele mai bune setări. "
                                                   "Durează câteva minute și golește întâi memoria.", elem_id="tuneInfo")
                            with gr.Row():
                                free_oll = gr.Checkbox(value=_prefs.get("free_ollama", True),
                                                       label="Eliberează automat placa de Ollama când modelul nu încape")
                                free_now = gr.Button("Eliberează acum placa de Ollama", size="sm")
                            _devs = app_manager.llamacpp_devices()
                            with gr.Row(visible=len(_devs) > 1):
                                gpu_pick = gr.Dropdown([("toate plăcile (modelul se împarte între ele)", "auto")] +
                                                       [(f"{n} · {d}", n) for n, d in _devs],
                                                       value=_prefs.get("gpus", "auto"), label="Plăci video")
                                split_in = gr.Textbox(value=_prefs.get("split", ""), label="Împărțire între plăci",
                                                      placeholder="ex. 3,1 (gol = după memoria fiecăreia)")
                    with gr.Column(scale=7, min_width=350, elem_id="studioDesk"):
                        with gr.Column(elem_id="conversation") as chat_box:
                            with gr.Row(elem_id="chatTools"):
                                gr.HTML('<div class="modeHead">' + hud.glyph("chat") + 'Conversație <button type="button" id="cinemaToggle" aria-pressed="false">Cinema</button></div>')
                                _wurl = _webui.current_url()
                                strata_btn = gr.Button("Strata ↗", link=interfaces.strata_page(), link_target="_blank",
                                                       visible=face_run.online("strata") is not None, size="sm",
                                                       min_width=90, scale=0, elem_id="strataOpen")
                                strata_seen = gr.State(None)
                                unsloth_btn = gr.Button("Unsloth ↗", link=studio.page(), link_target="_blank",
                                                        visible=studio.state()[0] in ("ready", "empty"), size="sm",
                                                        min_width=90, scale=0, elem_id="unslothOpen")
                                webui_btn = gr.Button("Open WebUI ↗", link=_wurl, link_target="_blank", visible=bool(_wurl), size="sm",
                                                      min_width=110, scale=0, elem_id="webuiOpen")
                                new_chat = gr.Button("Conversație nouă", min_width=126, size="sm", scale=0)
                            from . import assistants, sources as _sources
                            with gr.Row(elem_id="chatSetup"):
                                helper = gr.Dropdown(assistants.names(), value=assistants.NONE, label="Asistent", min_width=170, scale=2)
                                chat_kb = gr.Dropdown(_sources.kb_choices(), value="", label="Răspunde și din documente", min_width=170, scale=2)
                                chat_web = gr.Radio(_sources.WEB, value="local", label="Internet", min_width=220, scale=3)
                                think = gr.Radio([("Da", True), ("Nu", False)], value=_prefs.get("think", True) is not False,
                                                 label="Gândire", min_width=100, scale=1, elem_id="thinkPick")
                            with gr.Row(elem_id="chatShell", equal_height=False):
                                # lista conversațiilor salvate (ca la Claude / ChatGPT)
                                with gr.Column(scale=0, min_width=210, elem_id="chatSide"):
                                    chat_search = gr.Textbox(placeholder="Caută în conversații", show_label=False,
                                                             container=False, elem_id="chatSearch")
                                    chat_nav = gr.Radio(_chat.sidebar_choices(), value=None, show_label=False,
                                                        container=False, elem_id="chatNav")
                                    with gr.Accordion("Redenumește / șterge", open=False, elem_id="chatManage"):
                                        chat_title = gr.Textbox(placeholder="Nume nou", show_label=False,
                                                                container=False)
                                        with gr.Row():
                                            chat_ren = gr.Button("Redenumește", size="sm", min_width=90)
                                            chat_del = gr.Button("Șterge", size="sm", variant="stop", min_width=70)
                                with gr.Column(scale=1, min_width=300, elem_id="chatMain"):
                                    chatbot = gr.Chatbot(height="clamp(300px, 42vh, 590px)", label="Conversație",
                                                         show_label=False, buttons=["copy", "copy_all"],
                                                         elem_id="dialog", editable="all",
                                                         placeholder='<div class="studioWelcome"><strong>Cu ce te pot ajuta?</strong>'
                                                         '<p>Scrie o întrebare sau atașează un document (PDF, Word, text). Un model compatibil primește și imagini, înregistrări sau clipuri.</p></div>',
                                                         **chatbot_kw)
                                    gr.HTML('<div class="mediaGuide"><span>Audio · 60 s</span>'
                                            '<span>Video · 60 s · până la 4 cadre, fără sunet</span>'
                                            '<span>Documente · PDF, Word, text, CSV: trage-le aici și întreabă</span></div>')
                                    gr.HTML((hud.WEB / "recorder.html").read_text(),
                                            js_on_load=(hud.WEB / "recorder.js").read_text())
                                    msg = gr.MultimodalTextbox(label="Mesaj", show_label=False, file_types=["image", "audio", "video", *sorted(_rag.EXTS)],
                                                               sources=["upload"],
                                                               file_count="multiple", elem_id="composer", lines=1,
                                                               max_lines=8, placeholder="Scrie mesajul…",
                                                               submit_btn=True, stop_btn=True)
                                    api_hist, chat_id = gr.State([]), gr.State(None)
                                    with gr.Row(elem_id="chatActions"):
                                        chat_stats = gr.Markdown(elem_id="replyStats")
                                        dictation = gr.HTML('<button type="button" class="sm secondary" aria-pressed="false">Dictează</button>',
                                                            js_on_load=(hud.WEB / "dictate.js").read_text(), elem_id="dictate")
                                        cont = gr.Button("Continuă răspunsul", size="sm", min_width=170, scale=0, visible=False)
                                        listen = gr.Button("Ascultă", size="sm", min_width=100, scale=0)
                                        retry = gr.Button("Regenerează în chat nou", size="sm", min_width=175, scale=0)
                                    from . import voice
                                    voice_out = gr.Audio(label="Răspunsul cu voce", visible=False, autoplay=True, interactive=False,
                                                         buttons=["download"],
                                                         elem_id="voiceOut")
                                    with gr.Column(visible=False, elem_id="voiceSetup") as voice_box:
                                        gr.Markdown("Vocea românească „Mihai” citește răspunsurile pe calculatorul tău, fără internet. Se "
                                                    "descarcă o singură dată circa 130 MB (Piper de pe PyPI, vocea de pe Hugging Face) și "
                                                    "ocupă 270 MB în `voce/`.")
                                        voice_get = gr.Button("Instalează vocea")
                                    voice_seen = gr.State(None)
                                    from . import dictate
                                    with gr.Column(visible=False, elem_id="dictateSetup") as dictate_box:
                                        gr.Markdown("Dictarea folosește modelul Whisper, pe procesor și fără internet. Se descarcă o singură dată "
                                                    "circa 1 GB de pe Hugging Face (`openai/whisper-small`).")
                                        dictate_get = gr.Button("Descarcă Whisper")
                            with gr.Accordion("Export", open=False, elem_id="archive"):
                                hist_exp = gr.Button("Export Markdown", min_width=132)
                                hist_file = gr.File(label="Fișier exportat", visible=False)
                            with gr.Accordion("Parametrii conversației", open=False):
                                sys_p = gr.Textbox(label="Instrucțiuni de sistem (pentru conversația aceasta)", lines=2,
                                                   value="Ești un asistent util. Răspunde concis.")
                                with gr.Row():
                                    max_new = gr.Slider(16, 16384, value=2048, step=16, label="Tokeni noi")
                                    temp = gr.Slider(0, 2, value=0.7, step=0.05, label="Temperatură")
                                    top_p = gr.Slider(0.05, 1, value=0.95, step=0.05, label="Top P")
                                voice_on = gr.Checkbox(False, label="Citește răspunsurile cu voce")
                                with gr.Row():
                                    use_mem = gr.Checkbox(value=True, label="Folosește memoria (⚙️ Setări → Memorie)")
                                    mem_propose = gr.Button("Propune ce să rețină din conversația asta", size="sm")
                                gr.Markdown("**Asistent nou:** păstrează instrucțiunile, parametrii, documentele și internetul alese acum, ca să "
                                            "le pornești cu un clic. Cu același nume îl înlocuiești.")
                                helper_model = gr.Checkbox(False, label="Ține minte și modelul încărcat acum")
                                with gr.Row():
                                    helper_name = gr.Textbox(label="Numele asistentului", placeholder="ex. Răspunsuri clienți", scale=3)
                                    helper_save = gr.Button("Salvează asistentul", min_width=170, scale=0)
                                    helper_del = gr.Button("Șterge asistentul", min_width=160, scale=0)
                            gen_in = [chatbot, api_hist, chat_id, sys_p, max_new, temp, top_p, use_mem, chat_web, chat_kb, think]
                            gen_out = [chatbot, msg, chat_stats, api_hist, chat_id]
                            nav_out = [chat_nav, cont]

                            def nav_refresh(q, cid):
                                ch = _chat.sidebar_choices(q)
                                return (gr.update(choices=ch, value=cid if cid in [v for _, v in ch] else None),
                                        gr.update(visible=_chat.can_continue(cid)))
                            new_chat.click(lambda: ([], [], None, "", None, gr.update(value=None, visible=False),
                                                    gr.update(value=None), "", gr.update(visible=False)), None,
                                           [chatbot, api_hist, chat_id, chat_stats, msg, hist_file, chat_nav, chat_title, cont])
                            retry.click(
                                _chat.regenerate, [chatbot, api_hist, sys_p, max_new, temp, top_p, use_mem, chat_web, chat_kb, think],
                                gen_out, show_progress="hidden").then(nav_refresh, [chat_search, chat_id], nav_out)
                            sent = msg.submit(_chat.chat_fn, [msg, *gen_in], gen_out, show_progress="hidden")
                            sent.then(nav_refresh, [chat_search, chat_id], nav_out)
                            more = cont.click(_chat.continue_reply, gen_in, gen_out, show_progress="hidden")
                            more.then(nav_refresh, [chat_search, chat_id], nav_out)
                            think.input(lambda v: _prefs.put("think", bool(v)), think, None, show_progress="hidden")
                            demo.load(lambda: _prefs.get("think", True) is not False, None, think, show_progress="hidden")
                            msg.stop(_chat.request_stop, None, None, queue=False)
                            again = chatbot.retry(_chat.retry_inplace, gen_in, gen_out, show_progress="hidden")
                            again.then(nav_refresh, [chat_search, chat_id], nav_out)
                            speech = dict(concurrency_id="voice", concurrency_limit=1, show_progress="hidden")
                            for answered in (sent, again):
                                answered.then(voice.ui_auto, [voice_on, chatbot, voice_seen], [voice_out, chat_stats, voice_seen], **speech)
                            listen.click(voice.ui_listen, chatbot, [voice_out, chat_stats, voice_box, voice_seen], **speech)
                            dictation.dictate(dictate.ui_dictate, msg, [msg, chat_stats, dictate_box], concurrency_id="dictate",
                                              concurrency_limit=1, show_progress="hidden").then(
                                None, js="() => document.dispatchEvent(new Event('lab:dictated'))")
                            dictate_get.click(dictate.ui_get, None, [chat_stats, dictate_box], show_progress="hidden")
                            voice_on.input(voice.ui_toggle, voice_on, voice_box, show_progress="hidden")
                            voice_get.click(voice.install, None, [chat_stats, voice_box], show_progress="hidden")
                            demo.load(lambda: bool(_prefs.get("voice", False)), None, voice_on, show_progress="hidden")
                            # altă conversație: nu rămâne vocea celei dinainte
                            gr.on([new_chat.click, chat_nav.input], lambda: gr.update(value=None, visible=False), None, voice_out,
                                  show_progress="hidden")
                            chatbot.edit(_chat.edit_message, gen_in, gen_out, show_progress="hidden").then(
                                nav_refresh, [chat_search, chat_id], nav_out)
                            chat_search.change(nav_refresh, [chat_search, chat_id], nav_out, show_progress="hidden")
                            def open_saved_chat(selected):
                                return (*_chat.sidebar_open(selected), gr.update(value=None, visible=False), None)

                            def delete_saved_chat(selected, query, session, current):
                                result = _chat.sidebar_delete(selected, query, session)
                                if result[-1] is not None:
                                    return (gr.skip(), result[1], *(gr.skip() for _ in range(6)))
                                if selected != current:
                                    return (*result[:2], *(gr.skip() for _ in range(6)))
                                return (*result, "", gr.update(value=None, visible=False), None)

                            chat_nav.input(open_saved_chat, chat_nav,
                                           [chatbot, api_hist, sys_p, chat_id, chat_stats, chat_title, use_mem, hist_file, msg]).then(
                                lambda cid: gr.update(visible=_chat.can_continue(cid)), chat_id, cont, show_progress="hidden")
                            chat_ren.click(_chat.chat_rename, [chat_id, chat_title], [chat_nav, chat_stats])
                            chat_del.click(delete_saved_chat, [chat_nav, chat_search, gr.State({}), chat_id],
                                           [chat_nav, chat_stats, chatbot, api_hist, chat_id, chat_title, hist_file, msg]).then(
                                lambda cid: gr.update(visible=_chat.can_continue(cid)), chat_id, cont, show_progress="hidden")
                            hist_exp.click(_chat.chat_export, [chat_id, chatbot, sys_p], [hist_file, chat_stats])
                            mem_propose.click(_chat.propose_memory, api_hist, chat_stats)

                        with gr.Column(visible=False, elem_id="imageStudio") as imggen_box:
                            gr.HTML('<div class="modeHead">' + hud.glyph("image") + 'Generare de imagini</div>')
                            with gr.Row():
                                with gr.Column(scale=2):
                                    ig_prompt = gr.Textbox(label="Descrierea imaginii (preferabil în engleză)", lines=3,
                                                           value="a cozy wooden cabin in snowy mountains at sunset, "
                                                                 "warm light, highly detailed, photo")
                                    ig_neg = gr.Textbox(label="Ce vrei să excluzi", value="blurry, low quality")
                                    ig_hint = gr.Markdown()
                                    with gr.Row():
                                        ig_steps = gr.Slider(1, 80, value=25, step=1, label="Pași")
                                        ig_guid = gr.Slider(0, 15, value=7.0, step=0.5, label="Ghidaj")
                                    with gr.Row():
                                        ig_w = gr.Slider(256, 1536, value=512, step=64, label="Lățime")
                                        ig_h = gr.Slider(256, 1536, value=512, step=64, label="Înălțime")
                                    with gr.Row():
                                        ig_seed = gr.Number(value=-1, label="Seed (-1 = aleator)", precision=0)
                                        ig_n = gr.Slider(1, 4, value=1, step=1, label="Imagini")
                                    ig_btn = gr.Button("Generează", elem_id="nxRunImage", variant="primary")
                                with gr.Column(scale=3):
                                    ig_out = gr.Gallery(label="Rezultat", columns=2, height=520)
                                    ig_stats = gr.Markdown(elem_id="nxImageStats")
                            ig_btn.click(_engine.generate_image, [ig_prompt, ig_neg, ig_steps, ig_guid, ig_w, ig_h, ig_seed, ig_n],
                                         [ig_out, ig_stats])

                        with gr.Column(visible=False, elem_id="mediaStudio") as generic_box:
                            gr.HTML('<div class="modeHead">' + hud.glyph("vision") + 'Testare multimedia și text</div>')
                            with gr.Group(visible=False) as text_box:
                                g_text = gr.Textbox(label="Text (pentru similaritate: câte o frază pe linie; "
                                                          "fill-mask: folosește tokenul de mască, ex. [MASK] sau <mask>)", lines=4)
                                g_labels = gr.Textbox(label="Etichete (doar zero-shot, separate prin virgulă)")
                            with gr.Group(visible=False) as image_box:
                                g_image = gr.Image(type="pil", label="Imagine")
                            with gr.Group(visible=False) as audio_box:
                                g_language = gr.Radio([("Română", "ro"), ("Detectare automată", "auto")],
                                                      value="ro", label="Limba pentru Whisper multilingv")
                                g_clean = gr.Checkbox(value=False, label="Reducere zgomot și reglare nivel · Whisper")
                                gr.HTML((hud.WEB / "recorder.html").read_text(),
                                        js_on_load=(hud.WEB / "recorder.js").read_text())
                                g_audio = gr.Audio(type="filepath", label="Audio · fișier sau microfon",
                                                   sources=["upload"], elem_id="speechClip")
                            g_btn = gr.Button("Rulează", variant="primary", elem_id="nxRunMedia")
                            g_stats = gr.Markdown(elem_id="nxMediaStats")
                            g_out = gr.JSON(label="Rezultat")
                            transcript = gr.Textbox(elem_id="nxTranscript", label="Transcriere", lines=4, visible=False,
                                                    interactive=False, buttons=["copy"])

                            def run_studio(text, labels, image, audio, language, clean):
                                result, stats = _tools.run_generic(text, labels, image, audio, language, clean)
                                speech = isinstance(result, dict) and isinstance(result.get("text"), str)
                                return (gr.update(value=None if speech else result, visible=not speech), stats,
                                        gr.update(visible=speech, value=result["text"] if speech else ""))

                            g_btn.click(run_studio, [g_text, g_labels, g_image, g_audio, g_language, g_clean],
                                        [g_out, g_stats, transcript])

                vis = [chat_box, generic_box, text_box, image_box, audio_box, imggen_box]
                local_pick.change(_engine.on_pick_local, local_pick, task_pick)
                def chain_load(ev):
                    """Încarcă modelul ales în Testare (folosit de ▶️ și de butoanele din alte taburi)."""
                    return ev.then(_engine.load_model, [local_pick, task_pick, dev_pick, ngl, threads, nctx, engine,
                                                        numa], [load_msg] + vis).then(
                        lambda m: _prefs.put("model", m) if MODEL["kind"] else None, local_pick, None).then(
                        lambda: _engine.image_defaults() if MODEL["kind"] == "diffusers" else
                        (gr.update(), gr.update(), ""), None, [ig_steps, ig_guid, ig_hint])
                chain_load(load_btn.click(lambda: None, None, None))

                # asistentul completează câmpurile; dacă are un model al lui, îl și încarcă
                helper_need = gr.State("")
                chosen = helper.input(assistants.apply, helper, [sys_p, max_new, temp, top_p, use_mem, chat_web, chat_kb, helper_need,
                                                                 helper_name, chat_stats], show_progress="hidden")

                def helper_ready(name):
                    if not name:
                        raise gr.Error("", visible=False, print_exception=False)  # nimic de încărcat: lanțul se oprește
                    return gr.update(choices=_local.local_choices(), value=name), _engine.on_pick_local(name)
                chain_load(chosen.then(helper_ready, helper_need, [local_pick, task_pick], show_progress="hidden").success(
                    lambda: None, None, None))
                demo.load(lambda: (gr.update(choices=assistants.names()), gr.update(choices=_sources.kb_choices())), None, [helper, chat_kb],
                          show_progress="hidden")
                helper_save.click(assistants.save, [helper_name, sys_p, max_new, temp, top_p, use_mem, chat_web, chat_kb, helper_model],
                                  [helper, chat_stats])
                helper_del.click(assistants.delete, [helper, gr.State({})], [helper, chat_stats])
                def strata_seen_now(old):
                    on = [face_run.online("strata") is not None, studio.state()[0] in ("ready", "empty")]
                    return (gr.skip(),) * 3 if on == old else (gr.update(visible=on[0]), gr.update(visible=on[1]), on)

                view_timer("testare", seconds=5).tick(strata_seen_now, strata_seen,
                                                     [strata_btn, unsloth_btn, strata_seen], show_progress="hidden")
                def refresh_knowledge(value):
                    choices = _sources.kb_choices()
                    return gr.update(choices=choices, value=value if value in {k for _, k in choices} else "")

                view_entry("testare").enter(refresh_knowledge, chat_kb, chat_kb, show_progress="hidden")

                def apply_profile(p):
                    v = _engine.PROFILES.get(p)
                    if not v:
                        return (gr.update(),) * 5
                    # NUMA doar unde chiar sunt mai multe procesoare (ex. Dell cu 2 Xeon)
                    return (v["nctx"], v["ngl"], v["kv"], gr.update(choices=_engine.draft_choices(), value=v["draft"]),
                            _nodes > 1 if v.get("numa") else gr.update())
                profile.input(apply_profile, profile, [nctx, ngl, kv_pick, draft_pick, numa])
                profile.change(_prefs.saver("profile"), profile, None, show_progress="hidden")
                for comp in (nctx, ngl, kv_pick, draft_pick):  # o modificare manuală trece pe „Personalizat”
                    comp.input(lambda: "custom", None, profile, show_progress="hidden")
                tuning = tune_btn.click(lambda: (gr.update(interactive=False), gr.update(visible=True)), None,
                                        [tune_btn, tune_stop], show_progress="hidden").then(
                    tune.tune, local_pick, tune_msg, show_progress="hidden", concurrency_id="tune", concurrency_limit=1)
                tuning.then(lambda: (gr.update(interactive=True), gr.update(visible=False), _prefs.get("profile", "custom")),
                            None, [tune_btn, tune_stop, profile], show_progress="hidden").then(
                    lambda: _engine.task_visibility(None) if not MODEL["kind"] else (gr.skip(),) * len(vis), None, vis,
                    show_progress="hidden")
                tune_stop.click(tune.cancel, None, None, show_progress="hidden")
                local_pick.change(lambda m: gr.skip() if tune.LOCK.locked() else tune.status(m), local_pick, tune_msg,
                                  show_progress="hidden")
                draft_dl.click(_engine.draft_download, local_pick, load_msg)

                def set_free(v):
                    _engine.SPEED["free_ollama"] = bool(v)
                    _prefs.put("free_ollama", bool(v))
                free_oll.change(set_free, free_oll, None, show_progress="hidden")

                def free_ollama_now():
                    import hflab.ollama as _oll
                    held = _oll.loaded()
                    if not held:
                        return "Ollama nu ține niciun model în memorie."
                    names = _oll.unload()
                    return f"✅ Ollama a eliberat {sum(v for _, v in held) / 2 ** 30:.1f} GB ({', '.join(names)})."
                free_now.click(free_ollama_now, None, load_msg)

                def set_gpus(g, sp):
                    _engine.SPEED.update(gpus=g or "auto", split=(sp or "").replace(" ", ""))
                    _prefs.put("gpus", g or "auto")
                    _prefs.put("split", (sp or "").replace(" ", ""))
                gpu_pick.change(set_gpus, [gpu_pick, split_in], None, show_progress="hidden")
                split_in.change(set_gpus, [gpu_pick, split_in], None, show_progress="hidden")
                unload_btn.click(_engine.unload_model, None, load_msg).then(lambda: _engine.task_visibility(None), None, vis)
                ref_btn.click(lambda: gr.update(choices=_local.local_choices()), None, local_pick)

            # --- Două modele
            with tests_tab, gr.Column(elem_id="comparePane"):
                with gr.Column(elem_id="pairLab"):
                    with gr.Row(elem_id="pairHeading"):
                        gr.HTML('<div class="pairTitle"><small>HF LAB &nbsp; / &nbsp; TEST A/B</small>'
                                '<h1>Compară modele</h1></div>')
                        cmp_ref = gr.Button("Actualizează", scale=0, min_width=112)
                        cmp_unload = gr.Button("Oprește ambele", scale=0, min_width=128)
                        cmp_load_btn = gr.Button("Încarcă ambele", variant="primary", scale=0, min_width=145)
                    cmp_msg = gr.Markdown(elem_id="pairNotice")
                    _cc = _compare.cmp_choices()

                    def comparison_panel(side):
                        with gr.Column(elem_id="side" + side, elem_classes=["pairSide"], min_width=260):
                            with gr.Row(elem_classes=["pairIdentity"]):
                                gr.HTML(_compare.portrait(side), elem_classes=["pairFace"])
                                with gr.Column(min_width=120, elem_classes=["pairPick"]):
                                    gr.HTML(f'<div class="sideLabel">MODEL <b>{side}</b></div>')
                                    pick = gr.Dropdown(_cc, value=None, label=f"Model {side}", show_label=False,
                                                       allow_custom_value=True, container=False)
                            stats = gr.HTML(_compare.metrics(side), elem_classes=["pairStats"])
                            conversation = gr.Chatbot(height="clamp(245px, 30vh, 480px)", label=f"Răspuns {side}",
                                                     show_label=False, buttons=["copy", "copy_all"],
                                                     elem_classes=["pairChat"],
                                                     placeholder=f'<div class="pairEmpty"><b>{side}</b>'
                                                                 f'Răspunsul modelului {side}</div>', **chatbot_kw)
                        return pick, conversation, stats

                    with gr.Row(elem_id="pairGrid", equal_height=True):
                        cmp_a, cmp_chat_a, cmp_st_a = comparison_panel("A")
                        cmp_b, cmp_chat_b, cmp_st_b = comparison_panel("B")
                    gr.HTML((hud.WEB / "comparison.html").read_text(), elem_id="pairBalance")
                    with gr.Row(elem_id="pairCompose"):
                        cmp_q = gr.Textbox(label="Întrebare comună", show_label=False, container=False,
                                           placeholder="Scrie aceeași întrebare pentru ambele modele…",
                                           lines=1, max_lines=6, min_width=160, scale=5)
                        cmp_send = gr.Button("Trimite la ambele", variant="primary", min_width=140, scale=1)
                    with gr.Row(elem_id="pairVote"):
                        v_a = gr.Button("Prefer A", min_width=80, elem_id="voteA")
                        v_t = gr.Button("Egal", min_width=65)
                        v_b = gr.Button("Prefer B", min_width=80, elem_id="voteB")
                        cmp_clear = gr.Button("Golește conversațiile", min_width=155)
                    cmp_score_md = gr.Markdown(_compare.cmp_score(), elem_id="pairScore")
                    with gr.Accordion("Parametri și metodă de măsurare", open=False):
                        gr.Markdown("Modelele răspund pe rând, fiecare cu propriul istoric. Reîncărcarea perechii "
                                    "începe conversații noi. GGUF folosește setările din Testare și porturile "
                                    "interne 8081 și 8082. Poți alege și modele din Ollama sau alte servere.\n\n"
                                    "Durata include așteptarea primului token. Viteza se calculează după primul "
                                    "token, pe baza numărului raportat de server. N/A indică date indisponibile.")
                        cmp_sys = gr.Textbox(label="Instrucțiuni comune", value="Ești un asistent util. Răspunde concis.")
                        with gr.Row():
                            cmp_max = gr.Slider(16, 4096, value=512, step=16, label="Tokeni noi")
                            cmp_temp = gr.Slider(0, 2, value=0.7, step=0.05, label="Temperatură")
                pair_outputs = [cmp_chat_a, cmp_chat_b, cmp_st_a, cmp_st_b]
                pair_queue = dict(concurrency_id="comparison", concurrency_limit=1)
                cmp_load_btn.click(_compare.load_pair, [cmp_a, cmp_b, ngl, nctx, threads, numa],
                                   [cmp_msg, *pair_outputs, cmp_score_md], **pair_queue)
                cmp_unload.click(_compare.stop_pair, None, [cmp_msg, cmp_st_a, cmp_st_b, cmp_score_md], **pair_queue)
                cmp_ref.click(lambda: (gr.update(choices=_compare.cmp_choices()),) * 2, None, [cmp_a, cmp_b])
                gr.on([cmp_q.submit, cmp_send.click], _compare.cmp_run,
                      [cmp_q, cmp_chat_a, cmp_chat_b, cmp_sys, cmp_max, cmp_temp, cmp_a, cmp_b],
                      [*pair_outputs, cmp_q], show_progress="hidden", **pair_queue)
                for btn, v in ((v_a, "A"), (v_t, "="), (v_b, "B")):
                    btn.click(lambda a, b, v=v: _compare.cmp_vote(v, a, b), [cmp_chat_a, cmp_chat_b], cmp_score_md, **pair_queue)
                cmp_clear.click(_compare.reset_pair, None, [*pair_outputs, cmp_score_md], **pair_queue)
                demo.load(_compare.reset_pair, None, [*pair_outputs, cmp_score_md], show_progress="hidden")

            # --- Documente: model care răspunde doar din documentele tale
            training_selection = gr.State(None)  # fișierul ales pentru Antrenare din Dialog AI sau Documente
            with tab["documente"]:
                from .document_view import library as document_library, scope_label
                _kbs = _rag.kb_list()
                initial_kb = _kbs[0] if _kbs else None
                docs = _rag.docs_rows(initial_kb)
                doc_scope = gr.State(None)
                doc_library = gr.HTML(document_library(initial_kb, docs), elem_id="docLibrary",
                                      js_on_load=(hud.WEB / "documents.js").read_text())
                with gr.Row(equal_height=False, elem_classes=["opsArea"], elem_id="docDesk"):
                    with gr.Column(scale=3, min_width=280, elem_classes=["opsPanel"]):
                        gr.HTML('<h3>Surse locale</h3>')
                        with gr.Row():
                            rag_model = gr.Dropdown(_rag.chat_models(), value=None, allow_custom_value=True,
                                                    label="Model", scale=4)
                            rag_load = gr.Button("Încarcă", variant="primary", scale=1, min_width=100)
                        rag_load_msg = gr.Markdown()
                        kb_pick = gr.Dropdown(_kbs, value=_kbs[0] if _kbs else None, label="Bază de documente",
                                              allow_custom_value=False)
                        kb_md = gr.Markdown(_rag.kb_info(_kbs[0] if _kbs else None))
                        with gr.Row():
                            kb_new = gr.Textbox(label="Bază nouă", elem_id="docCreate", placeholder="ex. Regulamente firmă", scale=3)
                            kb_create = gr.Button("Creează", scale=1, min_width=90)
                        kb_files = gr.File(elem_id="docFiles", label="Adaugă documente (PDF, Word, TXT, MD, HTML, CSV)",
                                           file_count="multiple", file_types=sorted(_rag.EXTS))
                        kb_folder = gr.Textbox(label="…sau un folder întreg", placeholder="/media/aurora/HDD_Extern/documente")
                        kb_add = gr.Button("Adaugă în bază", elem_id="nxDocAdd", variant="primary")
                        kb_msg = gr.Markdown(elem_id="nxDocStats")
                        with gr.Accordion("Administrare documente", open=False):
                            kb_df = gr.Dataframe(value=docs,
                                                 headers=["document", "pagini", "fragmente", "mărime", "adăugat"],
                                                 interactive=False, wrap=True, max_height=300)
                            with gr.Row():
                                kb_doc = gr.Dropdown([row[0] for row in docs], value=None, label="Document", scale=3)
                                kb_rm = gr.Button("Scoate", scale=1, min_width=80)
                            kb_del = gr.Button("Șterge toată baza", variant="stop", size="sm")
                        with gr.Accordion("Reguli de răspuns", open=False):
                            rag_strict = gr.Checkbox(value=True, label="Strict: răspunde doar dacă găsește fragmente "
                                                                       "relevante (altfel „Nu găsesc…”)")
                            rag_k = gr.Slider(2, 12, value=6, step=1, label="Câte fragmente primește modelul")
                            rag_max = gr.Slider(128, 4096, value=1024, step=64, label="Lungime maximă a răspunsului (tokeni)")
                    with gr.Column(scale=7, min_width=320, elem_classes=["opsPanel"]):
                        gr.HTML('<h3>Conversație cu surse</h3><p>În modul strict, modelul caută răspunsul în baza selectată.</p>')
                        scope_info = gr.HTML(scope_label(None))
                        rag_chat = gr.Chatbot(elem_id="docChat", height="clamp(320px, 50vh, 640px)", label="Întrebări", show_label=False,
                                              buttons=["copy", "copy_all"],
                                              placeholder='<div class="studioWelcome"><strong>Întreabă documentele</strong>'
                                              '<p>Răspunsurile vin doar din documentele bazei alese, cu sursele [1], [2]…'
                                              '</p></div>', **chatbot_kw)
                        with gr.Row():
                            rag_q = gr.Textbox(elem_id="docQuestion", show_label=False, container=False, placeholder="Întrebarea ta…",
                                               scale=5, lines=1, max_lines=6)
                            rag_send = gr.Button("Întreabă", variant="primary", scale=1, min_width=100)
                        rag_clear = gr.Button("Conversație nouă", size="sm")

                kb_outs = [kb_pick, kb_df, kb_doc, kb_md, doc_library, doc_scope, scope_info]
                doc_library.sourcepick(_rag.select_document, kb_pick, [doc_library, doc_scope, scope_info, rag_chat],
                                       show_progress="hidden")

                def rag_load_model(v, ngl_, threads_, nctx_, eng, numa_, progress=gr.Progress()):
                    if not v:
                        raise gr.Error("Alege un model.", print_exception=False)
                    return _engine.load_model(v, _engine.on_pick_local(v), "auto", ngl_, threads_, nctx_, eng, numa_,
                                              progress=progress)[0]
                rag_load.click(rag_load_model, [rag_model, ngl, threads, nctx, engine, numa], rag_load_msg)
                rag_model.focus(lambda v: gr.update(choices=_rag.chat_models(), value=v), rag_model, rag_model)
                kb_pick.input(_rag.kb_refresh, kb_pick, kb_outs, show_progress="hidden").success(lambda: [], None, rag_chat)
                kb_create.click(_rag.ui_create, kb_new, [*kb_outs, kb_new, kb_msg]).success(lambda: [], None, rag_chat)
                kb_add.click(_rag.ui_add, [kb_pick, kb_files, kb_folder, doc_scope], [*kb_outs, kb_files, kb_folder, kb_msg],
                             concurrency_id="rag_index", concurrency_limit=1)
                kb_rm.click(_rag.ui_remove_doc, [kb_pick, kb_doc], [*kb_outs, kb_msg]).success(
                    lambda: [], None, rag_chat)
                kb_del.click(_rag.ui_delete_kb, [kb_pick, gr.State({})], [*kb_outs, kb_msg, rag_chat])
                gr.on([rag_q.submit, rag_send.click], _rag.ui_ask, [rag_q, rag_chat, kb_pick, rag_k, rag_strict, rag_max, doc_scope],
                      [rag_chat, rag_q], show_progress="hidden")
                rag_clear.click(lambda: [], None, rag_chat)
                from . import doc_train
                _dt_open, _dt_in, _dt_out = doc_train.build(kb_pick, doc_scope, tabs, training_selection)
                view_entry("documente").enter(_dt_open, _dt_in, _dt_out, show_progress="hidden")

            # --- Servere
            with face_tab, srv_area:
                node_saved = gr.State({})
                with gr.Row(elem_id="nodeToolbar", elem_classes=["opsArea"]):
                    gr.Markdown("Starea API-urilor locale · Pornirea și oprirea folosesc serviciile instalate.")
                    scan_btn = gr.Button("Actualizează", scale=0, min_width=135)
                with gr.Accordion("Configurare și conectare API", open=False, elem_id="nodeConfig") as node_panel:
                    node_help = gr.Markdown(app_manager.APPS["ollama"]["note"])
                    with gr.Row():
                        srv_preset = gr.Dropdown(list(hf_apps.SERVER_PRESETS), value="Ollama", label="Aplicație", scale=2)
                        srv_url = gr.Textbox(value=hf_apps.SERVER_PRESETS["Ollama"], label="URL API (/v1)", scale=3)
                        srv_key = gr.Textbox(label="Cheie API opțională", type="password", scale=2)
                    node_model = gr.Dropdown([], label="Model pentru pornirea serverului", visible=False,
                                             allow_custom_value=True, interactive=True)
                    gr.Markdown("URL-ul este folosit la conectare. Comenzile și monitorizarea vizează serviciul local. "
                                "Modelul pentru pornire se aplică la următoarea pornire. Cheia nu se salvează.")
                    with gr.Row():
                        node_apply = gr.Button("Salvează în sesiune", variant="primary")
                        srv_models_btn = gr.Button("Listează modelele")
                        srv_model = gr.Dropdown([], label="Model pentru testare", allow_custom_value=True, scale=2)
                        srv_connect = gr.Button("Folosește pentru testare")
                    srv_msg = gr.Markdown()
                node_feedback = gr.Markdown(elem_id="nodeFeedback")
                node_cards = gr.HTML('<div class="nodeSummary">Se verifică serviciile…</div>', elem_id="nodes",
                                     js_on_load=(hud.WEB / "servers.js").read_text())
                with gr.Accordion("Inventar API și modele disponibile", open=False):
                    scan_df = gr.Dataframe(headers=["aplicație", "URL", "stare", "modele"], interactive=False, wrap=True)
                mgr_msg = gr.Markdown()
                mgr_bar = gr.HTML()
                with gr.Accordion("Manager de aplicații", open=False, elem_id="nodeAdmin"):
                    gr.Markdown("Selectează aplicațiile pe care vrei să le administrezi. Acțiunile de mai jos se aplică tuturor celor bifate.")
                    mgr_pick = gr.CheckboxGroup(choices=app_manager.checkbox_choices(), value=[], label="Aplicații",
                                                show_label=False)
                    with gr.Accordion("Detalii despre aplicații", open=False):
                        mgr_df = gr.Dataframe(headers=["aplicație", "instalat", "server", "instalare", "mărime", "detalii"],
                                              value=app_manager.status_rows(), interactive=False, wrap=True,
                                              column_widths=["13%", "14%", "17%", "11%", "8%", "37%"])
                    with gr.Row():
                        mgr_model = gr.Dropdown(_servers.mgr_model_choices(), value=None, label="Model pentru server (llama.cpp: GGUF – gol = "
                                                "primul GGUF local · vLLM/SGLang: folder local sau org/model)",
                                                allow_custom_value=True, scale=3)
                        mgr_purge = gr.Checkbox(label="la dezinstalare, șterge și datele/modelele aplicației", value=False,
                                                scale=2)
                        mgr_variant = gr.Dropdown([("automat (recomandat: CUDA pe NVIDIA)", "auto"), ("NVIDIA CUDA 13.5", "cuda-13.5"),
                                                   ("NVIDIA CUDA 12.8 (plăci mai vechi)", "cuda-12.8"), ("Vulkan", "vulkan"),
                                                   ("doar CPU", "cpu")], value="auto", label="Variantă llama.cpp (la instalare / actualizare)",
                                                  scale=2)
                    with gr.Row():
                        mgr_inst = gr.Button("Instalează", variant="primary")
                        mgr_upd = gr.Button("Actualizează")
                        mgr_uninst = gr.Button("Dezinstalează", variant="stop")
                        mgr_start = gr.Button("Pornește")
                        mgr_stop = gr.Button("Oprește")
                        mgr_cancel = gr.Button("Anulează acțiunea")
                        mgr_refresh = gr.Button("Reîmprospătează")
                    mgr_log = gr.Textbox(label="Jurnal", lines=10, max_lines=20, autoscroll=True, interactive=False)
                node_out = [node_cards, scan_df, services]
                config_out = [srv_url, srv_key, srv_model, node_model, node_help, srv_msg]
                def open_dock(saved, evt: gr.EventData):
                    return gr.Tabs(selected="interfete"), gr.update(open=True), *ops.configure(saved, evt)

                services.opendock(open_dock, node_saved, [tabs, srv_area, node_panel, srv_preset, *config_out],
                                  show_progress="hidden").success(None, js="() => window.hfScroll('#nodeConfig')")
                node_cards.configure(ops.configure, node_saved, [node_panel, srv_preset, *config_out],
                                     trigger_mode="always_last", show_progress="minimal").success(None, js="""() => {
                    requestAnimationFrame(() => document.querySelector('#nodeConfig')?.scrollIntoView({block:'start'}))
                }""")
                node_cards.control(ops.control, node_saved, node_feedback, concurrency_id="node-action",
                                   concurrency_limit=1).then(ops.monitor, None, node_out, show_progress="hidden")
                srv_preset.input(ops.configuration, [srv_preset, node_saved], config_out)
                node_apply.click(ops.save_config, [srv_preset, srv_url, node_model, node_saved], [node_saved, srv_msg])
                mgr_timer = view_timer("interfete")
                mgr_in = [mgr_pick, mgr_model, mgr_purge, mgr_variant, gr.State({})]
                for btn, act in [(mgr_inst, "install"), (mgr_upd, "update"), (mgr_uninst, "uninstall"), (mgr_start, "start"),
                                 (mgr_stop, "stop"), (mgr_cancel, "cancel")]:
                    btn.click(lambda k, m, p, v, session, act=act: _servers.mgr_action(act, k, m, p, v, session), mgr_in, mgr_msg).then(
                        _servers.mgr_refresh_all, mgr_pick, [mgr_pick, mgr_df]).then(ops.monitor, None, node_out, show_progress="hidden")
                mgr_refresh.click(_servers.mgr_refresh_all, mgr_pick, [mgr_pick, mgr_df]).then(
                    lambda: gr.update(choices=_servers.mgr_model_choices()), None, mgr_model).then(ops.monitor, None, node_out, show_progress="hidden")
                mgr_seen, mgr_ticks = gr.State(-1), gr.State(0)
                mgr_timer.tick(_servers.mgr_poll, [mgr_pick, mgr_seen, mgr_ticks],
                               [mgr_bar, mgr_log, mgr_pick, mgr_df, mgr_seen, mgr_ticks])
                scan_timer.tick(ops.monitor, None, node_out, show_progress="hidden")
                scan_btn.click(ops.monitor, None, node_out, show_progress="hidden")
                srv_url.input(lambda: gr.update(choices=[], value=None), None, srv_model, show_progress="hidden")
                srv_models_btn.click(_servers.server_list_models, srv_url, [srv_model, srv_msg])
                srv_connect.click(_servers.server_connect, [srv_url, srv_model, srv_key], [srv_msg] + vis)

            with tests_tab, gr.Column(elem_id="benchPane"):
                gr.HTML(ops.heading("speed", "PERFORMANȚĂ", "Benchmark"))
                from .bench_view import quality_board
                _rows = _tools.bench_load()
                b_chart = gr.HTML(_tools.board(_rows), elem_id="raceLive")
                advice_cards, advice_open = work_ui.advice_panel()
                queue = dict(concurrency_id="benchmark", concurrency_limit=1)
                with gr.Column(elem_classes=["opsPanel", "opsArea", "benchPanel"]):
                    gr.HTML('<h3>Test de viteză</h3><p>Modelele rulează succesiv cu același prompt și aceiași parametri.</p>')
                    b_prompt = gr.Textbox(label="Prompt", lines=2, max_lines=6, value=_tools.BENCH_PROMPT)
                    with gr.Row():
                        b_tokens = gr.Slider(32, 1024, value=256, step=32, label="Tokeni generați")
                        b_runs = gr.Slider(1, 5, value=2, step=1, label="Rulări pe model")
                    b_models = gr.Dropdown(_local.local_choices(), multiselect=True,
                                           label="Compară mai multe modele (se încarcă pe rând, cu setările din 🧪 Testare)")
                    with gr.Row():
                        b_cmp = gr.Button("Compară modelele bifate", variant="primary")
                        b_btn = gr.Button("Doar modelul încărcat acum", elem_id="nxBenchRun")
                        b_night = gr.Button("Pune în coada de noapte")
                    b_msg = gr.Markdown(elem_id="nxBenchStats")
                with gr.Column(elem_classes=["opsPanel", "opsArea", "benchPanel"]):
                    gr.HTML('<h3>Rezultate și istoric</h3>')
                    b_df = gr.Dataframe(value=_rows, headers=_tools.BENCH_HEADERS, interactive=False, wrap=False, max_height=360)
                    with gr.Row():
                        b_exp = gr.Button("Exportă CSV")
                        b_clear = gr.Button("Șterge istoricul", variant="stop", elem_id="clearBench")
                        b_file = gr.File(label="CSV")
                    def refresh_board():
                        rows = _tools.bench_load()
                        return rows, _tools.board(rows)

                    demo.load(refresh_board, None, [b_df, b_chart], show_progress="hidden")
                    b_btn.click(_tools.benchmark_live, [b_prompt, b_tokens, b_runs], [b_df, b_chart, b_msg], show_progress="hidden", **queue)
                    b_cmp.click(_tools.run_compare, [b_models, b_prompt, b_tokens, b_runs, engine, ngl, nctx, threads, numa],
                                [b_df, b_chart, b_msg], show_progress="hidden", **queue)
                    machine = [engine, ngl, nctx, threads, numa]
                    b_night.click(night.add_bench, [b_models, b_prompt, b_tokens, b_runs, *machine], b_msg)
                    b_models.focus(lambda v: gr.update(choices=_local.local_choices(), value=v), b_models, b_models)
                    b_exp.click(_tools.export_bench, None, b_file)
                    b_clear.click(_tools.bench_clear, None, [b_df, b_chart, b_msg], show_progress="hidden", **queue)


                with gr.Column(elem_classes=["opsPanel", "opsArea", "benchPanel"]):
                    gr.Markdown("### Test de calitate\n"
                                f"{len(_quality.QUESTIONS)} întrebări cu răspuns cunoscut (matematică, logică, cunoștințe, română, "
                                "respectarea instrucțiunilor, cod), notate automat. Codul generat rulează într-un proces "
                                "separat, cu timp și memorie limitate. Folosește modelele bifate mai sus sau modelul încărcat.")
                    with gr.Row():
                        q_cmp = gr.Button("Notează modelele bifate", variant="primary")
                        q_cur = gr.Button("Doar modelul încărcat acum")
                        q_night = gr.Button("Pune în coada de noapte")
                        q_clear = gr.Button("Șterge scorurile", variant="stop", elem_id="clearScores")
                    q_msg = gr.Markdown()
                    def latest_scores():
                        return quality_board(_quality.quality_rows())

                    score_cards = gr.HTML(latest_scores())
                    q_df = gr.Dataframe(value=_quality.quality_rows(), headers=_quality.HEADERS, interactive=False,
                                        wrap=False, max_height=320, label="Scoruri")
                    q_df.change(latest_scores, None, score_cards, show_progress="hidden")
                    with gr.Accordion("Răspunsurile ultimului model", open=False):
                        q_det = gr.Dataframe(headers=["categorie", "întrebare", "răspuns", "corect"], interactive=False,
                                             wrap=True, max_height=420)
                    with gr.Accordion("Întrebări proprii", open=False):
                        gr.Markdown(_quality.CUSTOM_HELP)
                        q_custom = gr.Button("Creează / verifică fișierul cu întrebări proprii")
                        q_custom_md = gr.Markdown()
                        q_custom.click(_quality.create_custom_file, None, q_custom_md)
                    q_plot = gr.ScatterPlot(_quality.quality_speed(), x="viteza", y="scor", color="model",
                                            x_title="viteză (tok/s)", y_title="scor calitate (%)", height=300,
                                            title="Calitate × viteză (sus-dreapta = cel mai bun compromis)")
                    q_cur.click(_quality.ui_quality_current, None, [q_df, q_det, q_msg], **queue).then(
                        _quality.quality_speed, None, q_plot)
                    q_cmp.click(_quality.ui_quality_compare, [b_models, engine, ngl, nctx, threads, numa], [q_df, q_det, q_msg], **queue).then(
                        _quality.quality_speed, None, q_plot)
                    q_night.click(night.add_quality, [b_models, *machine], q_msg)
                    q_clear.click(_quality.quality_clear, None, [q_df, q_det, q_msg], **queue).then(_quality.quality_speed, None, q_plot)
                    b_df.change(_quality.quality_speed, None, q_plot, show_progress="hidden")

                with gr.Column(elem_classes=["opsPanel", "opsArea", "benchPanel"], elem_id="versusPanel"):
                    from . import versus
                    gr.HTML("<h3>Original și antrenat</h3><p>Aceleași întrebări, înainte și după antrenare: ce a învățat din "
                            "exemplele tale și ce a păstrat din cunoștințele generale.</p>")
                    vs_list = versus.choices()
                    with gr.Row():
                        vs_model = gr.Dropdown(vs_list, value=vs_list[0][1] if vs_list else None, label="Model antrenat", scale=4)
                        vs_go = gr.Button("Compară cu originalul", variant="primary", scale=1, min_width=190)
                    vs_msg = gr.Markdown()
                    vs_card = gr.HTML(versus.card(vs_list[0][1] if vs_list else None))

                    def vs_open(value):
                        found = versus.choices()
                        value = value if value in [v for _, v in found] else found[0][1] if found else None
                        return gr.update(choices=found, value=value), versus.card(value)

                    vs_model.change(versus.card, vs_model, vs_card, show_progress="hidden")
                    vs_go.click(versus.run, [vs_model, engine, ngl, nctx, threads, numa], [vs_card, q_df, q_det, vs_msg], **queue).then(
                        _quality.quality_speed, None, q_plot)

                code_view, code_note = work_ui.code_panel(machine, queue)
                views = [work_ui.ranking_panel(machine, queue)]
            with tests_tab, gr.Column(elem_id="batchPane"):
                views.append(work_ui.batch_panel(machine, queue))
            with tests_tab, gr.Column(elem_id="nightPane"):
                views.append(work_ui.night_panel())
            with tests_tab:
                view_entry("teste", "benchPane").enter(vs_open, vs_model, [vs_model, vs_card], show_progress="hidden")
                view_entry("teste", "benchPane").enter(*code_view, show_progress="hidden").then(
                    work_ui.advice.view, None, advice_cards, show_progress="hidden")
                gr.on([b_msg.change, q_msg.change, code_note.change], work_ui.advice.view, None, advice_cards, show_progress="hidden",
                      trigger_mode="always_last")
                for pane, view in zip(("benchPane", "batchPane", "nightPane"), views):
                    view_entry("teste", pane).enter(*view, show_progress="hidden")

            # --- Sistem
            with settings_tab, gr.Column(elem_id="systemPane"):
                gr.HTML(ops.heading("chip", "TELEMETRIE", "Sistem"))
                from .system_view import system_panel
                gr.HTML(system_panel())
                with gr.Column(elem_classes=["opsArea", "opsPanel"], elem_id="checkPanel"):
                    from . import check
                    gr.HTML("<h3>Verifică acest calculator</h3><p>Placa, driverul, motoarele și memoria: ce merge aici, ce nu și "
                            "cum se repară. Durează câteva secunde și nu schimbă nimic.</p>")
                    check_go = gr.Button("Verifică acest calculator", variant="primary")
                    check_out = gr.HTML()
                    with gr.Accordion("Raport de copiat", open=False, visible=False) as check_box:
                        check_txt = gr.Textbox(label="Raport", lines=12, interactive=False, buttons=["copy"])
                    check_go.click(check.ui_check, None, [check_out, check_txt], concurrency_id="check", concurrency_limit=1).then(
                        lambda: gr.update(visible=True), None, check_box, show_progress="hidden")
                gr.HTML('<h3>Configurația stației</h3>')
                sys_tiles = gr.HTML(elem_id="stationDetails")
                sys_refresh = gr.Button("Actualizează configurația", variant="primary")
                with gr.Accordion("Raport complet și recomandări", open=False):
                    sys_md = gr.Markdown()
                sys_refresh.click(ops.system_report, None, [sys_tiles, sys_md])

            with settings_tab, gr.Column(elem_id="prefsPane"):
                gr.HTML((hud.WEB / "settings.html").read_text(),
                        js_on_load=(hud.WEB / "settings.js").read_text())
                with gr.Column(elem_id="appPanel"):
                    gr.HTML(ops.heading("start", "APLICAȚIE", "Pornire și versiune").replace("h1>", "h2>"))
                    auto_on = gr.Checkbox(value=autostart.enabled(), label="Pornește HF Lab automat când mă autentific")
                    auto_info = gr.Markdown(autostart.status())
                    up_info = gr.Markdown(updates.status())
                    with gr.Row():
                        up_check = gr.Button("Caută versiune nouă", size="sm", min_width=150)
                        up_go = gr.Button("Actualizează", size="sm", min_width=130, variant="primary", visible=False)
                        up_back = gr.Button("Revino la versiunea dinainte", size="sm", min_width=190, visible=False)
                        up_restart = gr.Button("Repornește HF Lab", variant="primary", min_width=150)
                    up_msg = gr.Markdown(elem_id="updateMsg")
                with gr.Column(elem_id="memoryPanel"):
                    gr.HTML(ops.heading("chip", "CONTEXT", "Memorie").replace("h1>", "h2>"))
                    gr.Markdown("Informațiile bifate sunt trimise modelului la începutul conversațiilor noi când "
                                "„Folosește memoria” este activată în Testare. Pentru a șterge un rând, "
                                "apasă pe el, apoi pe „Șterge rândul”.")
                    mem_df = gr.Dataframe(_memory.table(), headers=["folosită", "ce reține", "de unde", "când"],
                                          datatype=["bool", "str", "str", "str"], column_count=(4, "fixed"),
                                          column_widths=["max(112px, 15%)", "max(220px, 47%)", "max(130px, 18%)", "max(160px, 20%)"],
                                          interactive=True, wrap=True, label="Memorie")
                    mem_row = gr.State(None)  # id-ul rândului ales pentru ștergere
                    with gr.Row():
                        mem_new = gr.Textbox(placeholder="ex. Lucrez pe Linux Mint și prefer răspunsuri scurte",
                                             show_label=False, scale=4)
                        mem_add = gr.Button("Adaugă", min_width=90, scale=0)
                        mem_del = gr.Button("Șterge rândul", min_width=130, scale=0, interactive=False)
                        mem_save = gr.Button("Salvează modificările", variant="primary", min_width=170, scale=0)
                    with gr.Column(visible=bool(_memory.pending_choices())) as mem_pend_box:
                        mem_pending = gr.CheckboxGroup(_memory.pending_choices(),
                                                       label="Propuneri de la model (bifează și alege)")
                        with gr.Row():
                            mem_keep = gr.Button("Păstrează selectate", size="sm")
                            mem_drop = gr.Button("Refuză selectate", size="sm")
                    mem_msg = gr.Markdown()
                with gr.Column(elem_id="webuiPanel"):
                    gr.HTML(ops.heading("api", "CONECTARE", "Open WebUI").replace("h1>", "h2>"))
                    gr.Markdown("Butonul „Open WebUI ↗” din Testare / Chat AI deschide instanța aleasă "
                                "aici. " + _webui.HELP)
                    with gr.Row():
                        webui_pick = gr.Dropdown(_webui.choices(), value=_webui.current_url(), label="Instanța folosită",
                                                 scale=4)
                        webui_ref = gr.Button("Caută din nou", min_width=110, scale=0)
                    webui_bridge = gr.Checkbox(value=bool(_prefs.get("webui_bridge")),
                                               label="Legătură HF Lab → Open WebUI: modelul încărcat în llama.cpp "
                                                     "e vizibil pentru Open WebUI (doar containerele Docker, nu rețeaua)")
                    webui_state = gr.Markdown(_webui.bridge_start() if _prefs.get("webui_bridge")
                                              else _webui.bridge_status())
                    with gr.Row():
                        octx = gr.Dropdown(_ollama.CTX_CHOICES, value=_prefs.get("ollama_ctx") or 16384, scale=4,
                                           label="Memoria conversației la modelele Ollama",
                                           info="Cât text ține minte un model când îl folosești prin Ollama, de exemplu "
                                                "în Open WebUI. Se aplică și modelelor adăugate din HF Lab.")
                        octx_ok = gr.Button("Aplică", min_width=110, scale=0)
                    octx_msg = gr.Markdown()
                with gr.Column(elem_id="backupPanel"):
                    gr.HTML(ops.heading("book", "MUTARE", "Export / import date").replace("h1>", "h2>"))
                    gr.Markdown("Toate datele tale într-o arhivă (fără modele și fără token-ul Hugging Face): "
                                "o duci pe Dell și o imporți acolo. Modelele le copiezi separat sau le descarci din nou.")
                    with gr.Row():
                        with gr.Column():
                            bk_parts = gr.CheckboxGroup(_backup.choices(), value=_backup.default_selection(),
                                                        label="Ce intră în export")
                            bk_exp = gr.Button("📦 Exportă", size="sm")
                            bk_file = gr.File(label="Arhiva", interactive=False)
                            bk_msg = gr.Markdown()
                        with gr.Column():
                            bk_in = gr.File(file_types=[".zip"], label="Importă o arhivă hflab-date-….zip")
                            bk_info = gr.Markdown()
                            bk_ok = gr.Checkbox(False, label="Înlocuiește fișierele cu același nume "
                                                              "(fac întâi automat o copie a datelor de acum)")
                            bk_imp = gr.Button("📥 Importă", size="sm")
                            bk_res = gr.Markdown()
                            bk_get = gr.Button("Descarcă modelele care lipsesc", size="sm", visible=False)
                    with gr.Row():
                        bk_every = gr.Radio(list(_backup.INTERVALS), value=_backup.auto_settings()[0],
                                            label="Backup automat (memorie, conversații, setări, Dialog AI, antrenări)")
                        bk_keep = gr.Number(_backup.auto_settings()[1], precision=0, minimum=1, maximum=50,
                                            label="Câte arhive automate păstrez", scale=0, min_width=190)
                        bk_now = gr.Button("🕒 Fă backup acum", size="sm", scale=0, min_width=170)
                    bk_auto = gr.Markdown(_backup.auto_status())
                    with gr.Row():
                        bk_second = gr.Dropdown(_backup.second_choices(), value=_prefs.get("auto_second") or "",
                                                allow_custom_value=True, label="Copiază arhivele automate și pe alt disc",
                                                info="Alege un disc conectat sau scrie calea unui folder.", scale=4)
                        bk_second_ok = gr.Button("Folosește discul", min_width=150, scale=0)
                    bk_second_msg = gr.Markdown(_backup.second_status())
                def up_view():
                    return (updates.status(), gr.update(visible=bool(updates.INFO["new"])),
                            gr.update(visible=bool(updates.previous())))
                up_out = [up_info, up_go, up_back]

                def up_checked():
                    if updates.managed():
                        updates.check()
                    return up_view()

                def up_restart_if(text):
                    if (text or "").startswith("✅"):
                        updates.restart()

                def up_restart_now():
                    why = face_run._busy()
                    return f"⚠️ Nu am repornit: {why}." if why else "✅ Repornesc HF Lab…"
                # pagina se reîncarcă singură după ce aplicația revine
                reload_js = """text => { if ((text || '').startsWith('✅')) { const again = () => fetch('/', {cache: 'no-store'})
                    .then(r => r.ok ? location.reload() : setTimeout(again, 1500)).catch(() => setTimeout(again, 1500));
                    setTimeout(again, 6000) } return [text] }"""
                auto_on.input(autostart.switch, auto_on, auto_info, show_progress="hidden").then(
                    autostart.enabled, None, auto_on, show_progress="hidden")
                up_check.click(up_checked, None, up_out)
                for button, action in ((up_go, updates.update), (up_back, updates.go_back), (up_restart, up_restart_now)):
                    button.click(action, None, up_msg, concurrency_id="update", concurrency_limit=1).then(
                        up_restart_if, up_msg, None, js=reload_js, show_progress="hidden").then(
                        up_view, None, up_out, show_progress="hidden")
                bk_exp.click(_backup.export, bk_parts, [bk_file, bk_msg])
                for c in (bk_every, bk_keep):
                    c.change(_backup.auto_save, [bk_every, bk_keep], bk_auto, show_progress="hidden")
                bk_now.click(lambda: (_backup.auto_run()[1] + "  \n" + _backup.auto_status()), None, bk_auto).then(
                    _backup.second_status, None, bk_second_msg, show_progress="hidden")
                bk_second_ok.click(_backup.second_save, bk_second, bk_second_msg).then(
                    _backup.auto_status, None, bk_auto, show_progress="hidden")
                bk_in.change(_backup.inspect, bk_in, bk_info).then(_backup.missing_view, bk_in, bk_get, show_progress="hidden")
                bk_get.click(_backup.fetch_missing, bk_in, bk_res)
                bk_imp.click(_backup.restore, [bk_in, bk_ok], bk_res)

                def mem_view(note=""):
                    ch = _memory.pending_choices()
                    return (_memory.table(), gr.update(choices=ch, value=[]), gr.update(visible=bool(ch)), note,
                            None, gr.update(interactive=False))
                mem_out = [mem_df, mem_pending, mem_pend_box, mem_msg, mem_row, mem_del]

                def webui_set(url):
                    _prefs.put("webui_url", url)
                    return _webui.button_update(refresh=False)
                webui_pick.input(webui_set, webui_pick, webui_btn)
                webui_bridge.input(_webui.bridge_toggle, webui_bridge, webui_state)
                octx_ok.click(_ollama.set_context, octx, octx_msg)
                webui_ref.click(lambda: (gr.update(choices=_webui.choices(True), value=_webui.current_url()),
                                         _webui.button_update(False)), None, [webui_pick, webui_btn])
                def preferences_view(parts):
                    return (*up_view(), autostart.enabled(), autostart.status(),
                            gr.update(choices=_backup.second_choices()), _backup.second_status(),
                            gr.update(choices=_backup.choices(), value=parts), _backup.auto_status(),
                            _ollama.context_status(), *mem_view())

                view_entry("settings", "prefsPane").enter(
                    preferences_view, bk_parts,
                    [*up_out, auto_on, auto_info, bk_second, bk_second_msg, bk_parts,
                     bk_auto, octx_msg, *mem_out], show_progress="hidden")

                def mem_add_fn(t):
                    added = _memory.add(t)
                    return (*mem_view("✅ Adăugat." if added else "⚠️ Gol sau există deja."), "" if added else t)
                gr.on([mem_add.click, mem_new.submit], mem_add_fn, mem_new, mem_out + [mem_new])

                def mem_save_fn(rows):
                    kept, removed = _memory.save_table(rows)
                    return mem_view(f"💾 Salvat: {kept} rânduri" + (f", {removed} șterse." if removed else "."))
                mem_save.click(mem_save_fn, mem_df, mem_out)

                def mem_pick_fn(evt: gr.SelectData):
                    item = _memory.find(evt.row_value)
                    if not item:
                        changed = any(str(cell or "").strip() for cell in (evt.row_value or [])[1:])
                        return None, gr.update(interactive=False), (
                            "Rândul are modificări nesalvate: apasă întâi „Salvează modificările”." if changed else "")
                    text = item["text"] if len(item["text"]) <= 80 else item["text"][:80] + "…"
                    return item["id"], gr.update(interactive=True), f"Rând ales: „{text}”"

                def mem_del_fn(key, rows):
                    text = _memory.remove(key)
                    if not text:
                        return mem_view("⚠️ Rândul nu mai există.")
                    return (_memory.without(rows, text), *mem_view(f"🗑️ Șters: „{text}”")[1:])
                mem_df.select(mem_pick_fn, None, [mem_row, mem_del, mem_msg], show_progress="hidden")
                mem_del.click(mem_del_fn, [mem_row, mem_df], mem_out)
                mem_keep.click(lambda ids: mem_view(f"✅ Păstrate: {_memory.resolve_pending(ids, True)}."),
                               mem_pending, mem_out)
                mem_drop.click(lambda ids: mem_view(f"🗑️ Refuzate: {_memory.resolve_pending(ids, False)}."),
                               mem_pending, mem_out)

            with settings_tab, gr.Column(elem_id="lookPane"):
                gr.HTML(visuals.gallery(), js_on_load=(hud.WEB / "palette.js").read_text())

            # --- Interfețe
            with face_tab:
                with face_area:
                    face_bar = gr.HTML(face_setup.progress(), elem_id="faceBar",
                                       js_on_load=(hud.WEB / "interfaces.js").read_text())
                    bar_seen = gr.State("")
                    initial_faces = interfaces.html()
                    faces = gr.HTML(initial_faces, elem_id="faces",
                                    js_on_load=(hud.WEB / "interfaces.js").read_text())
                    face_seen = gr.State(initial_faces)

                face_out = [faces, face_seen, deck, app_f, gguf_f, task_f]

                def pick_face(key):
                    filters = interfaces.pick(key)
                    view = interfaces.html()
                    return view, view, hud.cards(), *filters

                def on_pick(evt: gr.EventData):
                    return pick_face(evt.face)

                def on_models(evt: gr.EventData):
                    return *pick_face(evt.face), gr.Tabs(selected="modele")

                faces.pick(on_pick, None, face_out, show_progress="hidden")
                faces.models(on_models, None, [*face_out, tabs],
                             show_progress="hidden")
                deck.allmodels(lambda: pick_face(""), None, face_out, show_progress="hidden")
                faces.train(lambda: gr.Tabs(selected="antrenare"), None, tabs, show_progress="hidden")
                faces.opendock(open_dock, node_saved, [tabs, srv_area, node_panel, srv_preset, *config_out],
                               show_progress="hidden").success(None, js="() => window.hfScroll('#nodeConfig')")
                follow_out = [faces, face_seen, face_bar, bar_seen]

                def on_install(old, bar, evt: gr.EventData):
                    warning = face_setup.install(evt.face)
                    if warning:
                        gr.Warning(warning)
                    return interfaces.follow(old, bar)

                def on_cancel(evt: gr.EventData):
                    face_setup.cancel(evt.face)

                faces.install(on_install, [face_seen, bar_seen], follow_out, show_progress="hidden")
                def on_run(old, bar, evt: gr.EventData):
                    warning = face_run.start(evt.face, evt.model)
                    if warning:
                        gr.Warning(warning)
                    _webui.instances(True)
                    return interfaces.follow(old, bar)

                def on_halt(evt: gr.EventData):
                    warning = face_run.stop(evt.face)
                    if warning:
                        gr.Warning(warning)
                    _webui.instances(True)
                    return _engine.task_visibility(None) if not MODEL["kind"] else (gr.skip(),) * len(vis)

                def on_chat(evt: gr.EventData):
                    text, views = face_run.connect(evt.face, evt.model)
                    return gr.Tabs(selected="testare"), text or gr.skip(), *(views or (gr.skip(),) * len(vis))

                def on_model(evt: gr.EventData):
                    face_run.choose(evt.face, evt.model)
                    view = interfaces.html()
                    return view, view

                def on_get(old, bar, evt: gr.EventData):
                    ok, text = face_run.get_model(evt.face)
                    (gr.Info if ok else gr.Warning)(text)
                    return interfaces.follow(old, bar)

                def on_see(evt: gr.EventData):
                    best = face_run.tip(evt.face)
                    return (best["repo"], gr.Tabs(selected="cauta")) if best else (gr.skip(), gr.skip())

                def after(event):
                    event.then(ops.monitor, None, node_out, show_progress="hidden").then(
                        interfaces.refresh, face_seen, [faces, face_seen], show_progress="hidden")

                def simple(action):
                    def run(old, bar, evt: gr.EventData):
                        warning = action(evt.face)
                        if warning:
                            gr.Warning(warning)
                        return interfaces.follow(old, bar)
                    return run

                def on_answer(op):
                    def run(old, bar):
                        warning = face_run.forget() if op == "forget" else face_run.answer(op)
                        if warning:
                            gr.Warning(warning)
                        return interfaces.follow(old, bar)
                    return run

                after(faces.remove(simple(face_setup.remove), [face_seen, bar_seen], follow_out, show_progress="hidden"))
                after(faces.back(simple(face_setup.back), [face_seen, bar_seen], follow_out, show_progress="hidden"))
                for op in ("freerun", "anyway", "forget"):
                    after(getattr(face_bar, op)(on_answer(op), [face_seen, bar_seen], follow_out, show_progress="hidden").then(
                        lambda: _engine.task_visibility(None) if not MODEL["kind"] else (gr.skip(),) * len(vis), None, vis,
                        show_progress="hidden"))
                after(faces.run(on_run, [face_seen, bar_seen], follow_out, show_progress="hidden"))
                for source in (faces, face_bar):
                    after(source.halt(on_halt, None, vis, show_progress="hidden"))
                faces.chat(on_chat, None, [tabs, load_msg, *vis], show_progress="hidden")
                faces.model(on_model, None, [faces, face_seen], show_progress="hidden")
                after(faces.get(on_get, [face_seen, bar_seen], follow_out, show_progress="hidden"))
                faces.see(on_see, None, [q, tabs], show_progress="hidden")
                face_bar.cancel(on_cancel, None, None, show_progress="hidden")
                view_timer("interfete").tick(interfaces.follow, [face_seen, bar_seen], follow_out, show_progress="hidden")
                def refresh_instances(old):
                    _webui.instances(True)
                    face_run.prepare_tips()
                    return interfaces.refresh(old)

                cards_timer = view_timer("interfete", seconds=5, on_entry=True)
                cards_timer.enter(refresh_instances, face_seen, [faces, face_seen], show_progress="hidden")
                cards_timer.tick(interfaces.refresh, face_seen, [faces, face_seen], show_progress="hidden")

                demo.load(lambda: interfaces.search_filters(interfaces.current())[::2], None, [app_f, task_f],
                          show_progress="hidden")

            # --- Dialog AI: două modele cu roluri vorbesc între ele
            with tab["dialog"]:
                from . import dialog_ui as _dialog_ui
                _dlg_open, _dlg_in, _dlg_out = _dialog_ui.build(training_selection)
                view_entry("dialog").enter(_dlg_open, _dlg_in, _dlg_out, show_progress="hidden")
                demo.load(None, None, None, js=_dialog_ui.ICON_JS)

            # --- Antrenare LoRA: din datele strânse în Dialog AI sau din fișiere proprii
            with tab["antrenare"]:
                from . import lora_ui as _lora_ui
                _tr_open, _tr_in, _tr_out = _lora_ui.build(training_selection)
                view_entry("antrenare").enter(_tr_open, _tr_in, _tr_out, show_progress="hidden")
                demo.load(None, None, None, js=_lora_ui.ICON_JS)

        dl_btn.click(_downloads.start_download, [repo, gguf_pick, dl_dest], dl_msg, concurrency_id="download", concurrency_limit=1)
        dl_night.click(night.add_download, [repo, gguf_pick, dl_dest], dl_night_msg)
        dl_dest.focus(lambda v: gr.update(choices=dest_choices(), value=v), dl_dest, dl_dest)
        dl_stop.click(_downloads.stop_download, None, dl_msg)
        dl_resume.click(_downloads.resume_download, None, dl_msg)
        dl_clearq.click(_downloads.clear_queue, None, dl_msg)
        hdd_test.click(_hdd.hdd_to_testare, hdd_pick, [hdd_act, local_pick, task_pick]).then(
            lambda: gr.Tabs(selected="testare"), None, tabs)

        # --- butoane care duc modelul direct în alt tab
        quick_load, quick_pick = neural.companion()

        def to_testare(v):
            if not v:
                raise gr.Error("Alege întâi un model.", print_exception=False)
            return (gr.update(choices=_local.local_choices(), value=v), _engine.on_pick_local(v),
                    gr.Tabs(selected="testare"), "")

        chain_load(quick_load.click(to_testare, quick_pick, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))
        chain_load(act_test.click(to_testare, act_pick, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))
        for kind, button in advice_open.items():  # recomandările din Teste
            def to_recommended(kind=kind):
                found = work_ui.advice.value(kind)
                if not found:
                    raise gr.Error(work_ui.advice.MISSING[kind], print_exception=False)
                return to_testare(found)
            chain_load(button.click(to_recommended, None, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))

        def download_view():
            bar, _, _ = _downloads.download_progress(_downloads.DL["seq"])
            ready = _downloads.DL["status"] == "done" and bool(_downloads.last_download_value())
            return bar, gr.update(visible=ready)

        dl_timer.tick(download_view, None, [dl_bar, dl_test], show_progress="hidden")
        dl_pending = gr.State(None)
        chain_load(dl_test.click(_downloads.last_download_value, None, dl_pending).then(
            to_testare, dl_pending, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))

        open_bench, open_pair = "() => window.hfPane('benchPane')", "() => window.hfPane('comparePane')"

        def to_bench(v, cur):
            if not v:
                return gr.update(), gr.update(), "Alege întâi un model."
            cur = list(cur or [])
            return (gr.update(choices=_local.local_choices(), value=cur + [v] if v not in cur else cur),
                    gr.Tabs(selected="teste"), "")
        act_bench.click(to_bench, [act_pick, b_models], [b_models, tabs, act_msg]).then(None, js=open_bench)

        def to_compare(v, a, b):
            if not v:
                return gr.update(), gr.update(), gr.update(), "Alege întâi un model."
            if not str(v).lower().endswith(".gguf"):
                return gr.update(), gr.update(), gr.update(), "⚠️ Comparația merge doar cu modele GGUF (llama.cpp)."
            ch = _compare.cmp_choices()
            if not a or a == v:
                return gr.update(choices=ch, value=v), gr.update(choices=ch), gr.Tabs(selected="teste"), ""
            return gr.update(choices=ch), gr.update(choices=ch, value=v), gr.Tabs(selected="teste"), ""
        act_cmp.click(to_compare, [act_pick, cmp_a, cmp_b], [cmp_a, cmp_b, tabs, act_msg]).then(None, js=open_pair)
        def open_card(evt: gr.EventData):
            return to_testare(hud.card_value(evt))

        def benchmark_card(cur, evt: gr.EventData):
            return to_bench(hud.card_value(evt), cur)

        def compare_card(a, b, evt: gr.EventData):
            return to_compare(hud.card_value(evt), a, b)

        def find_card(evt: gr.EventData):
            return hud.card_value(evt).replace("__", "/"), gr.Tabs(selected="cauta")

        chain_load(deck.runmodel(open_card, None, [local_pick, task_pick, tabs, act_msg]).success(
            lambda: None, None, None))

        deck_out = [deck_bar, deck_bar_seen, deck, deck_state]

        def card_start(face):
            def run(old, state, evt: gr.EventData):
                warning = face_run.start(face, evt.model)
                if warning:
                    gr.Warning(warning)
                return interfaces.follow_library(old, state)
            return run

        def card_chat(face):
            def run():
                text, views = face_run.connect(face)
                return gr.Tabs(selected="testare"), text or gr.skip(), *(views or (gr.skip(),) * len(vis))
            return run

        def card_halt(face):
            def run():
                warning = face_run.stop(face)
                if warning:
                    gr.Warning(warning)
                return _engine.task_visibility(None) if not MODEL["kind"] else (gr.skip(),) * len(vis)
            return run

        def deck_answer(op):
            def run(old, state):
                warning = face_run.forget() if op == "forget" else face_run.answer(op)
                if warning:
                    gr.Warning(warning)
                return interfaces.follow_library(old, state)
            return run

        def follow_deck(event):
            event.then(ops.monitor, None, node_out, show_progress="hidden").then(
                interfaces.follow_library, [deck_bar_seen, deck_state], deck_out, show_progress="hidden")

        def ollama_card(evt: gr.EventData):
            yield from disk.send_to_ollama(evt.model)

        deck.toollama(ollama_card, None, act_msg, show_progress="hidden").then(hud.cards, None, deck, show_progress="hidden")
        for face in ("strata", "unsloth"):
            follow_deck(getattr(deck, face)(card_start(face), [deck_bar_seen, deck_state], deck_out, show_progress="hidden"))
            getattr(deck, face + "chat")(card_chat(face), None, [tabs, load_msg, *vis], show_progress="hidden")
            follow_deck(getattr(deck, face + "halt")(card_halt(face), None, vis, show_progress="hidden"))
        deck_bar.chat(on_chat, None, [tabs, load_msg, *vis], show_progress="hidden")
        follow_deck(deck_bar.halt(on_halt, None, vis, show_progress="hidden"))
        for op in ("freerun", "anyway", "forget"):
            follow_deck(getattr(deck_bar, op)(deck_answer(op), [deck_bar_seen, deck_state], deck_out, show_progress="hidden"))
        library_timer.tick(interfaces.follow_library, [deck_bar_seen, deck_state], deck_out, show_progress="hidden")
        flight.freemodel(loading.free_all, None, load_msg, show_progress="hidden").then(
            lambda: _engine.task_visibility(None) if not MODEL["kind"] else (gr.skip(),) * len(vis), None, vis,
            show_progress="hidden").then(hud.telemetry, None, sample, show_progress="hidden").then(
            None, None, None, js="() => { const b = document.querySelector('#freeModel'); if (b) delete b.dataset.busy }")
        deck.measure(benchmark_card, b_models, [b_models, tabs, act_msg]).then(None, js=open_bench)
        deck.pairmodel(compare_card, [cmp_a, cmp_b], [cmp_a, cmp_b, tabs, act_msg]).then(None, js=open_pair)
        deck.findmodel(find_card, None, [q, tabs])
        deck.rescan(_local.local_table, None, [local_df, local_info])
        load_msg.change(hud.cards, None, deck, show_progress="hidden")
        hdd_ssd.click(_hdd.hdd_copy_ssd, hdd_pick, [hdd_act, local_pick]).then(_hdd.ssd_cache_info, None, ssd_md).then(
            _engine.on_pick_local, local_pick, task_pick)
        ssd_clear.click(_hdd.ssd_cache_clear, None, [hdd_act, local_pick]).then(_hdd.ssd_cache_info, None, ssd_md)
        hdd_del.click(_hdd.hdd_delete, [hdd_pick, hdd_path, gr.State({})], [hdd_act, hdd_df, hdd_pick, hdd_msg, local_pick, mgr_model])
        lib_add_btn.click(_hdd.lib_add, hdd_path, [hdd_act, lib_md, hdd_drive, local_pick])
        lib_rm_btn.click(_hdd.lib_remove, hdd_path, [hdd_act, lib_md, hdd_drive, local_pick])
        dl_seen = gr.State(0)
        def system_view(seen):
            # Downloads continue when the search view is hidden.
            seq = _downloads.DL["seq"]
            choices = gr.update(choices=_local.local_choices()) if seq != seen else gr.skip()
            quick = gr.update(choices=_rag.chat_models()) if seq != seen else gr.skip()
            return hud.telemetry(), _status.status_html(), choices, quick, seq if seq != seen else gr.skip()

        system_timer.tick(system_view, dl_seen, [sample, status_bar, local_pick, quick_pick, dl_seen], show_progress="hidden")
        local_pick.change(_local.local_table, None, [local_df, local_info])
        def refresh_choices(action, selected, quick):
            def update(items, value):
                return gr.update(choices=items, value=value if any(v == value for _, v in items) else None)
            choices = _local.local_choices()
            return update(choices, action), update(choices, selected), update(_rag.chat_models(), quick)

        pickers = [act_pick, local_pick, quick_pick]
        removal.success(refresh_choices, pickers, pickers, show_progress="hidden")
        refresh_local.click(refresh_choices, pickers, pickers, show_progress="hidden")

        # setări păstrate între reporniri
        for comp, key, cast in [(engine, "engine", None), (nctx, "nctx", int), (ngl, "ngl", int), (threads, "threads", int),
                                (numa, "numa", bool), (kv_pick, "kv", None), (draft_pick, "draft", None),
                                (gguf_f, "fmt", None), (size_f, "size", None), (lim, "limit", int)]:
            comp.change(_prefs.saver(key, cast), comp, None, show_progress="hidden")

        def restore():
            choices = _local.local_choices()
            last = _prefs.get("model")
            ok = last in [v for _, v in choices]
            return (gr.update(choices=choices, value=last if ok else None),
                    _prefs.get("engine", ENGINES[0]) if _prefs.get("engine") in ENGINES else ENGINES[0],
                    _prefs.get("nctx"), _prefs.get("ngl"), _prefs.get("threads", phys),
                    _prefs.get("numa", app_manager.numa_nodes() > 1), _prefs.get("kv"),
                    gr.update(choices=_engine.draft_choices(), value=_prefs.get("draft")),
                    _prefs.get("fmt"), _prefs.get("size"), _prefs.get("limit"))
        demo.load(restore, None, [local_pick, engine, nctx, ngl, threads, numa, kv_pick, draft_pick, gguf_f, size_f, lim])

        # rezultatele și erorile apar și ca notificare în colț (mesajele de sub butoane pot fi în afara ecranului)
        for i, comp in enumerate([act_msg, load_msg, dl_msg, send_msg, del_msg, hdd_act, cmp_msg, srv_msg, mgr_msg, b_msg, q_msg,
                                  rag_load_msg, kb_msg]):
            comp.change(_prefs.toast(i), comp, None, show_progress="hidden")

        demo.load(lambda: _engine.task_visibility(MODEL.get("task")), None, vis, show_progress="hidden")
        demo.load(_account.try_saved_token, None, login_status)
        demo.load(_local.local_table, None, [local_df, local_info])
        demo.load(ops.system_report, None, [sys_tiles, sys_md])
        demo.load(ops.monitor, None, node_out, show_progress="hidden")
    return demo
