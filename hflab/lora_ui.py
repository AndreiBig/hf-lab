"""Tabul „Antrenare”: LoRA pe un model Transformers local, cu date din Dialog AI sau fișiere proprii."""
import gradio as gr
from .visuals import banner

import hflab.corrections as X
import hflab.lora as L
from hflab import night

ICON_JS = """
() => {
  const svg = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" '
    + 'stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5"/><path d="M4 19h16"/>'
    + '<path d="M7 15l4-4 3 3 5-6"/><path d="M16 8h3v3"/></svg>';
  const put = () => document.querySelectorAll('#sections [role=tablist] [role=tab]').forEach(el => {
    if (el.textContent.trim() === 'Antrenare' && !el.querySelector('.navGlyph'))
      el.insertAdjacentHTML('afterbegin', '<span class="navGlyph" aria-hidden="true">' + svg + '</span>');
  });
  put(); setTimeout(put, 800); setTimeout(put, 2500);
}
"""

HELP = """**Cum funcționează.** LoRA antrenează un strat mic (sub 2% din model) peste un model Transformers din
`models/`. Modelul de bază rămâne neschimbat; la final „topești” stratul în el și obții un model nou, pe care îl
poți transforma și în GGUF pentru llama.cpp. Datele: replicile cu 👍 din Dialog AI sau fișierele tale.
Pe placa de 8 GB merg modele de ~0.5–1.5B; pe P5000 (16 GB, fp32) până la ~2–3B."""


def build(training_selection):
    gr.HTML(banner("train", "ANTRENARE", "Antrenare LoRA",
                   "Adaptează un model local folosind replici din Dialog AI sau exemple proprii."))
    with gr.Row(elem_id="trainStudio", equal_height=False):
        with gr.Column(scale=4, min_width=300, elem_id="trainSetup"):
            gr.HTML('<h3>Model și date</h3>')
            with gr.Accordion("Cum funcționează LoRA", open=False):
                gr.Markdown(HELP)
            bases = L.base_choices()
            base = gr.Dropdown(bases, value=L.default_base(bases), label="Model de bază (Transformers)",
                               info="Doar modele cu fișiere .safetensors și șablon de chat (nu GGUF).")
            rec, rec_best = L.recommend_choices()
            with gr.Accordion("Descarcă un model de bază recomandat", open=not bases):
                rec_pick = gr.Dropdown(rec, value=rec_best, label="Model recomandat pentru placa ta",
                                       info="Modele Instruct mici, cu licență deschisă (Apache 2.0), bune de antrenat.")
                rec_btn = gr.Button("⬇️ Descarcă", size="sm")
                rec_html = gr.HTML()
                rec_seq = gr.State(0)
                rec_timer = gr.Timer(1, active=False)
            data = gr.Dropdown(L.data_choices(), multiselect=True, label="Date de antrenare",
                               value=[v for _, v in L.data_choices() if v.endswith("toate.jsonl")])
            data_info = gr.Markdown()
            with gr.Accordion("Importă exemple proprii", open=False):
                gr.Markdown("JSONL cu `messages` (ca în Dialog AI), JSONL cu `instruction`/`output`, "
                            "sau TXT/CSV cu un exemplu pe rând: `întrebare<TAB>răspuns`.")
                up = gr.File(file_types=[".jsonl", ".json", ".txt", ".csv", ".tsv"], label="Fișier")
                up_btn = gr.Button("Importă", size="sm")
                up_msg = gr.Markdown()
            with gr.Accordion("Corecturi din chat", open=False):
                fix_md = gr.Markdown(X.summary())
                fix_pick = gr.CheckboxGroup(X.choices(), label="Corecturi salvate")
                fix_del = gr.Button("Scoate bifatele", size="sm")
            name = gr.Textbox(label="Numele modelului nou", placeholder="ex. recenzent-cod")
            eng_ch, eng_val, eng_why = L.engine_choices()
            engine = gr.Radio(eng_ch, value=eng_val, label="Motor de antrenare", info=f"Unsloth: {eng_why}.")
            with gr.Accordion("Unsloth: instalare", open=False):
                gr.Markdown("Unsloth antrenează mai repede și, pe 4 biți, încape un model mult mai mare pe aceeași "
                            "placă (pe 8 GB: până la ~7B). Se instalează într-un mediu Python separat "
                            "(câțiva GB), fără să atingă restul aplicației.")
                un_md = gr.Markdown(L.unsloth_status())
                with gr.Row():
                    un_inst = gr.Button("⬇️ Instalează Unsloth", size="sm")
                    un_del = gr.Button("🗑️ Dezinstalează", size="sm")
                un_timer = gr.Timer(3, active=False)
            preset = gr.Radio(list(L.PRESETS), value="Normal", label="Cât de mult să se schimbe")
            with gr.Accordion("Avansat", open=False):
                with gr.Row():
                    epochs = gr.Slider(1, 10, value=3, step=1, label="Epoci (de câte ori vede datele)")
                    max_len = gr.Slider(256, 4096, value=1024, step=128, label="Lungime maximă (tokeni)")
                with gr.Row():
                    batch = gr.Slider(1, 8, value=1, step=1, label="Exemple pe pas")
                    accum = gr.Slider(1, 16, value=4, step=1, label="Pași adunați (gradient accumulation)")
            mem = gr.Markdown(elem_id="trainMem")
            general = gr.Checkbox(True, label="Păstrează comportamentul normal (adaugă exemple obișnuite)",
                                  info="Modelul de bază răspunde întâi la ~20 de întrebări obișnuite; răspunsurile lui "
                                       "intră în antrenare, ca să nu repete peste tot ce învață.")
            free_ollama = gr.Checkbox(True, label="Eliberează modelele din Ollama înainte (memorie pe placă)")
            with gr.Row():
                go = gr.Button("🚀 Pornește antrenarea", variant="primary")
                later = gr.Button("Pune în coada de noapte")
                halt = gr.Button("⏹ Oprește", variant="stop")
        with gr.Column(scale=6, min_width=340, elem_id="trainDesk"):
            gr.HTML('<h3>Progres și rezultate</h3>')
            with gr.Row():
                jobs = gr.Dropdown(L.job_choices(), label="Antrenări", scale=4, elem_id="trainingJob")
                refresh = gr.Button("Actualizează", size="sm", min_width=105, scale=0)
            state_md = gr.Markdown("Nicio antrenare încă.", elem_id="trainStatus")
            plot = gr.LinePlot(visible=False, x="pas", y="pierdere", color="set", title="Pierderea (mai mică = mai bine)",
                               height=280, x_title="pas", y_title="pierdere")
            gr.Markdown("**Exportul modelului.** După antrenare, „Topește în model” creează un model Transformers complet în `models/`. "
                        "„GGUF” îl face și fișier pentru llama.cpp (la prima folosire descarcă scripturile de "
                        "conversie llama.cpp, ~40 MB).")
            with gr.Row():
                merge_btn = gr.Button("🧩 Topește în model", size="sm")
                quant = gr.Dropdown(["q8_0", "f16", "bf16"], value="q8_0", label="Format GGUF", scale=0,
                                    min_width=110)
                gguf_btn = gr.Button("📦 Fă GGUF", size="sm")
                ollama_btn = gr.Button("🦙 Trimite în Ollama", size="sm")
                del_btn = gr.Button("🗑️ Șterge antrenarea", size="sm", elem_id="deleteTraining")
            out_md = gr.Markdown()
            with gr.Accordion("Înainte / după: aceleași întrebări, model original vs. antrenat", open=False):
                cmp_q = gr.Textbox(lines=5, label="Întrebări (câte una pe rând)",
                                   info="Pune și întrebări care nu au legătură cu antrenarea: acolo răspunsul nu "
                                        "ar trebui să se schimbe.")
                cmp_btn = gr.Button("⚖️ Compară", size="sm")
                cmp_df = gr.Dataframe(headers=["întrebare", "înainte", "după"], datatype=["str", "str", "str"],
                                      column_count=(3, "fixed"), interactive=False, wrap=True)
            timer = gr.Timer(2, active=False)

    data.change(L.preview, data, data_info)
    for c in (base, max_len, batch, engine):
        c.change(L.estimate, [base, max_len, batch, engine], mem, show_progress="hidden")

    def un_refresh():
        ch, val, why = L.engine_choices()
        busy = bool(L.INSTALL["proc"] and L.INSTALL["proc"].poll() is None)
        return L.unsloth_status(), gr.update(choices=ch, info=f"Unsloth: {why}."), gr.Timer(active=busy)
    un_inst.click(L.unsloth_install, None, un_md).then(lambda: gr.Timer(active=True), None, un_timer)
    un_timer.tick(un_refresh, None, [un_md, engine, un_timer], show_progress="hidden")
    un_del.click(L.unsloth_uninstall, None, un_md).success(un_refresh, None, [un_md, engine, un_timer]).success(
        lambda: "peft", None, engine)
    preset.change(lambda p: L.PRESETS[p][2], preset, epochs)

    def do_import(f):
        msg = L.import_file(f)
        ch = L.data_choices()
        return msg, gr.update(choices=ch)
    up_btn.click(do_import, up, [up_msg, data])
    fix_del.click(X.remove, [fix_pick, gr.State({})], [fix_pick, fix_md])

    go.click(L.start, [base, data, name, preset, epochs, max_len, batch, accum, free_ollama, general, engine],
             [out_md, jobs]).success(
        lambda: gr.Timer(active=True), None, timer)
    later.click(night.add_train, [base, data, name, preset, epochs, max_len, batch, accum, free_ollama, general, engine], out_md)
    halt.click(L.stop, None, out_md)

    def show_status(job):
        md, df = L.status(job)
        if df.empty:
            return md, gr.update(visible=False)
        return md, gr.update(visible=True, value=df)

    def tick(job):
        md, df = show_status(job)
        return md, df, gr.Timer(active=L.running())
    timer.tick(tick, jobs, [state_md, plot, timer], show_progress="hidden")
    jobs.change(show_status, jobs, [state_md, plot], show_progress="hidden")
    refresh.click(lambda j: gr.update(choices=L.job_choices(), value=j), jobs, jobs)
    merge_btn.click(L.merge, jobs, out_md).then(show_status, jobs, [state_md, plot])
    gguf_btn.click(L.to_gguf, [jobs, quant], out_md).then(show_status, jobs, [state_md, plot])
    del_btn.click(L.delete_job, jobs, [out_md, jobs])
    ollama_btn.click(L.to_ollama, [jobs, quant], out_md).then(show_status, jobs, [state_md, plot])
    jobs.change(L.default_prompts, jobs, cmp_q, show_progress="hidden")
    cmp_btn.click(L.compare, [jobs, cmp_q], cmp_df)
    rec_btn.click(L.download_base, rec_pick, rec_html).success(lambda: gr.Timer(active=True), None, rec_timer)
    rec_timer.tick(L.download_state, rec_seq, [rec_html, base, rec_seq, rec_timer], show_progress="hidden")

    def on_open(b, d, j, eng, pending, length, batch_size):
        bc, dc = L.base_choices(), L.data_choices()
        bv = {v for _, v in bc}
        dv = [x for x in (d or []) if x in {v for _, v in dc}]
        if pending in {v for _, v in dc}:  # venit din Dialog AI: „Antrenează din replicile bune”
            dv = [pending]
        b = b if b in bv else L.default_base(bc)
        md, df = show_status(j)
        ch, val, why = L.engine_choices()
        eng = eng if eng == "peft" or L.unsloth_python() else val
        return (gr.update(choices=bc, value=b), gr.update(choices=dc, value=dv), L.preview(dv),
                L.estimate(b, length, batch_size, eng), gr.update(choices=L.job_choices(), value=j), md, df,
                gr.Timer(active=L.running()), gr.update(choices=ch, value=eng, info=f"Unsloth: {why}."),
                L.unsloth_status(), X.summary(), gr.update(choices=X.choices(), value=[]), None)
    return on_open, [base, data, jobs, engine, training_selection, max_len, batch], [base, data, data_info, mem, jobs, state_md, plot, timer, engine,
                                                 un_md, fix_md, fix_pick, training_selection]
