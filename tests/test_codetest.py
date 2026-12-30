"""Cele 12 sarcini de cod: soluțiile corecte trec toate probele, cele greșite nu; rularea și salvarea rezultatelor."""
import json
import threading

import pytest

from hflab import codetest, sandbox

GOOD = {
"vocale": "def numara_vocale(text):\n    return sum(c in 'aăâeiîou' for c in text.lower())",
"duplicate": "def fara_duplicate(lista):\n    out = []\n    for x in lista:\n        if x not in out:\n            out.append(x)\n    return out",
"roman": """def roman(n):
    if not 1 <= n <= 3999:
        raise ValueError(n)
    out = ''
    for v, s in zip((1000,900,500,400,100,90,50,40,10,9,5,4,1), 'M CM D CD C XC L XL X IX V IV I'.split()):
        while n >= v:
            out += s; n -= v
    return out""",
"comprima": """import re
from itertools import groupby
def comprima(text):
    out = ''
    for c, g in groupby(text):
        n = len(list(g)); out += c + (str(n) if n > 1 else '')
    return out
def extinde(text):
    return ''.join(c * int(n or 1) for c, n in re.findall(r'(\\D)(\\d*)', text))""",
"intervale": """def uneste(intervale):
    out = []
    for a, b in sorted(intervale):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out""",
"paranteze": """def echilibrat(text):
    stack, i, inside = [], 0, False
    while i < len(text):
        c = text[i]
        if inside:
            if c == '\\\\':
                i += 1
            elif c == '"':
                inside = False
        elif c == '"':
            inside = True
        elif c in '([{':
            stack.append(c)
        elif c in ')]}':
            if not stack or '([{'.index(stack.pop()) != ')]}'.index(c):
                return False
        i += 1
    return not stack and not inside""",
"calculator": """import re
def calculeaza(expresie):
    toks, pos = [], 0
    while pos < len(expresie):
        if expresie[pos].isspace():
            pos += 1; continue
        m = re.compile(r'\\d+\\.?\\d*|\\.\\d+|[-+*/()]').match(expresie, pos)
        if not m: raise ValueError(expresie)
        toks.append(m[0]); pos = m.end()
    toks.append('')
    p = [0]
    def factor():
        t = toks[p[0]]; p[0] += 1
        if t in ('-', '+'):
            v = factor(); return -v if t == '-' else v
        if t == '(':
            v = suma()
            if toks[p[0]] != ')': raise ValueError(expresie)
            p[0] += 1; return v
        if not t or t in '*/)': raise ValueError(expresie)
        return float(t)
    def produs():
        v = factor()
        while toks[p[0]] in ('*', '/'):
            o = toks[p[0]]; p[0] += 1; w = factor()
            v = v * w if o == '*' else v / w
        return v
    def suma():
        v = produs()
        while toks[p[0]] in ('+', '-'):
            o = toks[p[0]]; p[0] += 1; w = produs()
            v = v + w if o == '+' else v - w
        return v
    v = suma()
    if toks[p[0]]: raise ValueError(expresie)
    return v""",
"memorie": """from collections import OrderedDict
class Memorie:
    def __init__(self, capacitate):
        if capacitate < 1: raise ValueError(capacitate)
        self.c, self.d = capacitate, OrderedDict()
    def pune(self, k, v):
        self.d[k] = v; self.d.move_to_end(k)
        if len(self.d) > self.c: self.d.popitem(last=False)
    def ia(self, k):
        if k not in self.d: return None
        self.d.move_to_end(k); return self.d[k]
    def chei(self): return list(self.d)
    def __len__(self): return len(self.d)""",
"labirint": """from collections import deque
def drum(harta):
    s = next((i, r.index('S')) for i, r in enumerate(harta) if 'S' in r)
    q, seen = deque([(s, frozenset(), 0)]), {(s, frozenset())}
    while q:
        (i, j), k, n = q.popleft()
        if harta[i][j] == 'E': return n
        for a, b in ((i+1, j), (i-1, j), (i, j+1), (i, j-1)):
            if 0 <= a < len(harta) and 0 <= b < len(harta[0]) and harta[a][b] != '#':
                c, h = harta[a][b], k
                if c in 'ABCDF' and c.lower() not in k: continue
                if c in 'abcdef': h = k | {c}
                if ((a, b), h) not in seen:
                    seen.add(((a, b), h)); q.append(((a, b), h, n + 1))
    return -1""",
"sudoku": """def sudoku(tabla):
    t = [r[:] for r in tabla]
    R, C, B = ([set() for _ in range(9)] for _ in range(3))
    empty = []
    for i in range(9):
        for j in range(9):
            v = t[i][j]
            if not v: empty.append((i, j)); continue
            b = i//3*3 + j//3
            if v in R[i] or v in C[j] or v in B[b]: return None
            R[i].add(v); C[j].add(v); B[b].add(v)
    def go():
        if not empty: return True
        best = min(range(len(empty)), key=lambda k: 9 - len(R[empty[k][0]] | C[empty[k][1]] | B[empty[k][0]//3*3 + empty[k][1]//3]))
        i, j = empty.pop(best); b = i//3*3 + j//3
        for v in set(range(1, 10)) - R[i] - C[j] - B[b]:
            t[i][j] = v; R[i].add(v); C[j].add(v); B[b].add(v)
            if go(): return True
            R[i].discard(v); C[j].discard(v); B[b].discard(v)
        t[i][j] = 0; empty.insert(best, (i, j)); return False
    return t if go() else None""",
"tipar": """def potriveste(tipar, text):
    p = [0]
    def alt():
        out = [seq()]
        while p[0] < len(tipar) and tipar[p[0]] == '|':
            p[0] += 1; out.append(seq())
        return ('alt', out)
    def seq():
        out = []
        while p[0] < len(tipar) and tipar[p[0]] not in '|)':
            a = atom()
            while p[0] < len(tipar) and tipar[p[0]] in '*+?':
                a = (tipar[p[0]], a); p[0] += 1
            out.append(a)
        return ('seq', out)
    def atom():
        c = tipar[p[0]]; p[0] += 1
        if c == '(':
            r = alt(); p[0] += 1; return r
        if c == '.': return ('set', lambda x: True)
        if c == '\\\\':
            c = tipar[p[0]]; p[0] += 1
            return ('set', lambda x: x == c)
        if c == '[':
            neg = tipar[p[0]] == '^'; p[0] += neg
            items = []
            while tipar[p[0]] != ']':
                a = tipar[p[0]]; p[0] += 1
                if tipar[p[0]] == '-' and tipar[p[0] + 1] != ']':
                    items.append((a, tipar[p[0] + 1])); p[0] += 2
                else:
                    items.append((a, a))
            p[0] += 1
            return ('set', lambda x: any(a <= x <= b for a, b in items) != neg)
        return ('set', lambda x: x == c)
    def go(node, at):
        k, v = node
        if k == 'set': return {i + 1 for i in at if i < len(text) and v(text[i])}
        if k == 'seq':
            for n in v: at = go(n, at)
            return at
        if k == 'alt': return set().union(*(go(n, at) for n in v))
        if k == '?': return at | go(v, at)
        out = set(at) if k == '*' else go(v, at)
        new = out
        while new:
            new = go(v, new) - out; out = out | new
        return out
    return len(text) in go(alt(), {0})""",
"interpretor": """import re
class Iesire(Exception): pass
def ruleaza(program):
    lines = [l.split('#')[0].strip() for l in program.splitlines()]
    lines = [l for l in lines if l]
    def block(i):
        out = []
        while i < len(lines) and lines[i] not in ('gata', 'altfel'):
            w = lines[i].split()
            if w[0] in ('daca', 'cat_timp', 'functie'):
                body, j = block(i + 1); other = []
                if j < len(lines) and lines[j] == 'altfel': other, j = block(j + 1)
                out.append((w[0], lines[i][len(w[0]):], body, other)); i = j + 1
            else:
                out.append((w[0], lines[i], None, None)); i += 1
        return out, i
    shown, funcs = [], {}
    def value(src, env):
        t = re.findall(r'\\d+|\\w+|[<>=!]=|[-+*/%<>(),]', src) + ['']; p = [0]
        def nxt(): p[0] += 1; return t[p[0] - 1]
        def unary():
            c = nxt()
            if c == '-': return -unary()
            if c == '(':
                v = level(0); nxt(); return v
            if c.isdigit(): return int(c)
            if t[p[0]] == '(':
                nxt(); args = []
                while t[p[0]] != ')':
                    args.append(level(0))
                    if t[p[0]] == ',': nxt()
                nxt()
                if c not in funcs: raise NameError(c)
                names, body = funcs[c]
                try: execute(body, dict(zip(names, args)))
                except Iesire as e: return e.args[0]
                return 0
            if c not in env: raise NameError(c)
            return env[c]
        ops = [('<', '<=', '>', '>=', '==', '!='), ('+', '-'), ('*', '/', '%')]
        def level(n):
            if n == 3: return unary()
            a = level(n + 1)
            while t[p[0]] in ops[n]:
                o = nxt(); b = level(n + 1)
                if o == '+': a = a + b
                elif o == '-': a = a - b
                elif o == '*': a = a * b
                elif o == '/': a = a // b
                elif o == '%': a = a % b
                else: a = int({'<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b, '==': a == b, '!=': a != b}[o])
            return a
        return level(0)
    def execute(body, env):
        for k, src, inner, other in body:
            if k == 'daca': execute(inner if value(src, env) else other, env)
            elif k == 'cat_timp':
                while value(src, env): execute(inner, env)
            elif k == 'functie':
                w = src.split(); funcs[w[0]] = (w[1:], inner)
            elif k == 'scrie': shown.append(value(src[5:], env))
            elif k == 'intoarce': raise Iesire(value(src[8:], env))
            else:
                name, e = src.split('=', 1); env[name.strip()] = value(e, env)
    execute(block(0)[0], {})
    return shown""",
}
needs_box = pytest.mark.skipif(not sandbox.ready(), reason="bubblewrap lipsește")


def test_two_tasks_on_each_level():
    assert [t[0] for t in codetest.TASKS] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6]
    assert {t[1] for t in codetest.TASKS} == set(GOOD)


@needs_box
@pytest.mark.parametrize("task", codetest.TASKS, ids=lambda t: t[1])
def test_correct_solution_passes_every_check(task):
    good, total, why, _ = codetest.grade(task, f"Iată:\n```python\n{GOOD[task[1]]}\n```\nGata.")
    assert (good, why) == (total, "")


@needs_box
def test_wrong_answers_are_explained():
    task = {t[1]: t for t in codetest.TASKS}
    grade = codetest.grade
    assert grade(task["roman"], "")[2] == "nu a scris cod"
    assert "Python valid" in grade(task["roman"], "```python\ndef roman(n)\n```")[2]
    assert "interzis" in grade(task["calculator"], "```python\ndef calculeaza(x):\n    return eval(x)\n```")[2]
    assert grade(task["tipar"], "```python\nimport re\ndef potriveste(a, b):\n    return bool(re.fullmatch(a, b))\n```")[0] == 0
    good, total, why, _ = grade(task["vocale"], "```python\ndef numara_vocale(t):\n    return 0\n```")
    assert 0 < good < total and "a întors 0" in why
    # nu poate păcăli testul afișând singur rezultatul sau închizând programul
    assert grade(task["vocale"], "```python\nimport os\ndef numara_vocale(t):\n    print('da')\n    os._exit(0)\n```")[0] == 0
    assert codetest.extract("```python\ndef roman(n): pass\n```\nsau\n```python\nprint(1)\n```", "roman").startswith("def roman")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setattr(codetest, "FILE", tmp_path / "teste.jsonl")
    monkeypatch.setattr(codetest.sandbox, "ready", lambda: True)
    monkeypatch.setattr(codetest.work, "NOW", {"who": "", "night": None})
    monkeypatch.setattr(codetest.work, "load", lambda name, s: 1.0 if name != "stricat" else (_ for _ in ()).throw(RuntimeError("nu încape")))
    monkeypatch.setattr(codetest._engine, "unload_model", lambda *a, **k: None)
    monkeypatch.setattr(codetest, "grade", lambda t, a: (len(codetest.checks(t)[1]) if t[0] < 4 else 0, len(codetest.checks(t)[1]), "", a))
    monkeypatch.setattr(codetest.work, "ask", lambda q, n, t, s, stop=None: ("cod", 20.0))
    codetest.STOP.clear()


def test_run_saves_and_ranks(lab):
    out = list(codetest.run(["stricat", "bun.gguf"], (0,) * 5))[-1]
    assert "nu încape" in out[3] and "6 din 12" in out[3] and out[3].rstrip().endswith("salvate.")
    saved = codetest.load()
    assert len(saved) == 1 and saved[0]["pc"] and codetest.rows()[0][2:9] == ["6/12", "2/2", "2/2", "2/2", "0/2", "0/2", "0/2"]
    assert out[0].count('data-ok="1"') == 6 and len(out[2]) == 12 and not codetest.work.NOW["who"]


def test_stop_does_not_save_a_partial_result(lab, monkeypatch):
    monkeypatch.setattr(codetest.work, "ask", lambda *a, **k: (codetest.STOP.set(), ("", 0))[1])
    out = list(codetest.run(["a", "b"], (0,) * 5))[-1]
    assert "Oprit" in out[3] and not codetest.load() and not codetest.work.NOW["who"]


def test_a_long_answer_is_cut(monkeypatch):
    monkeypatch.setattr(codetest, "LIMIT", 0)
    monkeypatch.setattr(codetest.work, "ask", lambda q, n, t, s, stop=None: ("x", 1) if stop.wait(5) else pytest.fail("nu s-a oprit"))
    codetest.STOP.clear()
    assert codetest._ask(codetest.TASKS[0])[2] is True


def test_damaged_history_is_ignored(lab):
    codetest.FILE.write_text('{"model": "x"}\nstricat\n' + json.dumps({"model": "y", "tasks": [], "date": "", "speed": 0, "minutes": 0}) + "\n")
    assert [d["model"] for d in codetest.load()] == ["y"]
    assert threading.active_count() < 50


def test_night_queue_runs_the_code_tests(lab, tmp_path, monkeypatch):
    from hflab import night
    monkeypatch.setattr(night, "STORE", tmp_path / "coada.json")
    assert "Pus în coada" in night.add_code(["bun.gguf"], 0, 0, 0, 0, 0)
    job = night.load()["jobs"][0]
    assert "6 din 12" in night.execute(job) and len(codetest.load()) == 1
    with pytest.raises(RuntimeError, match="nu încape"):
        night.execute({**job, "args": {**job["args"], "models": ["stricat"]}})
