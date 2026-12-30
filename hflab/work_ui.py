"""Panourile din Teste: clasamentul pe întrebările tale, lucrul în lot și coada de noapte."""
import gradio as gr

from .polling import view_timer
from . import advice, batch, codetest, local as _local, night, ranking

PANEL = ["opsPanel", "opsArea", "benchPanel"]


def advice_panel():
    """Întoarce (cardurile, butoanele pe feluri); încărcarea în chat se leagă în ui.py."""
    with gr.Column(elem_classes=PANEL, elem_id="advicePanel"):
        gr.HTML("<h3>Ce model folosesc?</h3><p>Recomandări doar din testele făcute de tine pe acest calculator, pentru modelele instalate.</p>")
        cards = gr.HTML(advice.view)
        with gr.Row():
            buttons = {kind: gr.Button(f"Deschide în chat: {name}") for kind, name in
                       (("cod", "cod"), ("chat", "conversații"), ("viteza", "rapid"))}
    return cards, buttons


def code_panel(settings, queue):
    with gr.Column(elem_classes=PANEL, elem_id="codePanel"):
        gr.HTML("<h3>Teste de cod pe niveluri</h3><p>12 sarcini Python, de la N1 (ușor) la N6 (greu), verificate cu probe ascunse într-un "
                "mediu închis. Un model poate avea nevoie de la câteva minute la o oră, deci e potrivit pentru coada de noapte. "
                "Diferențele de o sarcină sau două pot fi întâmplătoare.</p>")
        models = gr.Dropdown(_local.local_choices(), multiselect=True, label="Modele (gol = modelul încărcat acum)")
        with gr.Row():
            go = gr.Button("Pornește testele de cod", variant="primary")
            halt = gr.Button("Oprește", variant="stop")
            later = gr.Button("Pune în coada de noapte")
        note = gr.Markdown()
        board = gr.HTML(codetest.card())
        with gr.Accordion("Istoric și sarcinile picate", open=False):
            history = gr.Dataframe(codetest.rows(), headers=codetest.HEADERS, interactive=False, max_height=320, label="Toate testele")
            tasks = gr.Dataframe(codetest.details(), headers=codetest.DETAILS, interactive=False, wrap=True, max_height=460,
                                 label="Ultimul model testat")
            wipe = gr.Button("Șterge rezultatele", variant="stop")
        out = [board, history, tasks, note]
        go.click(lambda m, *s: (yield from codetest.run(m, s)), [models, *settings], out, show_progress="hidden", **queue)
        halt.click(codetest.stop, None, note)
        later.click(night.add_code, [models, *settings], note)
        wipe.click(codetest.clear, gr.State({}), out)

    def refresh(m):
        found = _local.local_choices()
        have = {v for _, v in found}
        return gr.update(choices=found, value=[x for x in m or [] if x in have]), codetest.card(), codetest.rows(), codetest.details()
    return (refresh, [models], [models, board, history, tasks]), note


def ranking_panel(settings, queue):
    with gr.Column(elem_classes=PANEL, elem_id="rankPanel"):
        gr.HTML("<h3>Care model e cel mai bun pentru mine?</h3><p>Pui 10–20 de întrebări de-ale tale; fiecare model bifat răspunde "
                "la toate, apoi primești un clasament după calitate, viteză și memorie.</p>")
        q_df = gr.Dataframe(lambda: ranking.questions() or [["", ""]], headers=ranking.HEAD_Q, column_count=2, interactive=True, wrap=True,
                            max_height=300, label="Întrebările tale",
                            elem_id="myQuestions")
        gr.Markdown("În a doua coloană poți scrie ce trebuie să apară în răspuns: `72` sau `București, Dunăre` (amândouă) sau `da|corect` "
                    "(oricare). Unde e goală, răspunsul îl notează arbitrul.")
        with gr.Row():
            q_save = gr.Button("Salvează întrebările")
            q_chats = gr.Button("Adaugă din conversațiile mele")
        q_msg = gr.Markdown()
        with gr.Row():
            models = gr.Dropdown(_local.local_choices(), multiselect=True, label="Modele de comparat", scale=3)
            judge = gr.Dropdown([("fără arbitru", "")] + _local.local_choices(), value="", label="Arbitru (cel mai bun model al tău)", scale=2)
        with gr.Row():
            go = gr.Button("Fă clasamentul", variant="primary")
            halt = gr.Button("Oprește", variant="stop")
            later = gr.Button("Pune în coada de noapte")
        note = gr.Markdown(ranking.verdict())
        board = gr.Dataframe(ranking.table(), headers=ranking.HEAD_R, interactive=False, label="Clasament", max_height=320)
        with gr.Accordion("Răspunsurile, unul lângă altul (poți schimba notele)", open=False):
            replies = gr.Dataframe(ranking.answers(), headers=ranking.HEAD_A, column_count=5, interactive=True, wrap=True, max_height=460,
                                   static_columns=[0, 1, 2, 4], label="Răspunsuri")
            grades = gr.Button("Salvează notele mele")
        q_save.click(ranking.save_questions, q_df, [q_df, q_msg])
        q_chats.click(ranking.from_chats, q_df, [q_df, q_msg])
        # întrebările din tabel se salvează singure la pornire
        go.click(ranking.keep_questions, q_df, [q_df, q_msg]).then(
            lambda m, j, *s: (yield from ranking.run(m, j, s)), [models, judge, *settings], [board, replies, note], show_progress="hidden", **queue)
        later.click(ranking.keep_questions, q_df, [q_df, q_msg]).then(night.add_rank, [models, judge, *settings], q_msg)
        halt.click(lambda: (ranking.STOP.set(), "⏹ Se oprește după răspunsul curent.")[1], None, q_msg)
        grades.click(ranking.save_grades, replies, [board, replies, q_msg, note])

    def refresh(m, j):
        found = _local.local_choices()
        have = {v for _, v in found}
        return (gr.update(choices=found, value=[x for x in m or [] if x in have]),
                gr.update(choices=[("fără arbitru", "")] + found, value=j if j in have else ""),
                ranking.table(), ranking.answers(), ranking.verdict())
    return refresh, [models, judge], [models, judge, board, replies, note]


def batch_panel(settings, queue):
    first = next(iter(batch.READY))
    with gr.Column(elem_classes=PANEL, elem_id="batchPanel"):
        gr.HTML("<h3>Lucru în lot</h3><p>Modelul ia pe rând pozele sau documentele dintr-un folder și completează un tabel, pe care îl "
                "deschizi în Excel sau LibreOffice. Dacă oprești, aceeași lucrare continuă de unde a rămas.</p>")
        with gr.Row():
            folder = gr.Textbox(label="Folder", placeholder="/home/nume/Poze/nunta", scale=4)
            deep = gr.Checkbox(False, label="Și subfolderele", scale=1)
        found = gr.Markdown()
        ready = gr.Radio(list(batch.READY), value=first, label="Pornește de la un exemplu")
        what = gr.Textbox(batch.READY[first][0], label="Ce face cu fiecare fișier", lines=3)
        with gr.Row():
            cols = gr.Textbox(batch.READY[first][1], label="Coloanele tabelului (separate prin virgulă)", scale=3)
            model = gr.Dropdown([("modelul încărcat acum", "")] + _local.local_choices(), value="", label="Model", scale=3)
            again = gr.Checkbox(False, label="Ia totul de la capăt", scale=1)
        with gr.Row():
            go = gr.Button("Pornește", variant="primary")
            halt = gr.Button("Oprește", variant="stop")
            later = gr.Button("Pune în coada de noapte")
        note = gr.Markdown()
        sheet = gr.Dataframe(headers=["fișier", "stare"], interactive=False, wrap=True, max_height=460, label="Tabel (ultimele 200 de rânduri)")
        out = gr.File(label="Tabelul CSV", visible=False)
        with gr.Accordion("Tabele făcute până acum", open=False):
            old = gr.Dropdown(batch.results(), value=None, label="Tabel")
            old_file = gr.File(label="CSV")

        def run(*values):
            *head, a, b, c, d, e = values
            for table, path, text in batch.run(*head, (a, b, c, d, e)):
                yield table, gr.update(value=path, visible=bool(path)), text
        gr.on([folder.change, deep.change], batch.look, [folder, deep], found, show_progress="hidden", trigger_mode="always_last")
        ready.input(lambda name: batch.READY[name], ready, [what, cols], show_progress="hidden")
        inputs = [folder, deep, what, cols, model, again, *settings]
        go.click(run, inputs, [sheet, out, note], show_progress="hidden", **queue).then(
            lambda: gr.update(choices=batch.results()), None, old, show_progress="hidden")
        halt.click(lambda: (batch.STOP.set(), "⏹ Se oprește după fișierul curent.")[1], None, note)
        later.click(night.add_batch, inputs, note)
        old.input(lambda p: p if p in [v for _, v in batch.results()] else None, old, old_file)

    def refresh(m):
        choices = _local.local_choices()
        return (gr.update(choices=[("modelul încărcat acum", "")] + choices, value=m if m in {v for _, v in choices} else ""),
                gr.update(choices=batch.results()))
    return refresh, [model], [model, old]


def night_panel():
    with gr.Column(elem_classes=PANEL, elem_id="nightPanel"):
        gr.HTML("<h3>Coada de noapte</h3><p>Descărcări, teste, loturi și antrenări, una după alta. Dacă una nu reușește, celelalte merg mai "
                "departe, iar dimineața găsești raportul aici.</p>")
        state = gr.Markdown(night.view())
        jobs = gr.CheckboxGroup(night.choices(), label="Lucrări, în ordine", elem_id="nightJobs")
        with gr.Row():
            up = gr.Button("Mută la început")
            again = gr.Button("Pune din nou în așteptare")
            drop = gr.Button("Scoate din coadă")
        with gr.Row():
            hour = gr.Textbox("23:30", label="Pornește la ora", scale=1, min_width=140)
            plan = gr.Button("Programează", variant="primary")
            unplan = gr.Button("Fără oră")
            go = gr.Button("Pornește acum")
            halt = gr.Button("Oprește", variant="stop")
        said = gr.Markdown()
        report = gr.Dropdown(night.reports(), value=None, label="Rapoarte")
        text = gr.Markdown()
        seen = gr.State(None)

        def look(old, picked):
            new = night.choices()
            if new == old:
                return night.view(), gr.skip(), gr.skip(), new
            return night.view(), gr.update(choices=new, value=[i for i in picked or [] if i in {v for _, v in new}]), gr.update(
                choices=night.reports()), new
        frame = [seen, jobs], [state, jobs, report, seen]

        def bind(button, fn, inputs=None):
            button.click(fn, inputs, said, show_progress="hidden").then(look, *frame, show_progress="hidden")
        session = gr.State({})
        bind(up, lambda ids: night.change("up", ids, {}), jobs)
        bind(again, lambda ids: night.change("again", ids, {}), jobs)
        bind(drop, lambda ids, s: night.change("remove", ids, s), [jobs, session])
        bind(plan, night.schedule, hour)
        bind(unplan, lambda: night.schedule(""))
        bind(go, night.start)
        bind(halt, night.stop)
        report.change(night.read_report, report, text, show_progress="hidden")
        view_timer("teste", seconds=2, pane="nightPane").tick(look, *frame, show_progress="hidden")
    return look, *frame
