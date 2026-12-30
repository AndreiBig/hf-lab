"""Teste de cod pe 6 niveluri: 12 sarcini Python, verificate cu probe ascunse într-un mediu închis (hflab/sandbox.py)."""
import ast
import json
import platform
import re
import threading
import time
from html import escape
from uuid import uuid4

from . import engine as _engine, sandbox, work
from .core import BASE, CHAT_TASKS, MODEL, friendly_error

FILE = BASE / "teste_cod.jsonl"
STOP = threading.Event()
MAX_NEW, LIMIT = 8192, 600  # tokeni și secunde pentru un răspuns
HEADERS = ["data", "model", "trecute", "N1", "N2", "N3", "N4", "N5", "N6", "tok/s", "minute"]
DETAILS = ["nivel", "sarcina", "probe trecute", "ce nu a mers"]
SYSTEM = "Ești programator Python. Răspunzi cu un singur bloc ```python care conține toată soluția, fără explicații."
RULES = ("\n\nFolosește doar biblioteca standard Python. Fără input(), fără exemple de rulare. Respectă exact numele cerut.")

# (nivel, cheie, numele cerut, cerința, module sau funcții interzise, probe: expresie → rezultat; „!X” = trebuie să ridice X)
TASKS = [
    (1, "vocale", "numara_vocale",
     "Scrie funcția `numara_vocale(text)` care întoarce câte vocale are textul. Vocalele sunt a, ă, â, e, i, î, o, u, mici sau mari.", (),
     [("numara_vocale('Ana are mere')", 6), ("numara_vocale('ÎNȚELEGÂND')", 4), ("numara_vocale('')", 0), ("numara_vocale('brr, xyz!')", 0)]),
    (1, "duplicate", "fara_duplicate",
     "Scrie funcția `fara_duplicate(lista)` care întoarce o listă nouă fără elementele care se repetă, în ordinea primei apariții. "
     "Elementele pot fi și liste. Lista primită nu se modifică.", (),
     [("fara_duplicate([3, 1, 3, 2, 1])", [3, 1, 2]), ("fara_duplicate([[1], [2], [1]])", [[1], [2]]), ("fara_duplicate([])", []),
      ("(lambda x: (fara_duplicate(x), x))(['b', 'a', 'b'])", (["b", "a"], ["b", "a", "b"]))]),
    (2, "roman", "roman",
     "Scrie funcția `roman(n)` care transformă un număr întreg de la 1 la 3999 în cifre romane. Pentru orice număr din afara "
     "intervalului ridică ValueError.", (),
     [("roman(4)", "IV"), ("roman(1994)", "MCMXCIV"), ("roman(3999)", "MMMCMXCIX"), ("roman(58)", "LVIII"), ("roman(0)", "!ValueError"),
      ("roman(4000)", "!ValueError")]),
    (2, "comprima", "comprima",
     "Scrie două funcții. `comprima(text)` înlocuiește fiecare șir de litere identice cu litera urmată de numărul de apariții, "
     "dar numărul 1 nu se scrie: „aaabcc” → „a3bc2”. `extinde(text)` face operația inversă. Textul inițial conține doar litere, iar "
     "un șir poate avea și peste 9 litere.", (),
     [("comprima('aaabcc')", "a3bc2"), ("comprima('')", ""), ("comprima('z' * 12 + 'y')", "z12y"), ("extinde('a3bc2')", "aaabcc"),
      ("extinde('z12y')", "z" * 12 + "y"), ("extinde(comprima('aAAbbbbbbbbbbbc'))", "aAAbbbbbbbbbbbc")]),
    (3, "intervale", "uneste",
     "Scrie funcția `uneste(intervale)` care primește o listă de perechi (început, sfârșit) de numere întregi, în orice ordine, și "
     "întoarce lista intervalelor unite, ca tupluri, sortate după început. Intervalele care se ating, ca (1, 3) și (3, 5), se unesc; "
     "(1, 2) și (3, 4) rămân separate. Lista primită nu se modifică.", (),
     [("uneste([(1, 3), (2, 6), (8, 10)])", [(1, 6), (8, 10)]), ("uneste([(3, 5), (1, 3)])", [(1, 5)]), ("uneste([])", []),
      ("uneste([(1, 2), (3, 4)])", [(1, 2), (3, 4)]), ("uneste([(1, 10), (2, 3), (4, 5)])", [(1, 10)]),
      ("(lambda x: (uneste(x), x))([(5, 6), (1, 2)])", ([(1, 2), (5, 6)], [(5, 6), (1, 2)]))]),
    (3, "paranteze", "echilibrat",
     "Scrie funcția `echilibrat(text)` care întoarce True dacă parantezele (), [] și {} din text se închid corect și în ordinea bună. "
     "Parantezele aflate între ghilimele duble nu contează. În interiorul ghilimelelor, \\\" este o ghilimea obișnuită, iar \\\\ este o "
     "bară inversă obișnuită. Dacă ghilimelele rămân deschise, întoarce False.", (),
     [("echilibrat('a[b(c)]{}')", True), ("echilibrat('(]')", False), ("echilibrat('((')", False), ("echilibrat(')')", False),
      ("echilibrat('(\")\")')", True), (r"""echilibrat('("a\\")")')""", True), (r"""echilibrat('("a\\\\")')""", True),
      ("echilibrat('\"(')", False), ("echilibrat('')", True)]),
    (4, "calculator", "calculeaza",
     "Scrie funcția `calculeaza(expresie)` care evaluează un text cu numere întregi sau zecimale, + - * /, paranteze, spații și minus "
     "sau plus în fața unui termen (inclusiv repetat, ca „--2”). Înmulțirea și împărțirea au prioritate, iar operațiile de același fel "
     "se fac de la stânga la dreapta. Întoarce un număr. Pentru o expresie greșită ridică ValueError, iar pentru împărțirea la zero "
     "lasă ZeroDivisionError. Nu folosi eval, exec, compile sau modulul ast.", ("eval", "exec", "compile", "ast"),
     [("calculeaza('2 + 3 * 4')", 14), ("calculeaza('(2 + 3) * -4')", -20), ("calculeaza('10 / 4 / 5')", .5), ("calculeaza('10 - 3 - 2')", 5),
      ("calculeaza('--2 + .5')", 2.5), ("calculeaza('2 * (3 + (4 - 1)) / 3')", 4), ("calculeaza('2 +')", "!ValueError"),
      ("calculeaza('(1')", "!ValueError"), ("calculeaza('1 2')", "!ValueError"), ("calculeaza('')", "!ValueError"),
      ("calculeaza('1 / (2 - 2)')", "!ZeroDivisionError")]),
    (4, "memorie", "Memorie",
     "Scrie clasa `Memorie(capacitate)`, o memorie care uită cel mai de demult folosit element. `pune(cheie, valoare)` adaugă sau "
     "înlocuiește; dacă se depășește capacitatea, scoate elementul nefolosit de cel mai mult timp. `ia(cheie)` întoarce valoarea sau None "
     "dacă lipsește. Atât `ia` (când găsește), cât și `pune` înseamnă folosire. `chei()` întoarce lista cheilor, de la cea mai veche "
     "folosire la cea mai nouă, și nu înseamnă folosire. `len(memorie)` întoarce numărul de elemente. Pentru o capacitate mai mică decât 1, "
     "constructorul ridică ValueError. `pune` și `ia` trebuie să fie rapide și la 100.000 de elemente.", (),
     [("(lambda m: [m.pune('a', 1), m.pune('b', 2), m.ia('a'), m.pune('c', 3), m.ia('b'), m.chei()])(Memorie(2))", [None, None, 1, None, None, ["a", "c"]]),
      ("(lambda m: [m.pune('a', 1), m.pune('b', 2), m.pune('a', 9), m.pune('c', 3), m.ia('a'), m.chei(), len(m)])(Memorie(2))",
       [None, None, None, None, 9, ["c", "a"], 2]),
      ("(lambda m: [m.ia('x'), m.pune('x', 0), m.ia('x'), m.chei()])(Memorie(1))", [None, None, 0, ["x"]]), ("Memorie(0)", "!ValueError"),
      ("(lambda m: ([m.pune(i, i) for i in range(150000)], [m.ia(i) for i in range(50000, 150000)], len(m))[2])(Memorie(100000))", 100000)]),
    (5, "labirint", "drum",
     "Scrie funcția `drum(harta)` care întoarce numărul minim de pași de la S la E sau -1 dacă nu se poate. Harta este o listă de texte "
     "de aceeași lungime: „#” este zid, „.” este liber, S este plecarea, E este sosirea, literele mici a-f sunt chei, iar literele mari A-F "
     "(în afară de E, care este mereu sosirea) sunt uși. Prin ușa A se trece doar dacă ai deja cheia a și tot așa. Cheile se iau automat "
     "când calci pe ele și rămân la tine. Te miști sus, jos, stânga, dreapta și poți trece de mai multe ori prin același loc.", (),
     [("drum(['S.E'])", 2), ("drum(['S#E'])", -1), ("drum(['aS.AE'])", 5), ("drum(['S.AE', '##.#'])", -1),
      ("drum(['S...', '.##.', '...E'])", 5), ("drum(['b.S.A.E', '..#B###', '..#a###'])", 12), ("drum(['S' + '.' * 60] + ['.' * 61] * 58 + ['.' * 60 + 'E'])", 119)]),
    (5, "sudoku", "sudoku",
     "Scrie funcția `sudoku(tabla)` care rezolvă un Sudoku 9×9. Tabla este o listă de 9 liste cu 9 numere, unde 0 înseamnă gol. Întoarce "
     "o tablă nouă completată, fără să o modifici pe cea primită, sau None dacă nu există soluție (inclusiv când tabla primită încalcă deja "
     "regulile). Trebuie să rezolve și table grele în cel mult 2 secunde.", (), "sudoku"),
    (6, "tipar", "potriveste",
     "Scrie funcția `potriveste(tipar, text)` care întoarce True dacă tiparul se potrivește cu tot textul. Reguli: o literă sau cifră se "
     "potrivește cu ea însăși, „.” cu orice caracter, „[abc]” cu unul dintre caractere, „[a-z]” cu un interval, „[^abc]” cu orice altceva, "
     "„( )” grupează, „|” înseamnă sau, iar „*”, „+” și „?” se aplică elementului dinainte. „\\\\” urmat de un caracter înseamnă chiar acel "
     "caracter. Tiparele primite sunt corecte. Nu folosi modulele re, fnmatch sau regex. Trebuie să fie rapid și pentru tipare precum (a*)*b.",
     ("re", "fnmatch", "regex"),
     [("potriveste('ab*c', 'abbbc')", True), ("potriveste('ab*c', 'abbbcd')", False), ("potriveste('(ab|cd)+', 'abcdab')", True),
      ("potriveste('[a-c]?x', 'bx')", True), ("potriveste('[^0-9]+', 'ab1')", False), (r"potriveste('a\\.b', 'a.b')", True),
      (r"potriveste('a\\.b', 'axb')", False), ("potriveste('', '')", True), ("potriveste('a|b|', '')", True),
      ("potriveste('(a|b)*abb', 'ababb')", True), ("potriveste('.*x.*', 'aaxbb')", True), ("potriveste('(a*)*b', 'a' * 28)", False)]),
    (6, "interpretor", "ruleaza",
     "Scrie funcția `ruleaza(program)` care execută un program într-un limbaj mic și întoarce lista valorilor afișate. Fiecare rând este o "
     "instrucțiune; rândurile goale și spațiile de la început se ignoră, iar tot ce urmează după # este comentariu. Instrucțiuni:\n"
     "- `nume = expresie`\n- `scrie expresie` adaugă valoarea la rezultat\n- `daca expresie`, opțional `altfel`, apoi `gata`\n"
     "- `cat_timp expresie`, apoi `gata`\n- `functie nume p1 p2 ...`, apoi `gata`; în ea, `intoarce expresie` iese din funcție\n\n"
     "Expresiile au numere întregi, variabile, paranteze, apeluri `nume(e1, e2)`, minus în față și operatorii * / % (prioritate mare), + - "
     "(medie) și < <= > >= == != (mică), toți de la stânga la dreapta. / și % sunt // și % din Python. Comparațiile dau 1 sau 0; 0 este fals, "
     "orice altceva este adevărat. O funcție are doar variabilele ei și parametrii, poate apela orice funcție definită până la momentul "
     "apelului (și pe ea însăși) și întoarce 0 dacă nu ajunge la `intoarce`. O variabilă sau funcție necunoscută ridică NameError. "
     "Nu folosi eval, exec, compile sau modulul ast.", ("eval", "exec", "compile", "ast"),
     [("ruleaza('x = 2 + 3 * 4\\nscrie x\\nscrie (2 + 3) * 4')", [14, 20]), ("ruleaza('')", []),
      ("ruleaza('scrie 1 < 2 # da\\n\\n  scrie 7 / 2\\nscrie -7 % 3')", [1, 3, 2]),
      ("ruleaza('daca 0\\nscrie 1\\naltfel\\nscrie 2\\ngata\\ndaca 3 > 2\\nscrie 3\\ngata')", [2, 3]),
      ("ruleaza('i = 0\\ncat_timp i < 5\\ni = i + 1\\ndaca i % 2 == 0\\nscrie i\\ngata\\ngata')", [2, 4]),
      ("ruleaza('functie fact n\\ndaca n <= 1\\nintoarce 1\\ngata\\nintoarce n * fact(n - 1)\\ngata\\nscrie fact(10)')", [3628800]),
      ("ruleaza('functie f a b\\nx = a - b\\nintoarce x\\ngata\\nx = 100\\nscrie f(5, 3)\\nscrie x')", [2, 100]),
      ("ruleaza('functie g\\nscrie 5\\ngata\\nscrie g()')", [5, 0]),
      ("ruleaza('functie h\\ncat_timp 1\\nintoarce 8\\ngata\\ngata\\nscrie h() + 1')", [9]),
      ("ruleaza('scrie y')", "!NameError"), ("ruleaza('z = 1\\nfunctie k\\nintoarce z\\ngata\\nscrie k()')", "!NameError")]),
]

# ------------------------------------------------------------------ probele care nu încap într-un „expresie → rezultat”
_BOARD = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
_HARD = "800000000003600000070090200050007000000045700000100030001000068008500010090000400"
SUDOKU = f"""
import copy, time
def _t(s): return [[int(c) for c in s[i*9:i*9+9]] for i in range(9)]
def _bun(t, r):
    u = set(range(1, 10))
    return (all(set(x) == u for x in r) and all({{r[i][j] for i in range(9)}} == u for j in range(9))
            and all({{r[a+i][b+j] for i in range(3) for j in range(3)}} == u for a in (0, 3, 6) for b in (0, 3, 6))
            and all(t[i][j] in (0, r[i][j]) for i in range(9) for j in range(9)))
def _simplu():
    t = _t({_BOARD!r}); return _bun(t, sudoku(copy.deepcopy(t)))
def _intact():
    t = _t({_BOARD!r}); c = copy.deepcopy(t); sudoku(t); return t == c
def _greu():
    t = _t({_HARD!r}); a = time.process_time(); r = sudoku(copy.deepcopy(t)); return _bun(t, r) and time.process_time() - a < 2.5
def _gresit():
    t = _t({_BOARD!r}); t[0][2] = 5; return sudoku(t)
def _plin():
    t = sudoku(_t({_BOARD!r})); return sudoku(copy.deepcopy(t)) == t
"""
SPECIAL = {"sudoku": (SUDOKU, [("_simplu()", True), ("_intact()", True), ("_gresit()", None), ("_plin()", True), ("_greu()", True)])}


def checks(task):
    return SPECIAL[task[1]] if task[5] == task[1] else ("", task[5])


# ----------------------------------------------------------------------------- verificarea unui răspuns
def extract(answer, name):
    """Codul din răspuns: blocul care definește numele cerut (ultimul, dacă modelul s-a corectat)."""
    blocks = re.findall(r"```[\w+-]*[ \t]*\n(.*?)(?:```|\Z)", answer or "", re.S) or [answer or ""]
    good = [b for b in blocks if re.search(rf"^\s*(?:def|class)\s+{name}\b", b, re.M)]
    return (good or blocks)[-1].strip()


def forbidden(code, names):
    """Primul modul sau prima funcție interzisă pe care codul chiar o folosește."""
    for node in ast.walk(ast.parse(code)):
        used = []
        if isinstance(node, ast.Import):
            used = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            used = [(node.module or "").split(".")[0]]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            used = [node.func.id]
        hit = next((u for u in used if u in names), "")
        if hit:
            return hit
    return ""


RUNNER = '''
import sys, types
_m = types.ModuleType("solutie"); sys.modules["solutie"] = _m
sys.setrecursionlimit(20000)
exec(compile({code!r}, "solutie", "exec"), _m.__dict__)
_n = dict(_m.__dict__)
exec({helpers!r}, _n)
_e, _w = {expression!r}, {wanted!r}
_x = _w[1:] if isinstance(_w, str) and _w.startswith("!") else ""
try:
    _r = eval(_e, _n)
except BaseException as _err:
    _names = [c.__name__ for c in type(_err).__mro__]
    print({token!r} + ("da" if _x and _x in _names else "nu" + type(_err).__name__ + ": " + str(_err)[:120]))
else:
    _ok = not _x and (abs(_r - _w) < 1e-9 if type(_w) in (int, float) and type(_r) in (int, float) else _r == _w and type(_r) is type(_w))
    print({token!r} + ("da" if _ok else "nu" + "a întors " + repr(_r)[:120]))
'''


def grade(task, answer):
    """(probe trecute, probe, motivul primei probe picate, codul)."""
    helpers, wanted = checks(task)
    code = extract(answer, task[2])
    if not code:
        return 0, len(wanted), "nu a scris cod", ""
    try:
        bad = forbidden(code, task[4])
    except (SyntaxError, ValueError, RecursionError) as error:
        return 0, len(wanted), f"codul nu este Python valid: {error}"[:200], code
    if bad:
        return 0, len(wanted), f"a folosit „{bad}”, care era interzis", code
    good, why = 0, ""
    for expression, result in wanted:  # fiecare probă separat: una blocată nu le strică pe celelalte
        token = uuid4().hex
        status, out = sandbox.run(RUNNER.format(code=code, helpers=helpers, expression=expression, wanted=result, token=token))
        said = next((line[len(token):] for line in out.splitlines() if line.startswith(token)), "")
        if said == "da":
            good += 1
        elif not why:
            reason = said[2:] or ("a durat prea mult" if status in (124, -9, -24, 137, 152) else "s-a oprit cu eroare")
            why = f"{expression[:70]}{'…' if len(expression) > 70 else ''} · {reason}"
        if status and not said and "s-a oprit" in why and good == 0:
            break  # codul nu se încarcă deloc: restul probelor ar spune același lucru
    return good, len(wanted), why, code


# ----------------------------------------------------------------------------- rulare
def prompt(task):
    return task[3] + RULES


def _room(text):
    """Tokenii de răspuns care încap în contextul modelului."""
    return max(512, min(MAX_NEW, int(MODEL.get("ctx") or 4096) - len(text) // 2 - 200))


def _ask(task):
    text, late = SYSTEM + prompt(task), threading.Event()
    done = threading.Event()

    def watch():  # oprire după 10 minute sau când apeși „Oprește”
        t0 = time.time()
        while not done.wait(.3):
            if STOP.is_set() or time.time() - t0 > LIMIT:
                late.set()
                return
    threading.Thread(target=watch, daemon=True).start()
    try:
        answer, speed = work.ask(prompt(task), _room(text), 0.2, SYSTEM, stop=late)
    finally:
        done.set()
    return answer, speed, late.is_set()


def load():
    out = []
    try:
        lines = FILE.read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            d = json.loads(line)
            if d["model"] and isinstance(d["tasks"], list):
                out.append(d)
        except (ValueError, KeyError, TypeError):
            continue
    return out


def passed(entry):
    return sum(t["good"] == t["all"] for t in entry["tasks"])


def rows(entries=None):
    out = []
    for d in reversed(load() if entries is None else entries):
        levels = []
        for n in range(1, 7):
            mine = [t for t in d["tasks"] if t["level"] == n]
            levels.append(f"{sum(t['good'] == t['all'] for t in mine)}/{len(mine)}" if mine else "-")
        out.append([d["date"], _engine.short_name(d["model"]), f"{passed(d)}/{len(d['tasks'])}", *levels, d["speed"], d["minutes"]])
    return out


def details(entry=None):
    entry = entry or (load() or [None])[-1]
    return [[f"N{t['level']}", t["key"], f"{t['good']} din {t['all']}", t["why"] or "-"] for t in (entry or {}).get("tasks", [])]


def card(entries=None):
    """Tabloul pe niveluri: ultimul test al fiecărui model, cel mai bun primul."""
    last = {d["model"]: d for d in (load() if entries is None else entries)}
    if not last:
        return "<p>Niciun test de cod încă. Alege modelele și pornește.</p>"
    ranked = sorted(last.values(), key=lambda d: (-passed(d), -(d["speed"] or 0)))
    line = []
    for d in ranked:
        dots = "".join(f'<i data-ok="{int(t["good"] == t["all"])}" title="N{t["level"]} · {escape(t["key"])}: {t["good"]} din {t["all"]} probe"></i>'
                       for t in d["tasks"])
        line.append(f'<div class="codeRow"><strong title="{escape(d["model"])}">{escape(_engine.short_name(d["model"]))}</strong>'
                    f'<span class="codeDots">{dots}</span><b>{passed(d)}/{len(d["tasks"])}</b><small>{d["speed"]:.0f} tok/s</small></div>')
    return '<div class="codeBoard">' + "".join(line) + "</div>"


def _test_loaded(name):
    """Generator de mesaje; la final întoarce rezultatul sau None dacă a fost oprit."""
    tasks, speeds, t0 = [], [], time.time()
    label = _engine.short_name(name)
    for n, task in enumerate(TASKS):
        yield f"💻 **{label}**: N{task[0]} · {task[1]} ({n + 1} / {len(TASKS)}) · trecute {sum(t['good'] == t['all'] for t in tasks)}"
        answer, speed, late = _ask(task)
        if STOP.is_set():
            return None
        good, total, why, code = grade(task, answer)
        if late and good < total:
            why = "răspunsul a trecut de 10 minute"
        speeds += [speed] if speed else []
        tasks.append({"level": task[0], "key": task[1], "good": good, "all": total, "why": why, "code": code[:20000]})
    return {"date": time.strftime("%Y-%m-%d %H:%M"), "pc": platform.node(), "model": name, "device": str(MODEL.get("device") or ""),
            "speed": round(sum(speeds) / len(speeds), 1) if speeds else 0, "minutes": round((time.time() - t0) / 60, 1), "tasks": tasks}


def run(models, settings):
    """Generator: (tablou, istoric, detalii, mesaj). Fără modele alese = modelul încărcat acum."""
    models, log, last = list(models or []), [], None

    def frame(text):
        return card(), rows(), details(last), "\n\n".join(log + [text])
    if not sandbox.ready():
        yield frame(f"⚠️ Testele de cod au nevoie de bubblewrap, ca să nu ajungă la fișierele tale. Instalează-l cu `{sandbox.HELP}`.")
        return
    current = not models
    if current and (not MODEL["kind"] or MODEL["task"] not in CHAT_TASKS):
        yield frame("⚠️ Alege modelele din listă sau încarcă un model de chat.")
        return
    try:
        mine = work.claim("testul de cod")
    except RuntimeError as error:
        yield frame(f"⚠️ {error}")
        return
    STOP.clear()
    try:
        for i, name in enumerate(models or [MODEL["name"]]):
            label = _engine.short_name(name)
            try:
                if not current:
                    yield frame(f"⏳ ({i + 1}/{len(models)}) încarc **{label}**…")
                    work.load(name, settings)
                step = _test_loaded(name)
                while True:
                    try:
                        text = next(step)
                    except StopIteration as end:
                        result = end.value
                        break
                    yield frame(text)
                if result is None:
                    break
                with FILE.open("a") as f:
                    f.write(json.dumps(result, ensure_ascii=False) + "\n")
                last = result
                levels = " · ".join(f"N{n} {rows([result])[0][2 + n]}" for n in range(1, 7))
                log.append(f"✅ **{label}**: {passed(result)} din {len(TASKS)} ({levels}), {result['speed']} tok/s, {result['minutes']} minute")
            except Exception as error:  # un model care nu merge nu îi oprește pe ceilalți
                log.append(f"❌ {label}: {friendly_error(error)[:250]}")
            finally:
                if not current:
                    _engine.unload_model()
            if STOP.is_set():
                break
        yield frame("⏹ Oprit. Modelul neterminat nu a fost salvat." if STOP.is_set() else "**Gata.** Rezultatele sunt salvate.")
    finally:
        work.release(mine)


def stop():
    STOP.set()
    return "⏹ Se oprește…"


def clear(session):
    from .confirmation import confirmed
    import gradio as gr
    if not confirmed(session, "teste_cod"):
        return gr.skip(), gr.skip(), gr.skip(), "⚠️ Apasă din nou în 15 s ca să ștergi definitiv rezultatele testelor de cod."
    FILE.unlink(missing_ok=True)
    return card(), rows(), details(), "Rezultatele testelor de cod au fost șterse."
