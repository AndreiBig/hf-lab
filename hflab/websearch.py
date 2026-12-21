"""Căutare pe internet fără cheie (DuckDuckGo Lite) + textul primei pagini, pentru modele locale.

Se folosește doar când utilizatorul permite explicit (comutatorul „Internet” din Dialog AI)."""
import html
import re

import requests

UA = "Mozilla/5.0 (X11; Linux x86_64) HFLab/1.0"
DDG = "https://lite.duckduckgo.com/lite/"
TIMEOUT = 12
ASK = re.compile(r"^[ \t]*\**[ \t]*(?:CAUT[ĂA]|SEARCH)[ \t]*\**[ \t]*:[ \t]*\**[ \t]*(.+?)[ \t]*$", re.I | re.M)


def _text(fragment):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def search(query, k=5):
    """Listă de {title, url, snippet}. Ridică RuntimeError cu un mesaj clar dacă nu merge."""
    query = (query or "").strip()[:200]
    if not query:
        return []
    try:
        r = requests.post(DDG, data={"q": query}, headers={"User-Agent": UA}, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f"nu am acces la internet ({type(e).__name__})") from e
    if r.status_code != 200 or "anomaly" in r.text[:20000].lower():
        raise RuntimeError("motorul de căutare a refuzat cererea (prea multe căutări?). Încearcă peste câteva minute.")
    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*class=.result-link.[^>]*>(.*?)</a>', r.text, re.S)
    snippets = re.findall(r"class=.result-snippet.[^>]*>(.*?)</td>", r.text, re.S)
    out = []
    for i, (url, title) in enumerate(links):
        if "duckduckgo.com" in url:  # reclame / linkuri interne
            continue
        out.append({"title": _text(title), "url": html.unescape(url),
                    "snippet": _text(snippets[i]) if i < len(snippets) else ""})
        if len(out) >= k:
            break
    return out


def page_text(url, limit=1800):
    """Textul principal (aproximativ) al unei pagini, fără scripturi și meniuri."""
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
            return ""
        h = re.sub(r"(?is)<(script|style|nav|header|footer|aside|form|noscript|svg)[^>]*>.*?</\1>", " ", r.text)
        m = re.search(r"(?is)<(main|article)[^>]*>(.*?)</\1>", h)
        text = _text(m.group(2) if m else h)
        return text[:limit] + ("…" if len(text) > limit else "")
    except requests.RequestException:
        return ""


def research(query, k=5, read_first=True):
    """Rezultatele ca text pentru model + lista pentru afișare."""
    res = search(query, k)
    if not res:
        return f"Căutarea „{query}” nu a găsit nimic.", res
    lines = [f"Rezultate de pe internet pentru „{query}”:"]
    for i, x in enumerate(res, 1):
        lines.append(f"{i}. {x['title']} ({x['url']})\n   {x['snippet']}")
    if read_first:
        body = page_text(res[0]["url"])
        if body:
            lines.append(f"\nDin prima pagină ({res[0]['url']}):\n{body}")
    return "\n".join(lines), res


def asked(text, complete=False):
    """Căutarea cerută de model în replică („CAUTĂ: …”), sau None.

    complete=True: doar dacă rândul s-a terminat (în timpul streamingului)."""
    m = ASK.search(text or "")
    if not m or (complete and "\n" not in (text or "")[m.end():]):
        return None
    return m.group(1).strip().strip('"„”') or None


INSTRUCTION = ("Ai acces la internet. Cunoștințele tale sunt vechi: pentru versiuni, prețuri, date, noutăți sau "
               "orice fapt de care nu ești sigur NU ghici; scrie pe un rând separat doar: CAUTĂ: <ce cauți> și "
               "oprește-te. Vei primi rezultatele, apoi răspunzi pe baza lor și spui sursa. Cel mult o căutare pe replică. "
               "Dacă în discuție există deja rezultate de pe internet, folosește-le pe acelea înaintea a ce știi tu.")
