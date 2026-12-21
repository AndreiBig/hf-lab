"""Biblioteca vizuală și selecția surselor pentru conversație."""
from html import escape
from pathlib import Path

BOOK = (Path(__file__).parent / "web" / "book.svg").read_text()
COLORS = {"pdf": "#ff8c9f", "docx": "#77bfff", "txt": "#67f6d5", "md": "#ba9aff",
          "csv": "#ffca71", "json": "#ffa477", "py": "#a5e07d", "html": "#f78dde"}


def _card(row, selected):
    name, pages, chunks, size, added = row
    ext = Path(name).suffix[1:].lower()
    color = COLORS.get(ext, "var(--a)")
    attr = escape(name)
    page_count = f"{pages} pag. · " if pages != "—" else ""
    return f'''<button type="button" class="docCard" style="--beam:{color}" data-source="{attr}"
        aria-pressed="{str(name == selected).lower()}" title="{attr}">
      <svg viewBox="0 0 70 76" fill="none" stroke="currentColor" stroke-linejoin="round" aria-hidden="true">
        <ellipse cx="35" cy="67" rx="28" ry="6" opacity=".42"/>
        <ellipse cx="35" cy="67" rx="19" ry="3" fill="currentColor" fill-opacity=".26"/>
        <g class="docFloat"><path d="M12 17 42 10 54 19V53L12 62Z" opacity=".5"/>
        <path d="M19 11 47 5 59 14V48L19 57Z" fill="currentColor" fill-opacity=".14"/>
        <path d="M47 5V17L59 14M26 26 49 21M26 34 52 28M26 42 43 38" stroke-width="2"/></g>
      </svg>
      <span><small>{escape(ext.upper())} · {escape(str(size))}</small><strong>{attr}</strong>
      <em>{page_count}{int(chunks)} fragmente</em><em>{escape(str(added))}</em></span>
    </button>'''


def library(name, rows, selected=None):
    total = sum(row[2] for row in rows)
    heading = escape(name) if name else "Biblioteca AI"
    hint = ("Schimbarea sursei începe o conversație nouă." if rows else
            "Importă fișiere pentru a începe conversația." if name else
            "Creează o bază locală și întreabă AI-ul despre documentele tale.")
    hero = f'''<div class="docHero"><div><small>HF LAB &nbsp; / &nbsp; DOCUMENTE</small>
        <h1>{heading}</h1><p>{hint}</p><div class="docCounts">
        <span><b>{len(rows)}</b> documente</span><span><b>{total}</b> fragmente</span></div></div>{BOOK}</div>'''
    if not rows:
        steps = [('docCreate', 'Creează o bază', 'Alege un nume pentru colecție'),
                 ('docFiles', 'Importă documente', 'PDF, Word, text, CSV și altele'),
                 ('docQuestion', 'Întreabă asistentul', 'Primești răspunsuri cu surse')]
        return hero + '<div class="docSteps">' + ''.join(
            f'<button type="button" data-jump="{target}"><i>0{i}</i><span><strong>{title}</strong>'
            f'<em>{desc}</em></span></button>' for i, (target, title, desc) in enumerate(steps, 1)) + '</div>'
    cards = ''.join(_card(row, selected) for row in rows)
    return hero + f'''<div class="docBar"><button type="button" data-source="" aria-pressed="{str(not selected).lower()}">Toată baza</button>
        <input type="search" aria-label="Filtrează documentele după nume" placeholder="Caută după nume…"></div>
        <div class="docGrid">{cards}</div><p class="docNone" hidden>Niciun document cu acest nume.</p>'''


def scope_label(selected):
    return '<div class="scopeLabel">Caut în <strong>' + escape(selected or 'toată baza') + '</strong></div>'
