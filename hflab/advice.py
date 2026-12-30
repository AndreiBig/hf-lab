"""„Ce model folosesc?”: recomandări numai din ce ai măsurat tu pe acest calculator (teste de cod, clasament, calitate, viteză)."""
import platform
import re
from html import escape

from . import codetest, engine as _engine, local as _local, quality, ranking, tools

KINDS = {"cod": "Pentru cod", "chat": "Pentru conversații", "viteza": "Cel mai rapid"}
MISSING = {"cod": "Pornește „Teste de cod pe niveluri” pentru modelele tale.",
           "chat": "Fă clasamentul pe întrebările tale sau testul de calitate.",
           "viteza": "Pornește testul de viteză."}


def installed():
    """{nume scurt: valoarea din liste} pentru modelele care există acum."""
    return {_engine.short_name(value): value for _, value in _local.local_choices()}


def _here(row):
    """Viteza măsurată pe alt calculator (adusă cu importul de date) nu spune nimic despre acesta."""
    if row.get("pc"):
        return row["pc"] == platform.node()
    total, vram = re.search(r"/\s*([\d.]+) GB", str(row.get("VRAM GPU", ""))), _local.mem_totals()[0]
    return not total or not vram or abs(float(total[1]) - vram / 2 ** 30) < 1


def _number(value):
    try:
        return float(str(value).rstrip("%"))
    except ValueError:
        return None


def measured():
    """{model: {cod, din, nota, calitate, viteza}} pentru modelele instalate."""
    have, out = installed(), {}

    def put(name, **values):
        name = _engine.short_name(name)
        if name in have:
            out.setdefault(name, {}).update({k: v for k, v in values.items() if v is not None})
    for d in codetest.load():
        put(d["model"], cod=codetest.passed(d), din=len(d["tasks"]), viteza=(d["speed"] or None) if d.get("pc") == platform.node() else None)
    for d in tools.bench_records():  # testul de viteză e mai precis decât răspunsurile la cod, deci are ultimul cuvânt
        put(d.get("model", ""), viteza=_number(d.get("tok/s")) if _here(d) else None)
    for row in quality.quality_rows():
        put(row[1], calitate=_number(row[2]))
    for row in ranking.table():
        put(row[1], nota=_number(row[2]))
    return out


def _speed(m):
    return f", {m['viteza']:.0f} tok/s" if m.get("viteza") else ""


def pick(kind, data=None):
    """(model, de ce) sau None dacă nu există măsurători."""
    data = measured() if data is None else data
    if kind == "cod":
        found = {n: m for n, m in data.items() if m.get("cod")}
        if not found:
            return None
        best = max(found, key=lambda n: (found[n]["cod"] / found[n]["din"], found[n].get("viteza") or 0))
        m = found[best]
        why = f"A trecut {m['cod']} din {m['din']} sarcini{_speed(m)}."
        if m["cod"] * 2 < m["din"]:
            why += " Rezultat slab: încearcă și alte modele."
        near = [n for n, x in found.items() if n != best and m["cod"] - x["cod"] <= 1 and (x.get("viteza") or 0) > 1.5 * (m.get("viteza") or 1e9)]
        if near:
            fast = max(near, key=lambda n: found[n]["viteza"])
            why += f" Aproape la fel de bun și mai rapid: {fast} ({found[fast]['cod']} din {found[fast]['din']}{_speed(found[fast])})."
        return best, why
    if kind == "chat":
        key = "nota" if any("nota" in m for m in data.values()) else "calitate"
        found = {n: m for n, m in data.items() if m.get(key)}
        if not found:
            return None
        best = max(found, key=lambda n: (found[n][key], found[n].get("viteza") or 0))
        m = found[best]
        return best, (f"Nota {m['nota']:.1f} din 10 pe întrebările tale" if key == "nota" else
                      f"{m['calitate']:.0f}% la testul de calitate") + _speed(m) + "."
    found = {n: m for n, m in data.items() if m.get("viteza")}
    if not found:
        return None

    def share(m):  # cât de bun e, din ce s-a măsurat
        known = [v for v in (m["cod"] / m["din"] if "cod" in m and m.get("din") else None, m["calitate"] / 100 if "calitate" in m else None,
                             m["nota"] / 10 if "nota" in m else None) if v is not None]
        return max(known) if known else None
    good = {n: m for n, m in found.items() if (share(m) or 0) >= .5}
    pool = good or found
    best = max(pool, key=lambda n: pool[n]["viteza"])
    return best, f"{pool[best]['viteza']:.0f} tok/s" + (", cu rezultate bune la teste." if good else
                                                         ". Nu are încă rezultate bune la teste, deci verifică-i răspunsurile.")


def view():
    """HTML-ul celor trei recomandări."""
    data, out = measured(), []
    for kind, title in KINDS.items():
        found = pick(kind, data)
        body = (f"<strong>{escape(found[0])}</strong><p>{escape(found[1])}</p>" if found else
                f"<strong>Nemăsurat încă</strong><p>{MISSING[kind]}</p>")
        out.append(f'<div class="adviceCard" data-ready="{int(bool(found))}"><small>{title}</small>{body}</div>')
    return '<div class="adviceGrid">' + "".join(out) + "</div>"


def value(kind):
    """Valoarea din lista de modele, pentru butonul care îl încarcă în chat."""
    found = pick(kind)
    return installed().get(found[0]) if found else None
