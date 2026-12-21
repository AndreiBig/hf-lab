"""Ilustrații vectoriale pentru secțiuni și selectorul de teme."""
from math import sin, cos, pi


def _ring(n, radius, size):
    return ''.join(f'<circle cx="{radius*cos(2*pi*i/n):.1f}" cy="{radius*sin(2*pi*i/n):.1f}" r="{size}" fill="currentColor"/>' for i in range(n))


def _network():
    columns = [[(x, 22*(i-(n-1)/2)) for i in range(n)] for x, n in [(-79, 3), (-26, 5), (26, 5), (79, 3)]]
    paths = ''.join(f'<path d="M{x} {y}L{u} {v}"/>' for first, second in zip(columns, columns[1:])
                    for x, y in first for u, v in second if abs(y-v) <= 35)
    nodes = ''.join(f'<circle cx="{x}" cy="{y}" r="4"/>' for column in columns for x, y in column)
    return f'<g opacity=".55">{paths}</g><g class="haloFlux">{paths}</g><g class="haloLight" fill="var(--a)">{nodes}</g>'


def _signal():
    bars = ''.join(f'<path d="M{i*6} {-v}v{2*v}"/>' for i, v in enumerate([8,17,28,12,23,9,16], -3))
    return f'''<g class="haloSound" stroke-width="3">{bars}</g>
    <g class="haloFloat"><path d="M-94-29H-39V9H-70L-84 23V9H-94Z M-82-16H-51M-82-5H-63"/>
    <path d="M94 29H39V-9H70L84-23V-9H94Z M82 16H51M82 5H63" stroke="#b09bff"/></g>'''


SHAPES = {
    'dialog': _signal(),
    'train': _network(),
    'account': '''<g class="haloSpin"><circle r="53" stroke-dasharray="37 8 3 8"/></g>
        <g class="haloFloat"><path d="M0-42 34-28V0Q34 25 0 43Q-34 25-34 0V-28Z" fill="currentColor" fill-opacity=".12"/>
        <g class="haloLight"><circle cy="-11" r="10"/><path d="M-18 17C-18-3 18-3 18 17Z"/></g></g>''',
    'search': f'''<g opacity=".55"><circle r="50"/><circle r="34"/><circle r="18"/><path d="M-56 0H56M0-56V56"/></g>
        <g class="haloSpin"><path d="M0 0H50A50 50 0 0 0 25-43Z" fill="currentColor" fill-opacity=".25"/>
        <g class="haloLight">{_ring(3, 37, 3)}</g></g>''',
    'library': ''.join(f'<path transform="translate(0 {d})" d="M0-20 46 0 0 20-46 0Z" fill="var(--b)" fill-opacity=".33"/>' for d in (22, 0, -22)),
    'JARVIS': f'''<g class="haloSpin">{_ring(18, 45, 1.4)}<circle r="37" stroke-dasharray="45 13" stroke-width="4"/></g>
        <circle r="28"/><g class="haloLight"><path d="M-19-11H19L0 19Z" fill="currentColor" fill-opacity=".42"/></g>''',
    'FRIDAY': '<g class="haloSpin">' + ''.join(f'<ellipse rx="18" ry="47" transform="rotate({i*30})"/>' for i in range(6)) + '</g><circle class="haloLight" r="9" fill="currentColor"/>',
    'ULTRON': '''<g class="haloFloat"><path d="M0-45 44-19 34 22 0 46-34 22-44-19Z M-44-19 0 0 44-19 M0 0V46 M-34 22 0-45 34 22" fill="currentColor" fill-opacity=".1"/>
        <path class="haloLight" stroke-width="3" d="M-23-1-8 7M23-1 8 7"/></g>''',
    'MATRIX': '<g class="haloRain">' + ''.join(f'<path d="M{i*9} {-42+abs(i)*3}v{84-abs(i)*6}" stroke-dasharray="{3+i%5} 6" stroke-width="3"/>' for i in range(-7,8)) + '</g>',
    'AURORA': '<g class="haloFloat">' + ''.join(f'<path stroke="{"var(--b)" if i%2 else "var(--a)"}" d="M-91 {i-9}Q-48 {-108+7*i} 0 0T91 {i-9}"/>' for i in range(18)) + '</g>',
    'NEBULA': f'''<g transform="rotate(-24)"><circle r="32" fill="var(--b)" fill-opacity=".4"/><ellipse rx="72" ry="12"/><ellipse rx="62" ry="8" opacity=".6"/></g><g class="haloSpin">{_ring(5, 48, 1.7)}</g>''',
}


def hologram(key):
    return f'''<svg class="haloArt" viewBox="-145 -65 290 145" fill="none" stroke="currentColor" stroke-width="1.6"
        stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path class="haloFlux" d="M-142 12H-120L-110 2H-98M98 2H110L120 12H142"/>
        <ellipse cx="0" cy="61" rx="91" ry="13" opacity=".3"/>
        <ellipse class="haloBand" cx="0" cy="61" rx="74" ry="10" stroke-dasharray="34 9 2 5"/>
        <ellipse cx="0" cy="61" rx="43" ry="5" fill="currentColor" fill-opacity=".19"/>
        <g class="haloFloat">{SHAPES[key]}</g></svg>'''


def banner(key, section, title, caption):
    return f'''<div class="labBanner"><div><small>HF LAB &nbsp; / &nbsp; {section}</small>
        <h1>{title}</h1><p>{caption}</p></div>{hologram(key)}</div>'''


def gallery():
    names = [('JARVIS', 'Cyan electric'), ('FRIDAY', 'Violet și roz neon'), ('ULTRON', 'Roșu metalic'),
             ('MATRIX', 'Verde digital'), ('AURORA', 'Turcoaz și violet'), ('NEBULA', 'Albastru cosmic')]
    cards = ''.join(f'''<button type="button" class="toneCard" data-lab="{name}" aria-pressed="false">
        {hologram(name)}<strong>{name}</strong><span>{desc}</span><b>Activă</b></button>''' for name, desc in names)
    return f'''<div id="paletteLab">
        <div class="paletteIntro"><small>HF LAB &nbsp; / &nbsp; ASPECT</small><h1>Personalizare</h1>
        <p>Alege o temă pentru a o vedea în aplicație. Confirmă pentru a o păstra în acest browser.</p></div>
        <div class="paletteTools"><strong role="status"></strong><button type="button" data-reset>Revino</button>
        <button type="button" data-save>Aplică tema</button></div>
        <div class="toneGrid">{cards}</div></div>'''
