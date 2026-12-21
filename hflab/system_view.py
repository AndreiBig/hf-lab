"""Instrumente SVG pentru telemetria stației."""

def _hardware(key):
    if key == "CPU":
        pins = "".join(f'<path d="M{x} -34v-9M{x} 34v9M-34 {x}h-9M34 {x}h9"/>' for x in range(-28, 29, 7))
        return f'''<g transform="translate(100 60) scale(1 .59) rotate(45)">
          <rect x="-35" y="-35" width="70" height="70" rx="6" fill="#091832" stroke-width="2"/>
          {pins}</g>
          <path d="M51 53v9l49 29 49-29v-9l-49 29Z" fill="currentColor" fill-opacity=".26"/>
          <g transform="translate(100 52) scale(1 .59) rotate(45)">
          <rect x="-35" y="-35" width="70" height="70" rx="5" fill="#103048" stroke-width="2"/>
          <rect x="-27" y="-27" width="54" height="54" rx="3" fill="currentColor" fill-opacity=".17"/>
          <path d="M-19-19H19V19H-19Z M-18 0H18M0-18V18" fill="currentColor" fill-opacity=".45"/>
          </g>'''
    if key == "GPU":
        blades = "".join(f'<path transform="rotate({i*45})" d="M0-4Q-4-10 3-17Q10-16 12-11Q6-13 3-3Z"/>' for i in range(8))
        fan = f'''<circle r="20" fill="#071328"/><g class="sysFan" fill="currentColor" fill-opacity=".32">{blades}</g><circle r="4" fill="currentColor"/>'''
        return f'''<g transform="translate(100 56) skewY(-10)">
          <path d="M-58-24-45-32H61L49-24ZM49-24 61-32V16L49 25Z" fill="currentColor" fill-opacity=".25"/>
          <rect x="-58" y="-24" width="107" height="49" rx="4" fill="#0b162c" stroke-width="2"/>
          <path d="M-60-29V30M-48 26v5H23v-5M-44 29h63" stroke-dasharray="2 1"/>
          <g transform="translate(-29)">{fan}</g><g transform="translate(20)">{fan}</g></g>'''
    if key == "RAM":
        chips = "".join(f'<rect x="{x}" y="-11" width="11" height="19" rx="1"/>' for x in range(-44, 44, 15))
        return ''.join(f'''<g transform="translate({108-i*15} {44+i*22}) skewY(-15)">
          <rect x="-51" y="-17" width="102" height="35" rx="2" fill="#081b28" stroke-width="2"/>
          <path d="M-46 14H-7M-2 14H46" stroke-dasharray="2 1" stroke-width="4"/>
          <g fill="currentColor" fill-opacity=".3">{chips}</g></g>''' for i in range(2))
    return ''.join(f'''<g transform="translate(100 {78-i*15})">
        <path d="M-46 0 0-23 46 0V7L0 30-46 7Z" fill="#10132e"/>
        <path d="M-46 0 0 23 46 0 0-23Z" fill="currentColor" fill-opacity=".26"/>
        <path d="M-36 0 0 18 36 0 0-18Z M0 23V30" stroke-width="1.6"/>
        </g>''' for i in range(4))


def system_panel():
    panels = []
    for key, label, tone in (("CPU", "Procesor", "var(--a)"), ("GPU", "Procesor grafic · GPU 0", "#ac99ff"),
                             ("RAM", "Memorie sistem", "#56f3c1"), ("VRAM", "Memorie video · GPU 0", "#ffae6e")):
        panels.append(f'''<article class="sysUnit" data-sensor="{key}" style="--beam:{tone}">
          <div class="sysMain">
           <svg class="sysObject" viewBox="0 0 200 140" aria-hidden="true" fill="none" stroke="currentColor" stroke-linejoin="round">
             <ellipse cx="100" cy="111" rx="81" ry="19" opacity=".32"/>
             <ellipse class="sysRing" cx="100" cy="111" rx="74" ry="16" stroke-width="2" stroke-dasharray="39 23 3 12"/>
             <ellipse cx="100" cy="111" rx="52" ry="10" fill="currentColor" fill-opacity=".15"/>
             <path d="M50 110 35 40H165L150 110Z" fill="currentColor" fill-opacity=".05" stroke="none"/>
             <g class="sysFloat">{_hardware(key)}</g>
           </svg>
           <div class="sysValue"><small>{label}</small><h3>{key}</h3>
             <b id="live{key}">—</b><div id="detail{key}"></div></div>
          </div>
          <svg class="sysChart" viewBox="0 0 400 80" preserveAspectRatio="none" role="img" aria-label="Utilizare {key}">
           <defs><linearGradient id="sysFill{key}" x2="0" y2="1">
            <stop stop-color="currentColor" stop-opacity=".38"/><stop offset="1" stop-color="currentColor" stop-opacity=".02"/>
           </linearGradient></defs>
           <path d="M0 5H400M0 40H400M0 75H400" opacity=".22" stroke="currentColor" stroke-dasharray="3 5"/>
           <path class="area" fill="url(#sysFill{key})"/>
           <path class="trace" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke"/>
           <circle r="3" cx="396" cy="75" fill="currentColor" opacity="0"/>
          </svg>
          <div class="sysCaption"><span>Medie —</span><span>Vârf —</span></div>
        </article>''')
    return '''<div id="systemLive"><div class="sysControls">
      <small id="sysClock">Se colectează date…</small>
      <div role="group" aria-label="Intervalul graficelor">
      <button type="button" data-window="30" aria-pressed="false">30 s</button>
      <button type="button" data-window="90" aria-pressed="true">90 s</button>
      <button type="button" data-window="300" aria-pressed="false">5 min</button>
      </div></div><div class="sysGrid">''' + "".join(panels) + '</div></div>'
