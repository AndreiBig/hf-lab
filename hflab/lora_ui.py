"""Tabul „Antrenare”: LoRA pe un model Transformers local, cu date din Dialog AI sau fișiere proprii."""
import gradio as gr

import hflab.lora as L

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


def build():
    gr.HTML('<div id="trainHead"><small>HF LAB &nbsp; / &nbsp; ANTRENARE</small><h1>Antrenare LoRA</h1>'
            '<p>Învață un model local din discuțiile bune (Dialog AI) sau din exemplele tale.</p></div>')
    with gr.Row(elem_id="trainStudio", equal_height=False):
        with gr.Column(scale=4, min_width=300, elem_id="trainSetup"):
            gr.Markdown(HELP)
            bases = L.base_choices()
            base = gr.Dropdown(bases, value=bases[0][1] if bases else None, label="Model de bază (Transformers)",
                               info="Doar modele cu fișiere .safetensors și șablon de chat (nu GGUF).")
            data = gr.Dropdown(L.data_choices(), multiselect=True, label="Date de antrenare",
                               value=[v for _, v in L.data_choices() if v.endswith("toate.jsonl")])
            data_info = gr.Markdown()
            with gr.Accordion("Importă exemple proprii", open=False):
                gr.Markdown("JSONL cu `messages` (ca în Dialog AI), JSONL cu `instruction`/`output`, "
                            "sau TXT/CSV cu un exemplu pe rând: `întrebare<TAB>răspuns`.")
                up = gr.File(file_types=[".jsonl", ".json", ".txt", ".csv", ".tsv"], label="Fișier")
                up_btn = gr.Button("Importă", size="sm")
                up_msg = gr.Markdown()
            name = gr.Textbox(label="Numele modelului nou", placeholder="ex. recenzent-cod")
            preset = gr.Radio(list(L.PRESETS), value="Normal", label="Cât de mult să se schimbe")
            with gr.Accordion("Avansat", open=False):
                with gr.Row():
                    epochs = gr.Slider(1, 10, value=3, step=1, label="Epoci (de câte ori vede datele)")
                    max_len = gr.Slider(256, 4096, value=1024, step=128, label="Lungime maximă (tokeni)")
                with gr.Row():
                    batch = gr.Slider(1, 8, value=1, step=1, label="Exemple pe pas")
                    accum = gr.Slider(1, 16, value=4, step=1, label="Pași adunați (gradient accumulation)")
            mem = gr.Markdown(elem_id="trainMem")
            free_ollama = gr.Checkbox(True, label="Eliberează modelele din Ollama înainte (memorie pe placă)")
            with gr.Row():
                go = gr.Button("🚀 Pornește antrenarea", variant="primary")
                halt = gr.Button("⏹ Oprește", variant="stop")
        with gr.Column(scale=6, min_width=340, elem_id="trainDesk"):
            with gr.Row():
                jobs = gr.Dropdown(L.job_choices(), label="Antrenări", scale=4)
                refresh = gr.Button("↻", size="sm", min_width=40, scale=0)
            state_md = gr.Markdown("Nicio antrenare încă.", elem_id="trainStatus")
            plot = gr.LinePlot(x="pas", y="pierdere", color="set", title="Pierderea (mai mică = mai bine)",
                               height=280, x_title="pas", y_title="pierdere")
            gr.Markdown("**Rezultatul.** „Topește” face un model Transformers complet în `models/`. "
                        "„GGUF” îl face și fișier pentru llama.cpp (la prima folosire descarcă scripturile de "
                        "conversie llama.cpp, ~40 MB).")
            with gr.Row():
                merge_btn = gr.Button("🧩 Topește în model", size="sm")
                quant = gr.Dropdown(["q8_0", "f16", "bf16"], value="q8_0", label="Format GGUF", scale=0,
                                    min_width=110)
                gguf_btn = gr.Button("📦 Fă GGUF", size="sm")
                del_btn = gr.Button("🗑️ Șterge antrenarea", size="sm")
            out_md = gr.Markdown()
            timer = gr.Timer(2, active=False)

    data.change(L.preview, data, data_info)
    for c in (base, max_len, batch):
        c.change(L.estimate, [base, max_len, batch], mem, show_progress="hidden")
    preset.change(lambda p: L.PRESETS[p][2], preset, epochs)

    def do_import(f):
        msg = L.import_file(f)
        ch = L.data_choices()
        return msg, gr.update(choices=ch)
    up_btn.click(do_import, up, [up_msg, data])

    go.click(L.start, [base, data, name, preset, epochs, max_len, batch, accum, free_ollama], [out_md, jobs]).success(
        lambda: gr.Timer(active=True), None, timer)
    halt.click(L.stop, None, out_md)

    def tick(job):
        md, df = L.status(job)
        return md, df, gr.Timer(active=L.running())
    timer.tick(tick, jobs, [state_md, plot, timer], show_progress="hidden")
    jobs.change(lambda j: L.status(j), jobs, [state_md, plot], show_progress="hidden")
    refresh.click(lambda j: gr.update(choices=L.job_choices(), value=j), jobs, jobs)
    merge_btn.click(L.merge, jobs, out_md).then(lambda j: L.status(j), jobs, [state_md, plot])
    gguf_btn.click(L.to_gguf, [jobs, quant], out_md).then(lambda j: L.status(j), jobs, [state_md, plot])
    del_btn.click(L.delete_job, jobs, [out_md, jobs])

    def on_open(b, d, j):
        bc, dc = L.base_choices(), L.data_choices()
        bv = {v for _, v in bc}
        dv = [x for x in (d or []) if x in {v for _, v in dc}]
        b = b if b in bv else (bc[0][1] if bc else None)
        md, df = L.status(j)
        return (gr.update(choices=bc, value=b), gr.update(choices=dc, value=dv), L.preview(dv),
                L.estimate(b, 1024, 1), gr.update(choices=L.job_choices(), value=j), md, df,
                gr.Timer(active=L.running()))
    return on_open, [base, data, jobs], [base, data, data_info, mem, jobs, state_md, plot, timer]
