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


# ----------------------------------------------------------------------------- UI
CSS = """
/* taburi compacte: toate încap pe un rând, fără meniul „⋯” */
/* (și butoanele ascunse cu care Gradio măsoară câte taburi încap) */
.tab-wrapper .tab-container button { padding-left: 8px !important; padding-right: 8px !important; }
.tab-wrapper .tab-container { gap: 0 !important; }
"""

def build_ui():
    chatbot_kw = {"type": "messages"} if GRADIO_MAJOR < 6 else {}
    phys = psutil.cpu_count(logical=False) or 4

    _engine.SPEED.update(kv=_prefs.get("kv"), draft=_prefs.get("draft"))
    with gr.Blocks(title="HF Lab — testare modele") as demo:
        gr.Markdown("# 🧪 HF Lab — caută, descarcă și testează modele Hugging Face")
        status_bar = gr.HTML(_status.status_html())
        gr.Timer(3).tick(_status.status_html, None, status_bar, show_progress="hidden")

        with gr.Tabs() as tabs:
            # --- Cont
            with gr.Tab("🔑 Cont", id="cont"):
                login_status = gr.Markdown()
                token_in = gr.Textbox(label="Token Hugging Face (opțional, pentru modele gated/private)",
                                      type="password", placeholder="hf_…")
                save_tok = gr.Checkbox(label="Salvează token-ul pe acest calculator", value=False)
                gr.Button("Conectează").click(_account.do_login, [token_in, save_tok], login_status)
                gr.Markdown("Token-ul se creează la huggingface.co → Settings → Access Tokens (tip *Read*).")

            # --- Căutare & descărcare
            with gr.Tab("🔎 Caută", id="cauta"):
                cat_f = gr.Radio(list(CATEGORIES), value="🔎 Toate", label="Categorie", show_label=False)
                cat_note = gr.Markdown()
                with gr.Row():
                    q = gr.Textbox(label="Caută", placeholder="ex. qwen, llama, whisper, bert…", scale=3)
                    task_f = gr.Dropdown(SEARCH_TASKS, value="text-generation", label="Task", scale=2)
                    with gr.Column(scale=2, min_width=180):
                        gguf_f = gr.Dropdown(_search.FORMAT_FILTERS, value="", label="Format")
                        diff_f = gr.Checkbox(label="doar diffusers", value=False)
                    app_f = gr.Dropdown(hf_apps.APP_CHOICES, value="", label="Aplicație", scale=2)
                    size_f = gr.Dropdown(_search.size_filter_choices(), value="", label="Mărime de descărcat", scale=2)
                    lim = gr.Slider(10, 100, value=30, step=10, label="Rezultate", scale=1)
                search_btn = gr.Button("Caută", variant="primary")
                search_msg = gr.Markdown()
                results = gr.Dataframe(headers=["model", "task", "librărie", "adăugat", "de descărcat", "descărcări",
                                                "like-uri"],
                                       column_widths=["34%", "13%", "10%", "10%", "15%", "10%", "8%"],
                                       interactive=False, wrap=True)
                with gr.Row():
                    repo = gr.Textbox(label="Repo selectat", placeholder="org/model", scale=3)
                    details_btn = gr.Button("Detalii", scale=1)
                gguf_pick = gr.CheckboxGroup(label="Fișiere GGUF de descărcat (gol = varianta Q4_K_M)", choices=[])
                _dc = dest_choices()
                _dd = dest_default()
                dl_dest = gr.Dropdown(_dc, value=_dd if _dd in [v for _, v in _dc] else "", allow_custom_value=True,
                                      label="Descarcă în (💽 = HDD extern / bibliotecă; poți scrie și o cale)")
                with gr.Row():
                    dl_btn = gr.Button("⬇️ Descarcă (sau adaugă în coadă)", variant="primary", scale=3)
                    dl_stop = gr.Button("⏹️ Stop", variant="stop", scale=1)
                    dl_resume = gr.Button("▶️ Resume", scale=1)
                    dl_clearq = gr.Button("🧹 Golește coada", scale=1)
                dl_msg = gr.Markdown()
                dl_bar = gr.HTML()
                dl_test = gr.Button("🧪 Testează acum modelul descărcat", variant="primary", visible=False)
                dl_timer = gr.Timer(1.0)
                with gr.Row():
                    send_app = gr.Dropdown([("Ollama", "ollama"), ("Docker Model Runner", "docker-model-runner")],
                                           value="ollama", label="Trimite GGUF-ul direct în aplicație", scale=3)
                    send_btn = gr.Button("📤 Trimite", scale=1)
                send_msg = gr.Markdown()
                apps_md = gr.Markdown(sanitize_html=False)
                details = gr.Markdown()

                search_in = [q, task_f, gguf_f, lim, app_f, cat_f, diff_f, size_f]
                size_f.change(_search.search_models, search_in, [results, search_msg])
                cat_f.change(_search.on_category, cat_f, [task_f, cat_note, diff_f]).then(_search.search_models, search_in, [results, search_msg])
                search_btn.click(_search.search_models, search_in, [results, search_msg])
                q.submit(_search.search_models, search_in, [results, search_msg])
                results.select(_search.on_select_row, results, repo).then(_search.repo_details, repo, [details, gguf_pick, apps_md])
                details_btn.click(_search.repo_details, repo, [details, gguf_pick, apps_md])
                gguf_pick.input(_search.apps_for_pick, [repo, gguf_pick], apps_md)
                send_btn.click(_search.send_to_app, [repo, gguf_pick, send_app], send_msg)

            # --- Modele locale
            with gr.Tab("📦 Modele", id="modele"):
                gr.Markdown("Alege un model (din `models/` sau de pe HDD) și du-l direct unde vrei:")
                with gr.Row():
                    act_pick = gr.Dropdown(_local.local_choices(), value=None, allow_custom_value=True, scale=4,
                                           label="Model", info="🟢 încape pe placă · 🟡 placă + RAM (mai lent) · "
                                                               "🔴 prea mare · 💽 pe HDD · ⚡ copie pe SSD")
                    with gr.Column(scale=2, min_width=220):
                        act_test = gr.Button("🧪 Testează (încarcă acum)", variant="primary")
                        with gr.Row():
                            act_bench = gr.Button("⏱️ Benchmark", size="sm")
                            act_cmp = gr.Button("⚖️ Compară", size="sm")
                act_msg = gr.Markdown()
                local_info = gr.Markdown()
                local_df = gr.Dataframe(headers=["model", "task", "format", "mărime"], interactive=False)
                with gr.Row():
                    del_name = gr.Textbox(label="Șterge model (org/model)", scale=3)
                    del_btn = gr.Button("🗑️ Șterge", variant="stop", scale=1)
                refresh_local = gr.Button("Reîmprospătează")
                del_msg = gr.Markdown()
                refresh_local.click(_local.local_table, None, [local_df, local_info])
                del_btn.click(_local.delete_local, del_name, [del_msg, local_df, local_info])

                gr.Markdown("### 💽 Modele de pe HDD extern sau din alt folder\n"
                            "Alege discul, intră în foldere și vezi ce modele sunt acolo. Modelele rămân pe disc, "
                            "nu se copiază nimic.")
                _drives = library.drives()
                with gr.Row():
                    hdd_drive = gr.Dropdown(_drives, value=_drives[0] if _drives else None, label="Disc / bibliotecă",
                                            allow_custom_value=True, scale=2, min_width=220)
                    hdd_path = gr.Textbox(value=_drives[0] if _drives else "", label="Folder curent (poți scrie o cale)",
                                          scale=4)
                    hdd_up = gr.Button("⬆️ Sus", scale=0, min_width=90)
                    hdd_scan = gr.Button("🔍 Scanează", variant="primary", scale=0, min_width=120)
                hdd_sub = gr.Dropdown([], label="📁 Intră în subfolder", allow_custom_value=True)
                hdd_msg = gr.Markdown()
                hdd_df = gr.Dataframe(headers=["categorie", "model", "format", "mărime", "vision", "memorie",
                                               "încărcare"], interactive=False, wrap=True,
                                      column_widths=["14%", "30%", "13%", "12%", "8%", "14%", "9%"])
                with gr.Row():
                    hdd_pick = gr.Dropdown([], label="Model ales", allow_custom_value=True, scale=3)
                    hdd_test = gr.Button("🧪 Folosește în Testare", variant="primary", scale=1)
                    hdd_llama = gr.Button("🦙 Pornește cu llama.cpp (GPU)", scale=1)
                    hdd_del = gr.Button("🗑️ Șterge de pe disc", variant="stop", scale=1)
                with gr.Row():
                    hdd_ssd = gr.Button("⚡ Copiază pe SSD pentru teste rapide")
                    hdd_ver = gr.Button("🔍 Verifică integritatea")
                    ssd_clear = gr.Button("🧹 Golește copiile de pe SSD")
                hdd_act = gr.Markdown()
                ssd_md = gr.Markdown(_hdd.ssd_cache_info())
                ver_df = gr.Dataframe(headers=["fișier", "mărime", "rezultat"], visible=False, interactive=False)
                hdd_ver.click(_hdd.hdd_verify, hdd_pick, [hdd_act, ver_df])
                with gr.Row():
                    lib_add_btn = gr.Button("📚 Salvează folderul curent ca bibliotecă")
                    lib_rm_btn = gr.Button("✖ Scoate folderul curent din biblioteci")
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
            with gr.Tab("🧪 Testare", id="testare"):
                with gr.Row():
                    local_pick = gr.Dropdown(_local.local_choices(), value=None, allow_custom_value=True,
                                             label="Model local (💽 = de pe HDD extern / bibliotecă)", scale=3)
                    task_pick = gr.Dropdown(CHAT_TASKS + IMAGE_GEN_TASKS + list(GENERIC_TASKS), value="text-generation",
                                            label="Task", scale=2)
                    dev_pick = gr.Radio(["auto", "cuda", "cpu"], value="auto", label="Device", scale=2)
                engine = gr.Radio(ENGINES, value=ENGINES[0], label="Motor pentru GGUF",
                                  info="llama.cpp folosește placa video, merge cu modele noi și cu imagini (mmproj); "
                                       "se instalează singur prima dată (~30 MB).")
                with gr.Accordion("Setări avansate (context, placa video, procesoare)", open=False):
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
                with gr.Row():
                    load_btn = gr.Button("▶️ Încarcă modelul", variant="primary")
                    unload_btn = gr.Button("⏏️ Descarcă din memorie")
                    ref_btn = gr.Button("🔄 Lista modele")
                load_msg = gr.Markdown("Niciun model încărcat.")

                with gr.Group(visible=False) as chat_box:
                    chatbot = gr.Chatbot(height=460, label="Chat", **chatbot_kw)
                    msg = gr.MultimodalTextbox(label="Mesaj", file_types=["image"], file_count="multiple",
                                               placeholder="Scrie și apasă Enter… (📎 atașează imagini pentru modelele "
                                                           "cu vision)")
                    api_hist, chat_id = gr.State([]), gr.State(None)
                    with gr.Row():
                        sys_p = gr.Textbox(label="System prompt", value="Ești un asistent util. Răspunde concis.", scale=3)
                        max_new = gr.Slider(16, 4096, value=512, step=16, label="Max tokeni noi", scale=2)
                        temp = gr.Slider(0, 2, value=0.7, step=0.05, label="Temperatură", scale=1)
                        top_p = gr.Slider(0.05, 1, value=0.95, step=0.05, label="top_p", scale=1)
                    chat_stats = gr.Markdown()
                    with gr.Row():
                        new_chat = gr.Button("🆕 Conversație nouă")
                        hist_pick = gr.Dropdown(_chat.chat_list(), label="Conversații salvate (automat)", scale=3)
                        hist_open = gr.Button("📂 Deschide")
                        hist_exp = gr.Button("📤 Export Markdown")
                        hist_del = gr.Button("🗑️ Șterge", variant="stop")
                    hist_file = gr.File(label="Fișier exportat", visible=False)
                    new_chat.click(lambda: ([], [], None, ""), None, [chatbot, api_hist, chat_id, chat_stats])
                    msg.submit(_chat.chat_fn, [msg, chatbot, api_hist, chat_id, sys_p, max_new, temp, top_p],
                               [chatbot, msg, chat_stats, api_hist, chat_id]).then(
                        lambda: gr.update(choices=_chat.chat_list()), None, hist_pick)
                    hist_pick.focus(lambda v: gr.update(choices=_chat.chat_list(), value=v), hist_pick, hist_pick)
                    hist_open.click(_chat.chat_open, hist_pick, [chatbot, api_hist, sys_p, chat_id, chat_stats])
                    hist_exp.click(_chat.chat_export, [chat_id, chatbot, sys_p], [hist_file, chat_stats])
                    hist_del.click(_chat.chat_delete, hist_pick, [hist_pick, chat_stats])

                with gr.Group(visible=False) as imggen_box:
                    with gr.Row():
                        with gr.Column(scale=2):
                            ig_prompt = gr.Textbox(label="Prompt (în engleză merge cel mai bine)", lines=3,
                                                   value="a cozy wooden cabin in snowy mountains at sunset, "
                                                         "warm light, highly detailed, photo")
                            ig_neg = gr.Textbox(label="Negative prompt (ce să NU apară)", value="blurry, low quality")
                            ig_hint = gr.Markdown()
                            with gr.Row():
                                ig_steps = gr.Slider(1, 80, value=25, step=1, label="Pași")
                                ig_guid = gr.Slider(0, 15, value=7.0, step=0.5, label="Guidance")
                            with gr.Row():
                                ig_w = gr.Slider(256, 1536, value=512, step=64, label="Lățime")
                                ig_h = gr.Slider(256, 1536, value=512, step=64, label="Înălțime")
                            with gr.Row():
                                ig_seed = gr.Number(value=-1, label="Seed (-1 = aleator)", precision=0)
                                ig_n = gr.Slider(1, 4, value=1, step=1, label="Imagini")
                            ig_btn = gr.Button("🎨 Generează", variant="primary")
                        with gr.Column(scale=3):
                            ig_out = gr.Gallery(label="Rezultat", columns=2, height=520)
                            ig_stats = gr.Markdown()
                    ig_btn.click(_engine.generate_image, [ig_prompt, ig_neg, ig_steps, ig_guid, ig_w, ig_h, ig_seed, ig_n],
                                 [ig_out, ig_stats])

                with gr.Group(visible=False) as generic_box:
                    with gr.Group(visible=False) as text_box:
                        g_text = gr.Textbox(label="Text (pentru similaritate: câte o frază pe linie; "
                                                  "fill-mask: folosește tokenul de mască, ex. [MASK] sau <mask>)", lines=4)
                        g_labels = gr.Textbox(label="Etichete (doar zero-shot, separate prin virgulă)")
                    with gr.Group(visible=False) as image_box:
                        g_image = gr.Image(type="pil", label="Imagine")
                    with gr.Group(visible=False) as audio_box:
                        g_audio = gr.Audio(type="filepath", label="Audio")
                    g_btn = gr.Button("Rulează", variant="primary")
                    g_stats = gr.Markdown()
                    g_out = gr.JSON(label="Rezultat")
                    g_btn.click(_tools.run_generic, [g_text, g_labels, g_image, g_audio], [g_out, g_stats])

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
                unload_btn.click(_engine.unload_model, None, load_msg).then(lambda: _engine.task_visibility(None), None, vis)
                ref_btn.click(lambda: gr.update(choices=_local.local_choices()), None, local_pick)

            # --- Două modele
            with gr.Tab("⚖️ Compară", id="compara"):
                gr.Markdown("Aceeași întrebare la două modele, unul lângă altul. Modelele GGUF pornesc în llama.cpp pe "
                            "porturile 8081/8082 (setările din 🧪 Testare → Setări avansate); poți alege și modele din "
                            "Ollama sau alte servere pornite. Răspund pe rând, ca vitezele să fie comparabile.")
                _cc = _compare.cmp_choices()
                with gr.Row():
                    cmp_a = gr.Dropdown(_cc, value=None, label="Model A", allow_custom_value=True)
                    cmp_b = gr.Dropdown(_cc, value=None, label="Model B", allow_custom_value=True)
                with gr.Row():
                    cmp_load_btn = gr.Button("▶️ Încarcă ambele", variant="primary")
                    cmp_unload = gr.Button("⏏️ Oprește ambele")
                    cmp_ref = gr.Button("🔄 Lista modele")
                cmp_msg = gr.Markdown()
                with gr.Row():
                    with gr.Column():
                        cmp_chat_a = gr.Chatbot(height=420, label="A", **chatbot_kw)
                        cmp_st_a = gr.Markdown()
                    with gr.Column():
                        cmp_chat_b = gr.Chatbot(height=420, label="B", **chatbot_kw)
                        cmp_st_b = gr.Markdown()
                cmp_q = gr.Textbox(label="Întrebare (Enter = trimite la ambele)", placeholder="Scrie o întrebare…")
                with gr.Row():
                    cmp_sys = gr.Textbox(label="System prompt", value="Ești un asistent util. Răspunde concis.", scale=3)
                    cmp_max = gr.Slider(16, 4096, value=512, step=16, label="Max tokeni", scale=2)
                    cmp_temp = gr.Slider(0, 2, value=0.7, step=0.05, label="Temperatură", scale=1)
                with gr.Row():
                    v_a = gr.Button("👈 A e mai bun")
                    v_t = gr.Button("🤝 Egal")
                    v_b = gr.Button("B e mai bun 👉")
                    cmp_clear = gr.Button("🆕 Golește")
                cmp_score_md = gr.Markdown(_compare.cmp_score())
                cmp_load_btn.click(_compare.cmp_load, [cmp_a, cmp_b, ngl, nctx, threads, numa], cmp_msg).then(
                    _compare.cmp_score, None, cmp_score_md)
                cmp_unload.click(lambda: (_compare.cmp_stop("A"), _compare.cmp_stop("B"), "Oprite.")[-1], None, cmp_msg)
                cmp_ref.click(lambda: (gr.update(choices=_compare.cmp_choices()),) * 2, None, [cmp_a, cmp_b])
                cmp_q.submit(_compare.cmp_run, [cmp_q, cmp_chat_a, cmp_chat_b, cmp_sys, cmp_max, cmp_temp],
                             [cmp_chat_a, cmp_chat_b, cmp_st_a, cmp_st_b, cmp_q])
                for btn, v in ((v_a, "A"), (v_t, "="), (v_b, "B")):
                    btn.click(lambda h, v=v: _compare.cmp_vote(v, h), cmp_chat_a, cmp_score_md)
                cmp_clear.click(lambda: ([], [], "", ""), None, [cmp_chat_a, cmp_chat_b, cmp_st_a, cmp_st_b])

            # --- Benchmark
            with gr.Tab("🔌 Servere", id="servere"):
                gr.Markdown("Testează modele care rulează în **Ollama, LM Studio, Jan, llama.cpp, vLLM, SGLang, "
                            "Docker Model Runner, Lemonade** – prin API-ul lor compatibil OpenAI. "
                            "După conectare, chat-ul din 🧪 Testare și ⏱️ Benchmark folosesc serverul ales, "
                            "așa că poți compara viteza aplicațiilor între ele.")
                scan_btn = gr.Button("🔍 Detectează serverele pornite")
                scan_df = gr.Dataframe(headers=["aplicație", "URL", "stare", "modele"], interactive=False, wrap=True)
                with gr.Row():
                    srv_preset = gr.Dropdown(list(hf_apps.SERVER_PRESETS), value="Ollama", label="Aplicație", scale=2)
                    srv_url = gr.Textbox(value=hf_apps.SERVER_PRESETS["Ollama"], label="URL API (/v1)", scale=3)
                    srv_key = gr.Textbox(label="Cheie API (de obicei goală)", type="password", scale=2)
                with gr.Row():
                    srv_models_btn = gr.Button("Listează modelele", scale=1)
                    srv_model = gr.Dropdown([], label="Model", allow_custom_value=True, scale=3)
                    srv_connect = gr.Button("🔗 Folosește pentru testare", variant="primary", scale=1)
                srv_msg = gr.Markdown()
                gr.Markdown("### 🧩 Instalează / dezinstalează aplicații")
                gr.Markdown("Bifează aplicațiile, apoi apasă un buton. Lângă fiecare nume vezi starea live "
                            "(✅ instalat / ⬜ neinstalat · 🟢 pornit / ⚪ oprit); se actualizează singură la câteva secunde.")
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
                    mgr_inst = gr.Button("⬇️ Instalează", variant="primary")
                    mgr_upd = gr.Button("⬆️ Actualizează")
                    mgr_uninst = gr.Button("🗑️ Dezinstalează", variant="stop")
                    mgr_start = gr.Button("▶️ Pornește")
                    mgr_stop = gr.Button("⏹️ Oprește")
                    mgr_cancel = gr.Button("✖ Anulează acțiunea")
                    mgr_refresh = gr.Button("🔄 Reîmprospătează")
                mgr_msg = gr.Markdown()
                mgr_bar = gr.HTML()
                mgr_log = gr.Textbox(label="Jurnal", lines=10, max_lines=20, autoscroll=True, interactive=False)
                mgr_timer = gr.Timer(1.0)
                mgr_in = [mgr_pick, mgr_model, mgr_purge, mgr_variant]
                for btn, act in [(mgr_inst, "install"), (mgr_upd, "update"), (mgr_uninst, "uninstall"), (mgr_start, "start"),
                                 (mgr_stop, "stop"), (mgr_cancel, "cancel")]:
                    btn.click(lambda k, m, p, v, act=act: _servers.mgr_action(act, k, m, p, v), mgr_in, mgr_msg).then(
                        _servers.mgr_refresh_all, mgr_pick, [mgr_pick, mgr_df]).then(hf_apps.scan_servers, None, scan_df)
                mgr_refresh.click(_servers.mgr_refresh_all, mgr_pick, [mgr_pick, mgr_df]).then(
                    lambda: gr.update(choices=_servers.mgr_model_choices()), None, mgr_model).then(hf_apps.scan_servers, None, scan_df)
                mgr_seen, mgr_ticks = gr.State(-1), gr.State(0)
                mgr_timer.tick(_servers.mgr_poll, [mgr_pick, mgr_seen, mgr_ticks],
                               [mgr_bar, mgr_log, mgr_pick, mgr_df, mgr_seen, mgr_ticks])
                scan_timer = gr.Timer(5.0)
                scan_timer.tick(hf_apps.scan_servers, None, scan_df)
                scan_btn.click(hf_apps.scan_servers, None, scan_df)
                srv_preset.change(_servers.preset_url, srv_preset, srv_url)
                srv_models_btn.click(_servers.server_list_models, srv_url, [srv_model, srv_msg])
                srv_connect.click(_servers.server_connect, [srv_url, srv_model, srv_key], [srv_msg] + vis)

            with gr.Tab("⏱️ Benchmark", id="benchmark"):
                gr.Markdown("Rulează un prompt fix pe modelul încărcat (greedy) și compară viteza între modele / setări.")
                b_prompt = gr.Textbox(label="Prompt", value=_tools.BENCH_PROMPT)
                with gr.Row():
                    b_tokens = gr.Slider(32, 1024, value=256, step=32, label="Tokeni generați")
                    b_runs = gr.Slider(1, 5, value=2, step=1, label="Rulări")
                b_models = gr.Dropdown(_local.local_choices(), multiselect=True,
                                       label="Compară mai multe modele (se încarcă pe rând, cu setările din 🧪 Testare)")
                with gr.Row():
                    b_cmp = gr.Button("📊 Compară modelele bifate", variant="primary")
                    b_btn = gr.Button("⏱️ Doar modelul încărcat acum")
                b_msg = gr.Markdown()
                _rows = _tools.bench_load()
                b_chart = gr.BarPlot(_tools.bench_chart(_rows), x="model", y="viteza", y_title="tok/s", y_lim=_tools.chart_ylim(_rows), title="Viteză (ultimul rezultat per model)",
                                     height=280)
                b_df = gr.Dataframe(value=_rows, headers=_tools.BENCH_HEADERS, interactive=False, wrap=False, max_height=360)
                with gr.Row():
                    b_exp = gr.Button("Exportă CSV")
                    b_clear = gr.Button("🗑️ Șterge istoricul", variant="stop")
                    b_file = gr.File(label="CSV")
                b_btn.click(_tools.run_benchmark, [b_prompt, b_tokens, b_runs], [b_df, b_chart, b_msg])
                b_cmp.click(_tools.run_compare, [b_models, b_prompt, b_tokens, b_runs, engine, ngl, nctx, threads, numa],
                            [b_df, b_chart, b_msg])
                b_models.focus(lambda v: gr.update(choices=_local.local_choices(), value=v), b_models, b_models)
                b_exp.click(_tools.export_bench, None, b_file)
                b_clear.click(_tools.bench_clear, None, [b_df, b_chart, b_msg])

                gr.Markdown("### 🎯 Test de calitate\n"
                            f"{len(_quality.QUESTIONS)} întrebări cu răspuns cunoscut (matematică, logică, cunoștințe, română, "
                            "respectarea instrucțiunilor, cod), notate automat. Codul generat rulează într-un proces "
                            "separat, cu timp și memorie limitate. Folosește modelele bifate mai sus sau modelul încărcat.")
                with gr.Row():
                    q_cmp = gr.Button("🎯 Notează modelele bifate", variant="primary")
                    q_cur = gr.Button("🎯 Doar modelul încărcat acum")
                    q_clear = gr.Button("🗑️ Șterge scorurile", variant="stop")
                q_msg = gr.Markdown()
                q_df = gr.Dataframe(value=_quality.quality_rows(), headers=_quality.HEADERS, interactive=False,
                                    wrap=False, max_height=320, label="Scoruri")
                with gr.Accordion("Răspunsurile ultimului model", open=False):
                    q_det = gr.Dataframe(headers=["categorie", "întrebare", "răspuns", "corect"], interactive=False,
                                         wrap=True, max_height=420)
                q_cur.click(_quality.ui_quality_current, None, [q_df, q_det, q_msg])
                q_cmp.click(_quality.ui_quality_compare, [b_models, engine, ngl, nctx, threads, numa], [q_df, q_det, q_msg])
                q_clear.click(_quality.quality_clear, None, [q_df, q_det, q_msg])

            # --- Sistem
            with gr.Tab("🖥️ Sistem", id="sistem"):
                sys_md = gr.Markdown()
                gr.Button("Reîmprospătează").click(_tools.system_info, None, sys_md)

        dl_btn.click(_downloads.start_download, [repo, gguf_pick, dl_dest], dl_msg)
        dl_dest.focus(lambda v: gr.update(choices=dest_choices(), value=v), dl_dest, dl_dest)
        dl_stop.click(_downloads.stop_download, None, dl_msg)
        dl_resume.click(_downloads.resume_download, None, dl_msg)
        dl_clearq.click(_downloads.clear_queue, None, dl_msg)
        hdd_test.click(_hdd.hdd_to_testare, hdd_pick, [hdd_act, local_pick, task_pick]).then(
            lambda: gr.Tabs(selected="testare"), None, tabs)

        # --- butoane care duc modelul direct în alt tab
        def to_testare(v):
            if not v:
                raise gr.Error("Alege întâi un model.", print_exception=False)
            return (gr.update(choices=_local.local_choices(), value=v), _engine.on_pick_local(v),
                    gr.Tabs(selected="testare"), "")

        chain_load(act_test.click(to_testare, act_pick, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))
        dl_timer.tick(lambda: gr.update(visible=_downloads.DL["status"] == "done" and bool(_downloads.last_download_value())),
                      None, dl_test, show_progress="hidden")
        dl_pending = gr.State(None)
        chain_load(dl_test.click(_downloads.last_download_value, None, dl_pending).then(
            to_testare, dl_pending, [local_pick, task_pick, tabs, act_msg]).success(lambda: None, None, None))

        def to_bench(v, cur):
            if not v:
                return gr.update(), gr.update(), "Alege întâi un model."
            cur = list(cur or [])
            return (gr.update(choices=_local.local_choices(), value=cur + [v] if v not in cur else cur),
                    gr.Tabs(selected="benchmark"), "")
        act_bench.click(to_bench, [act_pick, b_models], [b_models, tabs, act_msg])

        def to_compare(v, a, b):
            if not v:
                return gr.update(), gr.update(), gr.update(), "Alege întâi un model."
            if not str(v).lower().endswith(".gguf"):
                return gr.update(), gr.update(), gr.update(), "⚠️ Comparația merge doar cu modele GGUF (llama.cpp)."
            ch = _compare.cmp_choices()
            if not a or a == v:
                return gr.update(choices=ch, value=v), gr.update(choices=ch), gr.Tabs(selected="compara"), ""
            return gr.update(choices=ch), gr.update(choices=ch, value=v), gr.Tabs(selected="compara"), ""
        act_cmp.click(to_compare, [act_pick, cmp_a, cmp_b], [cmp_a, cmp_b, tabs, act_msg])
        hdd_ssd.click(_hdd.hdd_copy_ssd, hdd_pick, [hdd_act, local_pick]).then(_hdd.ssd_cache_info, None, ssd_md).then(
            _engine.on_pick_local, local_pick, task_pick)
        ssd_clear.click(_hdd.ssd_cache_clear, None, [hdd_act, local_pick]).then(_hdd.ssd_cache_info, None, ssd_md)
        hdd_del.click(_hdd.hdd_delete, [hdd_pick, hdd_path], [hdd_act, hdd_df, hdd_pick, hdd_msg, local_pick, mgr_model])
        lib_add_btn.click(_hdd.lib_add, hdd_path, [hdd_act, lib_md, hdd_drive, local_pick])
        lib_rm_btn.click(_hdd.lib_remove, hdd_path, [hdd_act, lib_md, hdd_drive, local_pick])
        dl_seen = gr.State(0)
        dl_timer.tick(_downloads.download_progress, dl_seen, [dl_bar, local_pick, dl_seen])
        local_pick.change(_local.local_table, None, [local_df, local_info])
        refresh_local.click(lambda: gr.update(choices=_local.local_choices()), None, act_pick)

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
        for i, comp in enumerate([act_msg, load_msg, dl_msg, send_msg, del_msg, hdd_act, cmp_msg, srv_msg, mgr_msg, b_msg, q_msg]):
            comp.change(_prefs.toast(i), comp, None, show_progress="hidden")

        demo.load(_account.try_saved_token, None, login_status)
        demo.load(_local.local_table, None, [local_df, local_info])
        demo.load(_tools.system_info, None, sys_md)
        demo.load(hf_apps.scan_servers, None, scan_df)
    return demo
