"""Panoul comparativ pentru ultimele rezultate și măsurarea în curs."""
from html import escape
from math import isfinite


def _number(value):
    try:
        n = float(value)
        return n if isfinite(n) and n >= 0 else None
    except (ValueError, TypeError):
        return None


def board(rows, live=None):
    latest = {}
    for row in rows:
        latest[str(row[1])] = (_number(row[8]), _number(row[7]))
    saved = len(latest)
    historical = max((speed for speed, _ in latest.values() if speed is not None), default=0)
    if live:
        name, speed, latency, phase = live
        name = str(name)
        latest[name] = (speed, latency)
    ranked = sorted(latest.items(), key=lambda item: -(item[1][0] if item[1][0] is not None else -1))
    top = max((speed for speed, _ in latest.values() if speed is not None), default=0)
    if not live:
        name, (speed, latency) = ranked[0] if ranked else ("Niciun rezultat salvat", (None, None))
        phase = "Cel mai rapid model" if ranked else "Pregătit pentru test"
    def fmt(n, digits=1):
        return f"{n:.{digits}f}" if n is not None else "—"

    tracks = []
    for index, (model, (rate, delay)) in enumerate(ranked):
        width = 100 * (rate or 0) / top if top else 0
        active = bool(live and model == name)
        delta = f"{width-100:.1f}%" if top and rate is not None and rate < top else ""
        tracks.append(f'''<div class="raceRow" data-active="{int(active)}">
          <div class="raceName"><i>{index+1:02d}</i><strong title="{escape(model)}">{escape(model)}</strong>
          <small>{'În test' if active else delta}</small></div>
          <div class="raceTrack"><div style="width:{width:.3f}%"></div></div>
          <b>{fmt(rate)} <small>tok/s</small></b><span>{fmt(delay, 2)} s</span>
        </div>''')
    listing = ''.join(tracks) or '<p>Selectează un model și pornește primul test de viteză.</p>'
    fraction = min(1, (speed or 0) / max(top, historical, .01))
    return f'''<div class="race" data-running="{int(bool(live))}">
      <div class="raceCore">
        <small>{escape(phase)}</small>
        <div class="raceDial">
          <svg viewBox="0 0 240 208" aria-hidden="true" fill="none" stroke="currentColor">
            <circle class="raceOrbit" cx="120" cy="112" r="105" stroke-dasharray="48 12 3 12" opacity=".58"/>
            <circle cx="120" cy="112" r="96" stroke-width="6" stroke-dasharray="1 5" opacity=".6"/>
            <g transform="rotate(135 120 112)">
              <circle cx="120" cy="112" r="84" stroke-width="8" opacity=".15" pathLength="100" stroke-dasharray="75 100"/>
              <circle class="raceArc" cx="120" cy="112" r="84" stroke-width="8" stroke-linecap="round"
                      pathLength="100" stroke-dasharray="{fraction*75:.2f} 100" opacity="{int(bool(speed))}"/>
            </g>
            <ellipse cx="120" cy="189" rx="59" ry="9" opacity=".35"/>
            <ellipse cx="120" cy="189" rx="39" ry="5" class="raceArc"/>
          </svg>
          <b>{fmt(speed)}<small>tok/s</small></b>
        </div>
        <strong>{escape(name)}</strong>
        <span>Primul token · {fmt(latency, 2)} s</span>
      </div>
      <div class="raceBoard">
        <div class="raceTitle"><h3>Clasament de viteză</h3><small>{len(rows)} teste · {saved} modele</small></div>
        <p>Ultima măsurătoare per model · Diferență față de lider</p>
        <div class="raceColumns"><span>Model</span><span>Viteză</span><span>Primul token</span></div>
        <div class="raceList">{listing}</div>
        <div class="raceFoot">{'Valori provizorii · Viteza poate varia până la finalizarea rulării.' if live else 'Rezultatele istorice pot proveni din teste cu setări diferite.'}</div>
      </div>
    </div>'''


def quality_board(rows):
    latest = {str(row[1]): _number(str(row[2]).rstrip("%")) for row in rows}
    scores = [(name, score) for name, score in latest.items() if score is not None and score <= 100]
    scores.sort(key=lambda pair: pair[1], reverse=True)
    if not scores:
        return '<div class="scoreEmpty">Scorurile comparative apar după primul test de calitate.</div>'
    cards = ''.join(
        f'<article><strong>{escape(name)}</strong><b>{score:g}%</b>'
        f'<div class="raceTrack"><div style="width:{score}%"></div></div></article>'
        for name, score in scores)
    return f'<div class="scoreGrid">{cards}</div>'
