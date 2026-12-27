"""Puzzle loading and the official-semantics referee (shared by all engines).

A puzzle is (starts, targets, limit, registers); a program is a list of ["op", i, j, d] with op in + - * /.
replay() returns the program length when every rule holds, else None:
  * every result is a positive integer <= limit, division exact, subtraction may not go below 1
  * a register may be read only after it was written (the starting values sit in 0..k-1)
  * every target must appear in some register at some moment, starting state included
  * at most 4096 instructions
"""
import ast
import csv


def load_puzzles(path):
    """puzzles.csv -> {id: (starts, sorted unique targets, limit, registers)}"""
    P = {}
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        P[r["id"]] = (
            [int(x) for x in ast.literal_eval(r["starting_values"])],
            sorted(set(int(x) for x in ast.literal_eval(r["targets"]))),
            int(r["value_limit"]),
            int(r["registers"]),
        )
    return P


def replay(puz, prog):
    st, tg, L, R = puz
    if not isinstance(prog, list) or len(prog) > 4096:
        return None
    regs = list(st) + [None] * (R - len(st))
    need = set(tg) - set(st)
    for ins in prog:
        if not (isinstance(ins, (list, tuple)) and len(ins) == 4):
            return None
        op, i, j, d = ins
        if not (type(i) is int and type(j) is int and type(d) is int and 0 <= i < R and 0 <= j < R and 0 <= d < R):
            return None
        a, b = regs[i], regs[j]
        if a is None or b is None:
            return None
        if op == "+":
            v = a + b
        elif op == "-":
            v = a - b
        elif op == "*":
            v = a * b
        elif op == "/":
            if b == 0 or a % b:
                return None
            v = a // b
        else:
            return None
        if not 1 <= v <= L:
            return None
        regs[d] = v
        need.discard(v)
    return len(prog) if not need else None


def load_submission(path, P):
    """id,program CSV -> {id: program}; keeps only programs that replay."""
    S = {}
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        k = r.get("id")
        if k in P:
            try:
                prog = json_loads(r["program"])
            except Exception:
                continue
            if replay(P[k], prog) == len(prog):
                S[k] = prog
    return S


def json_loads(s):
    import json
    return json.loads(s)


def write_submission(path, programs):
    import json
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for k, pr in programs.items():
            cell = json.dumps(pr, separators=(",", ":"))
            assert len(cell.encode()) <= 131072, k
            w.writerow([k, cell])
