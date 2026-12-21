"""Tabul „Dialog AI”: două modele cu roluri vorbesc între ele (componente simple, stil în web/dialog.css)."""
import gradio as gr
from .visuals import banner

import hflab.dialog as D

ICON_JS = """
() => {
  const svg = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" '
    + 'stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h11v8H8l-4 3z"/><path d="M9 16v1h7l4 3V9h-3"/></svg>';
  const put = () => {
    document.querySelectorAll('#sections [role=tablist] [role=tab]').forEach(el => {
      if (el.textContent.trim() === 'Dialog AI' && !el.querySelector('.navGlyph'))
        el.insertAdjacentHTML('afterbegin', '<span class="navGlyph" aria-hidden="true">' + svg + '</span>');
    });
  };
  put(); setTimeout(put, 800); setTimeout(put, 2500);
}
"""


def build(training_selection):
    gr.HTML(banner("dialog", "CONVERSAȚIE", "Dialog AI",
                   "Alege două modele, atribuie-le roluri și intervino în discuție ca moderator."))
    state = gr.State(None)
    with gr.Row(elem_id="dialogStudio", equal_height=False):
        with gr.Column(scale=3, min_width=280, elem_id="dialogSetup"):
            gr.HTML('<h3>Roluri și modele</h3>')
            tpl = gr.Dropdown(list(D.TEMPLATES) + ["Personalizat"], value="Cod + recenzie", label="Șablon")
            choices = D.model_choices()
            va, vb, vj = D.default_pair(choices)
            with gr.Group(elem_classes=["dialogSide", "sideA"]):
                a_model = gr.Dropdown(choices, value=va, label="Model A")
                a_role = gr.Textbox(D.TEMPLATES["Cod + recenzie"][0][0], label="Rolul lui A")
                a_persona = gr.Textbox(D.TEMPLATES["Cod + recenzie"][0][1], label="Cum se poartă A", lines=2)
            with gr.Group(elem_classes=["dialogSide", "sideB"]):
                b_model = gr.Dropdown(choices, value=vb, label="Model B")
                b_role = gr.Textbox(D.TEMPLATES["Cod + recenzie"][1][0], label="Rolul lui B")
                b_persona = gr.Textbox(D.TEMPLATES["Cod + recenzie"][1][1], label="Cum se poartă B", lines=2)
            with gr.Row():
                prep = gr.Button("Pregătește modelele", variant="primary", min_width=150)
                unload = gr.Button("Oprește modelele", size="sm", min_width=110)
            prep_msg = gr.Markdown()
            subject = gr.Textbox(label="Subiect sau prima replică", lines=3,
                                 placeholder="ex. Scrieți împreună un script de backup pentru HDD-ul extern")
            goal = gr.Textbox(label="Scop comun (opțional)", placeholder="ex. la final, o variantă finală a scriptului")
            stop_goal = gr.Checkbox(True, label="Oprește discuția când modelele spun că scopul e atins")
            with gr.Row():
                turns = gr.Slider(2, 40, value=10, step=1, label="Replici")
                length = gr.Radio(list(D.LENGTHS), value="medie", label="Lungimea replicilor")
            with gr.Row():
                first = gr.Radio([("începe A", "A"), ("începe B", "B")], value="A", show_label=False)
                temp = gr.Slider(0, 1.5, value=0.7, step=0.05, label="Temperatură")
            web = gr.Radio([("🔒 Doar local", "local"), ("🌐 Pot căuta pe internet", "internet")], value="local",
                           label="Internet", elem_id="dialogWeb",
                           info="Cu internet, modelele pot cere singure o căutare (DuckDuckGo); întrebarea pleacă pe internet.")
            auto_sum = gr.Checkbox(True, label="La final, rezumat al discuției (de arbitru)")
            auto_learn = gr.Checkbox(True, label="La final, fiecare model își scrie în caiet ce a reținut")
            with gr.Row():
                start = gr.Button("▶ Start", variant="primary", min_width=90)
                cont = gr.Button("Continuă", min_width=90)
                stop = gr.Button("⏹ Oprește", variant="stop", min_width=90)
        with gr.Column(scale=7, min_width=350, elem_id="dialogDesk"):
            gr.HTML('<h3>Scena dialogului</h3>')
            status = gr.Markdown(elem_id="dialogStatus")
            chat = gr.Chatbot(height="clamp(320px, 52vh, 680px)", show_label=False, elem_id="dialogChat",
                              feedback_options=["Like", "Dislike"], buttons=["copy", "copy_all"],
                              group_consecutive_messages=False,
                              placeholder='<div class="studioWelcome"><strong>Alege două modele și un subiect</strong>'
                                          '<p>Apasă „Pregătește modelele”, apoi „Start”. Evaluează replicile. '
                                          'Cele apreciate devin date de antrenare.</p></div>')
            with gr.Row(elem_id="dialogModerate"):
                mod_in = gr.Textbox(placeholder="Intervino în discuție (moderator)… sau „caută: …” pentru o căutare pe internet", show_label=False, scale=5,
                                    container=False)
                mod_send = gr.Button("Trimite", min_width=90, scale=0)
            with gr.Row():
                learn_btn = gr.Button("📓 Actualizează caietele acum", size="sm")
                sum_btn = gr.Button("📝 Rezumat", size="sm")
                judge_pick = gr.Dropdown([c for c in choices if c[1].startswith("srv::")], value=vj, label="Arbitru",
                                         scale=2)
                judge_btn = gr.Button("⚖️ Notează automat", size="sm")
                exp_btn = gr.Button("Export Markdown", size="sm")
            exp_file = gr.File(visible=False, label="Fișier exportat")
            with gr.Accordion("Discuții salvate", open=False):
                with gr.Row():
                    saved = gr.Dropdown(D.dialog_choices(), label="Discuții", scale=4)
                    open_btn = gr.Button("Deschide", min_width=90, scale=0)
            with gr.Accordion("Caiete pe roluri", open=False):
                gr.Markdown("Ce a reținut fiecare rol. Rândurile bifate ajung la model la începutul discuției "
                            "următoare în acel rol, oricare ar fi modelul. Golește textul ca să ștergi un rând.")
                with gr.Row():
                    nb_role = gr.Dropdown(D.notes_roles(), label="Caiet", scale=3)
                    nb_save = gr.Button("Salvează caietul", min_width=130, scale=0)
                nb_df = gr.Dataframe(headers=["folosit", "ce a reținut", "când"], datatype=["bool", "str", "str"],
                                     column_count=(3, "fixed"), interactive=True, wrap=True, label="Caiet")
            with gr.Accordion("Date de antrenare", open=False):
                data_md = gr.Markdown()
                with gr.Row():
                    data_ref = gr.Button("Actualizează", size="sm")
                    to_train = gr.Button("🎓 Antrenează din replicile bune", size="sm", variant="primary")
                train_md = gr.Markdown()

    # --- șablon → roluri
    def apply_tpl(name):
        if name not in D.TEMPLATES:
            return (gr.update(),) * 4
        (ra, pa), (rb, pb) = D.TEMPLATES[name]
        return ra, pa, rb, pb
    tpl.input(apply_tpl, tpl, [a_role, a_persona, b_role, b_persona])
    for comp in (a_role, a_persona, b_role, b_persona):
        comp.input(lambda: "Personalizat", None, tpl, show_progress="hidden")

    prep.click(D.load_models, [a_model, b_model], prep_msg)
    unload.click(D.unload_models, None, prep_msg)

    # --- discuția
    def do_start(ra, pa, rb, pb, subj, gl, n, ln, fst, t, wb, sg, a, b):
        if not (subj or "").strip():
            raise gr.Error("Scrie subiectul discuției.", print_exception=False)
        D.check_selection(a, b)
        if not (ra or "").strip() or not (rb or "").strip() or ra.strip().lower() == rb.strip().lower():
            raise gr.Error("Dă celor două modele roluri diferite.", print_exception=False)
        cfg = {"A": {"role": ra.strip(), "persona": pa}, "B": {"role": rb.strip(), "persona": pb},
               "subject": subj.strip(), "goal": gl, "length": ln, "first": fst, "web": wb, "stop_on_goal": sg}
        d = D.new_dialog(cfg)
        for side in D.SIDES:
            if D.PART.get(side):
                d[side]["model"] = D.PART[side]["name"]
        yield from D.run(d, n, D.LENGTHS[ln][0], t)

    def do_cont(d, n, t, wb, a, b):
        if not d:
            raise gr.Error("Pornește întâi o discuție.", print_exception=False)
        D.check_selection(a, b)
        d["web"] = wb  # se poate schimba între runde
        yield from D.run(d, n, D.LENGTHS.get(d.get("length"), D.LENGTHS["medie"])[0], t)

    def maybe_learn(d, on, cur):
        if not on or not d or not any(x["who"] in D.SIDES for x in d["turns"]) or "❌" in (cur or ""):
            return gr.skip()
        return (cur or "") + "  \n" + D.learn(d)

    def maybe_sum(d, on, judge, cur):
        if not on or not d or sum(x["who"] in D.SIDES for x in d["turns"]) < 2 or "❌" in (cur or ""):
            return gr.skip(), gr.skip(), gr.skip()
        try:
            chat_v, msg, d = D.summarize(d, judge)
        except gr.Error:
            return gr.skip(), gr.skip(), gr.skip()
        return chat_v, (cur or "") + "  \n" + msg, d

    run_out = [chat, status, state]
    after = dict(fn=lambda: (gr.update(choices=D.dialog_choices()), gr.update(choices=D.notes_roles())),
                 inputs=None, outputs=[saved, nb_role])
    start.click(do_start, [a_role, a_persona, b_role, b_persona, subject, goal, turns, length, first, temp, web, stop_goal, a_model, b_model],
                run_out).then(maybe_learn, [state, auto_learn, status], status).then(
        maybe_sum, [state, auto_sum, judge_pick, status], [chat, status, state]).then(**after)
    cont.click(do_cont, [state, turns, temp, web, a_model, b_model], run_out).then(
        maybe_learn, [state, auto_learn, status], status).then(
        maybe_sum, [state, auto_sum, judge_pick, status], [chat, status, state]).then(**after)
    sum_btn.click(D.summarize, [state, judge_pick], [chat, status, state])
    stop.click(D.request_stop, None, status, queue=False)
    gr.on([mod_send.click, mod_in.submit], D.moderate, [state, mod_in, web], [chat, mod_in, state])

    def on_like(d, evt: gr.LikeData):
        idx = evt.index if isinstance(evt.index, int) else (evt.index or [None])[0]
        return D.rate(d, idx, bool(evt.liked))
    chat.like(on_like, state, [state, status])
    learn_btn.click(D.learn, state, status).then(**after)
    judge_btn.click(D.judge, [state, judge_pick], [state, status])
    exp_btn.click(lambda d: gr.update(value=D.export_md(d), visible=True), state, exp_file)

    def do_open(did):
        if not did:
            raise gr.Error("Alege o discuție salvată.", print_exception=False)
        d = D.load_dialog(did)
        if not d:
            raise gr.Error("Discuția nu mai există.", print_exception=False)
        return (D.to_chat(d), f"📂 {d['A']['role']} / {d['B']['role']} · {len(d['turns'])} replici", d,
                d["A"]["role"], d["A"].get("persona", ""), d["B"]["role"], d["B"].get("persona", ""),
                d.get("subject", ""), d.get("goal", ""), d.get("web", "local"))
    open_btn.click(do_open, saved, [chat, status, state, a_role, a_persona, b_role, b_persona, subject, goal, web])

    # --- caiete și date
    nb_role.change(D.notes_table, nb_role, nb_df)
    nb_save.click(lambda k, rows: (D.notes_save_table(k, rows), D.notes_table(k))[1], [nb_role, nb_df], nb_df)
    data_ref.click(D.dataset_info, None, data_md)

    def prepare_training():
        import hflab.lora as L
        if not D.dataset_write():
            raise gr.Error("Nu ai încă replici cu 👍: notează replicile bune (sau „⚖️ Notează automat”).",
                           print_exception=False)
        path, rep = L.clean_data([str(D.DATA_DIR / "toate.jsonl")])
        if not L.count(path):
            raise gr.Error("După curățare nu a rămas niciun exemplu.", print_exception=False)
        return D.dataset_info(), rep + " · le-am ales în tabul **Antrenare**.", path
    to_train.click(prepare_training, None, [data_md, train_md, training_selection]).success(
        None, js="() => document.querySelector('[data-tab-id=antrenare]')?.click()")

    def on_open(a, b, j, sv, nb):
        """La deschiderea tabului: liste proaspete (modele pornite, discuții, caiete) și datele de antrenare."""
        ch = D.model_choices()
        vals = {v for _, v in ch}
        da, db, dj = D.default_pair(ch)
        return (gr.update(choices=ch, value=a if a in vals else da), gr.update(choices=ch, value=b if b in vals else db),
                gr.update(choices=[c for c in ch if c[1].startswith("srv::")], value=j if j in vals else dj),
                gr.update(choices=D.dialog_choices(), value=sv), gr.update(choices=D.notes_roles(), value=nb),
                D.dataset_info())
    return on_open, [a_model, b_model, judge_pick, saved, nb_role], [a_model, b_model, judge_pick, saved, nb_role, data_md]
