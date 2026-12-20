"""Test de calitate: întrebări cu răspuns cunoscut, notate automat (nu doar viteză)."""
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from hflab.core import *  # noqa: F401,F403
import hflab.engine as _engine

QUALITY_FILE = BASE / "quality_results.jsonl"


# ----------------------------------------------------------------------------- verificări
def _num(expected):
    def check(ans):
        nums = re.findall(r"-?\d+(?:[.,]\d+)?", ans.replace(" ", ""))
        try:
            return bool(nums) and abs(float(nums[-1].replace(",", ".")) - float(expected)) < 1e-9
        except ValueError:
            return False
    return check


def _has(*words, all_=True):
    def check(ans):
        a = ans.lower()
        hits = [w.lower() in a for w in words]
        return all(hits) if all_ else any(hits)
    return check


def _first_word(*options):
    def check(ans):
        w = re.findall(r"[a-zăâîșțA-ZĂÂÎȘȚ]+", ans.strip().lower())
        return bool(w) and w[0] in options
    return check


def _word_count(n):
    def check(ans):
        return len(re.findall(r"[\wăâîșțĂÂÎȘȚ-]+", ans.strip().strip(".!"))) == n
    return check


def _json_keys(*keys):
    def check(ans):
        m = re.search(r"\{.*\}", ans, re.S)
        try:
            d = json.loads(m.group(0)) if m else None
        except Exception:
            return False
        return isinstance(d, dict) and set(keys) <= set(d)
    return check


def extract_code(ans):
    m = re.findall(r"```(?:python|py)?\s*\n(.*?)```", ans, re.S)
    return m[0] if m else ans


def _code(func, tests):
    """Rulează codul generat într-un proces separat, izolat (timp și memorie limitate), cu teste fixe."""
    def check(ans):
        code = extract_code(ans)
        prog = code + "\n\n" + "\n".join(f"assert {t}" for t in tests) + "\nprint('OK')\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.py"
            f.write_text(prog)

            def limits():
                import resource
                resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
                resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 ** 2, 512 * 1024 ** 2))
                resource.setrlimit(resource.RLIMIT_FSIZE, (1024 ** 2, 1024 ** 2))
            try:
                r = subprocess.run([sys.executable, "-I", str(f)], cwd=d, capture_output=True, text=True,
                                   timeout=10, preexec_fn=limits, env={"PATH": "/usr/bin:/bin"})
                return r.returncode == 0 and "OK" in r.stdout
            except Exception:
                return False
    check.func = func
    return check


# (categorie, întrebare, verificare)
QUESTIONS = [
    ("🧮 matematică", "Cât face 17 × 23? Răspunde doar cu numărul.", _num(391)),
    ("🧮 matematică", "Un tren pleacă la 14:40 și ajunge la 17:15. Câte minute durează călătoria? "
                      "Răspunde doar cu numărul de minute.", _num(155)),
    ("🧮 matematică", "Un produs costă 80 de lei. Are o reducere de 15%. Cât costă după reducere? "
                      "Răspunde doar cu numărul.", _num(68)),
    ("🧮 matematică", "Care este suma numerelor de la 1 la 100? Răspunde doar cu numărul.", _num(5050)),
    ("🧠 logică", "Ana este mai înaltă decât Maria. Maria este mai înaltă decât Ioana. Este Ioana mai înaltă "
                 "decât Ana? Răspunde doar cu da sau nu.", _first_word("nu")),
    ("🧠 logică", "Dacă toate pisicile sunt animale și Tom este o pisică, este Tom un animal? "
                 "Răspunde doar cu da sau nu.", _first_word("da")),
    ("🧠 logică", "Am 3 mere. Mănânc unul, apoi cumpăr încă 5. Câte mere am? Răspunde doar cu numărul.", _num(7)),
    ("🧠 logică", "Ce zi a săptămânii este la 3 zile după vineri? Răspunde cu un singur cuvânt, în română.",
     _has("luni")),
    ("📚 cunoștințe", "Care este capitala Australiei? Răspunde cu un singur cuvânt.", _has("canberra")),
    ("📚 cunoștințe", "Care este cel mai înalt vârf muntos din România? Răspunde scurt.", _has("moldoveanu")),
    ("📚 cunoștințe", "Care este simbolul chimic al aurului? Răspunde doar cu simbolul.",
     lambda a: bool(re.search(r"\bAu\b", a))),
    ("📚 cunoștințe", "În ce an a avut loc Marea Unire a României? Răspunde doar cu anul.", _num(1918)),
    ("🇷🇴 română", "Tradu în română: „The cat is sleeping on the chair.” Răspunde doar cu traducerea.",
     lambda a: bool(re.search(r"pisic", a, re.I)) and bool(re.search(r"scaun", a, re.I))),
    ("🇷🇴 română", "Care este pluralul cuvântului „copil”? Răspunde cu un singur cuvânt.", _has("copii")),
    ("🇷🇴 română", "Scrie antonimul cuvântului „cald”. Răspunde cu un singur cuvânt.", _has("rece")),
    ("📋 instrucțiuni", "Răspunde cu exact trei cuvinte: ce culoare are cerul senin ziua?", _word_count(3)),
    ("📋 instrucțiuni", "Scrie doar un obiect JSON cu cheile \"nume\" și \"varsta\" pentru o persoană inventată. "
                       "Fără alt text.", _json_keys("nume", "varsta")),
    ("📋 instrucțiuni", "Scrie cuvântul „banana” cu litere mari, fără nimic altceva.",
     lambda a: a.strip().strip(".`*\"'") == "BANANA"),
    ("💻 cod", "Scrie o funcție Python `is_prime(n)` care întoarce True dacă n este număr prim. "
              "Doar codul, într-un bloc ```python.",
     _code("is_prime", ["is_prime(2)", "is_prime(97)", "not is_prime(1)", "not is_prime(91)", "not is_prime(0)"])),
    ("💻 cod", "Scrie o funcție Python `reverse_words(s)` care inversează ordinea cuvintelor dintr-o propoziție "
              "(ex. „ana are mere” → „mere are ana”). Doar codul, într-un bloc ```python.",
     _code("reverse_words", ["reverse_words('ana are mere') == 'mere are ana'", "reverse_words('x') == 'x'"])),
    ("💻 cod", "Scrie o funcție Python `fib(n)` care întoarce al n-lea număr Fibonacci, cu fib(0)=0 și fib(1)=1. "
              "Doar codul, într-un bloc ```python.",
     _code("fib", ["fib(0) == 0", "fib(1) == 1", "fib(10) == 55", "fib(30) == 832040"])),
]
CUSTOM_CAT = "✍️ proprii"
CATEGORIES_Q = list(dict.fromkeys(c for c, _, _ in QUESTIONS)) + [CUSTOM_CAT]
HEADERS = ["data", "model", "scor"] + CATEGORIES_Q + ["timp (s)"]

# ----------------------------------------------------------------------------- întrebări proprii
CUSTOM_FILE = BASE / "intrebari_calitate.json"
CUSTOM_EXAMPLE = [
    {"intrebare": "Cât face 12 + 30? Răspunde doar cu numărul.", "tip": "numar", "raspuns": 42},
    {"intrebare": "Care este capitala Italiei? Un singur cuvânt.", "tip": "contine", "raspuns": ["Roma"]},
    {"intrebare": "Este apa udă? Răspunde doar cu da sau nu.", "tip": "da_nu", "raspuns": "da"},
    {"intrebare": "Scrie doar cuvântul OK, cu litere mari.", "tip": "exact", "raspuns": "OK"},
    {"intrebare": "Scrie o funcție Python `dublu(x)` care întoarce 2*x. Doar codul, într-un bloc ```python.",
     "tip": "cod", "functie": "dublu", "teste": ["dublu(2) == 4", "dublu(-1) == -2"]},
]
CUSTOM_HELP = (
    "Fișierul e o listă JSON. Tipuri: `numar` (ultimul număr din răspuns = `raspuns`), `contine` (toate cuvintele "
    "din `raspuns` apar, fără diferență de litere mari), `oricare` (măcar unul apare), `da_nu` (primul cuvânt e "
    "`da`/`nu`), `exact` (răspunsul e exact textul), `cod` (funcția `functie` trece `teste`, rulată izolat).")


def _custom_check(q):
    t = q.get("tip", "contine")
    ans = q.get("raspuns")
    words = ans if isinstance(ans, list) else [str(ans)]
    if t == "numar":
        return _num(ans)
    if t == "oricare":
        return _has(*words, all_=False)
    if t == "da_nu":
        return _first_word(str(ans).lower())
    if t == "exact":
        return lambda a: a.strip().strip(".`*\"'") == str(ans)
    if t == "cod":
        return _code(q.get("functie", ""), q.get("teste", []))
    return _has(*words)


def custom_questions():
    """[(categorie, întrebare, verificare)] din intrebari_calitate.json (dacă există și e valid)."""
    try:
        data = json.loads(CUSTOM_FILE.read_text())
    except Exception:
        return []
    out = []
    for q in data if isinstance(data, list) else []:
        if isinstance(q, dict) and q.get("intrebare"):
            out.append((CUSTOM_CAT, q["intrebare"], _custom_check(q)))
    return out


def all_questions():
    return QUESTIONS + custom_questions()


def create_custom_file():
    if not CUSTOM_FILE.exists():
        CUSTOM_FILE.write_text(json.dumps(CUSTOM_EXAMPLE, indent=2, ensure_ascii=False))
        state = "Am creat"
    else:
        state = "Există deja"
    n = len(custom_questions())
    return f"✅ {state} `{CUSTOM_FILE}` ({n} întrebări valide). Editează-l și rulează din nou testul.\n\n{CUSTOM_HELP}"


def ask(question, max_new=1024):
    msgs = [{"role": "system", "content": "Răspunde exact cum se cere, fără explicații în plus."},
            {"role": "user", "content": question}]
    text = ""
    for text, _, _ in _engine.stream_generate(msgs, max_new, 0.0, 1.0):
        pass
    # unele modele pun raționamentul în text între <think>…</think>
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def run_quality_current(progress=None):
    """Rulează toate întrebările pe modelul încărcat; salvează rezultatul. Întoarce (rând, detalii)."""
    if MODEL["task"] not in CHAT_TASKS:
        raise RuntimeError("Încarcă întâi un model de chat în 🧪 Testare.")
    t0 = time.time()
    details, per = [], {c: [0, 0] for c in CATEGORIES_Q}
    qs = all_questions()
    for i, (cat, q, check) in enumerate(qs):
        if progress:
            progress(i / len(qs), desc=f"Întrebarea {i + 1}/{len(qs)} · {cat}")
        try:
            ans = ask(q)
            ok = bool(check(ans))
        except Exception as e:
            ans, ok = f"❌ {e}", False
        per[cat][1] += 1
        per[cat][0] += ok
        details.append([cat, q[:80], ans[:200].replace("\n", " "), "✅" if ok else "❌"])
    total = sum(v[0] for v in per.values())
    row = dict(zip(HEADERS, [time.strftime("%Y-%m-%d %H:%M"), MODEL["name"], f"{100 * total / len(qs):.0f}%"]
                   + [f"{v[0]}/{v[1]}" if v[1] else "—" for v in per.values()] + [round(time.time() - t0)]))
    with open(QUALITY_FILE, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row, details


def quality_rows():
    rows = []
    if QUALITY_FILE.exists():
        for line in QUALITY_FILE.read_text().splitlines():
            try:
                d = json.loads(line)
                rows.append([d.get(h, "") for h in HEADERS])
            except Exception:
                pass
    return rows


def ui_quality_current(progress=gr.Progress()):
    try:
        row, details = run_quality_current(progress)
        msg = f"🎯 **{row['model']}**: scor **{row['scor']}** ({row['timp (s)']}s)"
    except Exception as e:
        details, msg = [], f"❌ {e}"
    return quality_rows(), details, msg


def ui_quality_compare(models, engine, ngl, nctx, threads, numa, progress=gr.Progress()):
    """Încarcă pe rând modelele bifate și le notează."""
    models = list(models or [])
    if not models:
        yield quality_rows(), [], "Bifează modelele în lista de mai sus."
        return
    log, details = [], []
    for i, name in enumerate(models):
        label = _engine.short_name(name)
        yield quality_rows(), details, "\n\n".join(log + [f"⏳ ({i + 1}/{len(models)}) încarc **{label}**…"])
        res = _engine.load_model(name, _engine.on_pick_local(name), "auto", ngl, threads, nctx, engine, numa,
                                 progress=lambda *a, **k: None)
        if MODEL["task"] not in CHAT_TASKS:
            log.append(f"❌ {label}: {res[0][:200]}")
            _engine.unload_model()
            continue
        yield quality_rows(), details, "\n\n".join(log + [f"🎯 ({i + 1}/{len(models)}) întreb **{label}**…"])
        try:
            row, details = run_quality_current()
            log.append(f"✅ **{label}**: {row['scor']}")
        except Exception as e:
            log.append(f"❌ {label}: {e}")
        _engine.unload_model()
    yield quality_rows(), details, "\n\n".join(log + ["**Gata.** Scorurile sunt salvate."])


def quality_clear():
    if QUALITY_FILE.exists():
        QUALITY_FILE.unlink()
    return [], [], "Istoric test de calitate șters."


# ----------------------------------------------------------------------------- calitate + viteză
def quality_speed():
    """Tabel pentru graficul calitate × viteză: ultimul scor și ultima viteză pentru fiecare model."""
    import pandas as pd
    import hflab.tools as _tools
    speed = {}
    for r in _tools.bench_load():
        try:
            speed[r[1]] = float(r[8] or 0)
        except (ValueError, IndexError):
            pass
    score = {}
    for r in quality_rows():
        try:
            score[r[1]] = float(str(r[2]).rstrip("%"))
        except (ValueError, IndexError):
            pass
    rows = [{"model": m[:40], "viteza": speed[m], "scor": score[m]} for m in score if m in speed]
    return pd.DataFrame(rows) if rows else pd.DataFrame({"model": [], "viteza": [], "scor": []})
