"""Engine wrappers: compile the third-party C++ engines and talk their line protocols.

Protocols follow goodpjw2008's public drivers (wj_driver.py / atakan_driver.py, Apache-2.0 dataset
"santa-2026-dag-lns-programs"); every returned program is replayed by the referee before it counts.

WJ seeded strategy (one job):
    line 1: <limit> <registers> <rounds> 0 <seed>
    line 2: <n_start> <starts...>
    line 3: <n_targets> <targets...>            (sorted, unique)
    line 4: <n_tapes>                            then per tape: <len> and its instructions "op x y d"
    batch = first line <n_jobs>, then the jobs. Output: one line per job: <len> op x y d op x y d ...
Atakan frontier (one case):
    line 1: <pid> <limit> <n_start> <n_targets> <n_prog>
    line 2: starts ; line 3: targets ; then instructions "op x y d"
    args: 8 4200 9 10 9 <salt> 1500   (one of the three settings used by schedule17)
    Output per case: <pid> <n> <stats...> then n instruction lines.
"""
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WJ = {"wj_anneal_diverse": "third_party/wangjakie_strategies/anneal_seeded.cpp",
      "wj_incremental_diverse": "third_party/wangjakie_strategies/incremental_seeded.cpp"}
AK = {"ak_frontier": "third_party/atakan_optimizers/elf_multiplier_frontier.cpp"}
AK_SETTINGS = ["8 4200 9 10 9 {salt} 1500", "14 8000 12 13 9 {salt} 3000", "8 4200 9 10 13 {salt} 1500"]


def compile_engines(bindir="/tmp/farm-bin"):
    """g++ -O3 all engines; returns {name: exe or None}."""
    os.makedirs(bindir, exist_ok=True)
    out = {}
    for group in (WJ, AK):
        for name, rel in group.items():
            src = os.path.join(ROOT, rel)
            exe = os.path.join(bindir, name)
            if os.path.exists(exe) and os.path.getmtime(exe) >= os.path.getmtime(src):
                out[name] = exe
                continue
            cc = subprocess.run(["g++", "-O3", "-march=native", "-std=c++17", "-pthread",
                                 "-I", os.path.dirname(src), "-o", exe, src],
                                capture_output=True, text=True)
            out[name] = exe if cc.returncode == 0 else None
            if cc.returncode != 0:
                print("compile failed", name, cc.stderr[-400:])
    return out


class Engines:
    def __init__(self, P, replay, bins, log=print):
        self.P, self.replay, self.bins, self.log = P, replay, bins, log
        self.stats = {"done": 0, "fail": 0, "skip": 0}

    # ---- Wang Jakie strategies
    def wj(self, name, k, rounds, seed, tapes, timeout):
        st, tg, L, R = self.P[k]
        rows = ["%d %d %d 0 %d" % (L, R, rounds, seed % 2**32),
                " ".join(map(str, (len(st), *st))), " ".join(map(str, (len(tg), *tg))), str(len(tapes))]
        for t in tapes:
            rows.append(str(len(t)))
            rows += ["%s %d %d %d" % tuple(x) for x in t]
        r = subprocess.run([self.bins[name]], input="\n".join(["1"] + rows) + "\n",
                           capture_output=True, text=True, timeout=timeout)
        progs = []
        for line in r.stdout.splitlines():
            tok = line.split()
            if len(tok) < 5 or (len(tok) - 1) % 4:
                continue
            progs.append([[tok[i], int(tok[i + 1]), int(tok[i + 2]), int(tok[i + 3])] for i in range(1, len(tok), 4)])
        return progs

    # ---- Atakan multiplier frontier
    def ak(self, k, setting, salt, timeout):
        st, tg, L, R = self.P[k]
        prog = self.base[k]
        case = "\n".join(["%s %d %d %d %d" % (k, L, len(st), len(tg), len(prog)), " ".join(map(str, st)),
                          " ".join(map(str, tg))] + ["%s %d %d %d" % tuple(x) for x in prog])
        argv = [self.bins["ak_frontier"], *setting.format(salt=salt).split()]
        r = subprocess.run(argv, input=case + "\n", capture_output=True, text=True, timeout=timeout)
        lines = r.stdout.splitlines()
        progs, pos = [], 0
        while pos < len(lines):
            h = lines[pos].split()
            pos += 1
            if len(h) < 2:
                continue
            pid, n = h[0], int(h[1])
            if pos + n > len(lines):
                break
            progs.append([[x[0], int(x[1]), int(x[2]), int(x[3])] for x in (l.split() for l in lines[pos:pos + n])])
            pos += n
        return [p for p in progs if p]

    def run(self, jobs, deadline):
        """jobs: list of callables; up to 4 in parallel; unstarted jobs are skipped once deadline passed."""
        def work(job):
            if time.time() > deadline:
                self.stats["skip"] += 1
                return
            try:
                job()
                self.stats["done"] += 1
            except subprocess.TimeoutExpired:
                self.stats["fail"] += 1
            except Exception as e:  # engine crash must not stop the farm
                self.stats["fail"] += 1
                self.log("ERR %s: %s" % (getattr(job, "__name__", "job"), str(e)[:160]))
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(work, jobs))
