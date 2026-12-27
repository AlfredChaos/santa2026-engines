""" santa2026 farm worker: fresh-program re-search over a slice of the puzzles.

    python -m farm.cli --puzzles data/puzzles.csv --base base/submission.csv --seeds base/seeds.jsonl.gz \
        --cuts data/cuts.csv --minutes 180 --seed 7 --slice 0/10 --out out

Writes out/improvements.jsonl.gz (strictly shorter, referee-validated programs), out/archive.jsonl.gz
(equal-length distinct programs, useful as later seeds) and out/summary.json.
Schedule (port of goodpjw2008's schedule17/20):
  1. fresh pass: puzzles whose public best changed in the last HOT days -> Atakan frontier x3 settings +
     both WJ diverse strategies at 4k rounds, from the best and from up to 8 near-length alternative programs;
  2. breadth: every puzzle of this slice, 4k rounds, both WJ strategies (one from an alternative lineage),
     one Atakan pass;
  3. deep: 20k rounds on the 10 hottest puzzles, if time remains.
"""
import argparse
import csv
import datetime
import gzip
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from farm.common import load_puzzles, load_submission, replay  # noqa: E402
from farm.engines import Engines, compile_engines, AK_SETTINGS  # noqa: E402

WJ_SEED_SLACK = 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puzzles", required=True)
    ap.add_argument("--base", required=True, help="id,program CSV with the current best programs")
    ap.add_argument("--seeds", default="", help="jsonl.gz seed bank: {k, len, src, p}")
    ap.add_argument("--cuts", default="", help="program pool cuts.csv (id, day, len0, len1, ...)")
    ap.add_argument("--lens", default="", help="program pool lens_history.csv (per-day best lengths)")
    ap.add_argument("--minutes", type=float, default=180)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--slice", default="all", help="i/n: this worker takes the i-th of n parts of the breadth order")
    ap.add_argument("--out", default="out")
    ap.add_argument("--hot-days", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    T0 = time.time()
    DEADLINE = T0 + a.minutes * 60
    LOG = []

    def log(s):
        s = "[%6.0fs] %s" % (time.time() - T0, s)
        LOG.append(s)
        print(s, flush=True)

    P = load_puzzles(a.puzzles)
    BEST = load_submission(a.base, P)
    if len(BEST) != len(P):
        missing = [k for k in P if k not in BEST]
        raise SystemExit("base submission incomplete: %d missing (%s...)" % (len(missing), missing[:3]))
    log("puzzles %d | base total %d | slice %s | seed %d | %.0f min" % (len(P), sum(map(len, BEST.values())), a.slice, a.seed, a.minutes))
    SEEDS = {k: [] for k in P}
    if a.seeds and os.path.exists(a.seeds):
        with gzip.open(a.seeds, "rt", encoding="utf-8") as f:
            for ln in f:
                r = json.loads(ln)
                if r["k"] in P and len(r["p"]) <= len(BEST[r["k"]]) + 12:
                    SEEDS[r["k"]].append(r["p"])
        log("seeds %d" % sum(map(len, SEEDS.values())))
    # ---- hot list
    today = datetime.date.today()
    hot = []
    if a.cuts and os.path.exists(a.cuts):
        for r in csv.DictReader(open(a.cuts, encoding="utf-8-sig")):
            try:
                d = datetime.date.fromisoformat(r["day"].strip())
            except Exception:
                continue
            if (today - d).days <= a.hot_days and r["id"] in P:
                hot.append(r["id"])
        log("cuts: %d cuts in last %d days" % (len(hot), a.hot_days))
    if a.lens and os.path.exists(a.lens):
        rd = csv.reader(open(a.lens, encoding="utf-8-sig"))
        hdr = next(rd)
        days = [datetime.date.fromisoformat(h) for h in hdr[1:] if h[:2] == "20"]
        for row in rd:
            if row[0] not in P:
                continue
            vals = [int(x) if x.strip().lstrip("-").isdigit() else None for x in row[1:len(days) + 1]]
            recent = [v for v, d in zip(vals, days) if (today - d).days <= a.hot_days and v is not None]
            older = [v for v, d in zip(vals, days) if (today - d).days > a.hot_days and v is not None]
            if recent and older and min(recent) < min(older):
                hot.append(row[0])
    hot = [k for k in dict.fromkeys(hot) if k in BEST]
    log("hot puzzles: %d" % len(hot))
    # ---- engines
    bins = compile_engines()
    if any(v is None for v in bins.values()):
        raise SystemExit("engine compile failed: %s" % [k for k, v in bins.items() if v is None])
    rnd = random.Random(a.seed)
    FOUND, ARCH, IMPR = {}, {k: set() for k in P}, []
    KNOWN = {k: {json.dumps(p, separators=(",", ":")) for p in [BEST[k]] + SEEDS[k]} for k in P}

    class E(Engines):
        base = BEST

    eng = E(P, replay, bins, log)

    def accept(k, progs, tag):
        gain = 0
        for prog in progs:
            n = replay(P[k], prog)
            if n is None:
                continue
            cur = FOUND.get(k, BEST[k])
            if n < len(cur):
                FOUND[k] = prog
                IMPR.append((k, tag, len(BEST[k]), n))
                gain += len(cur) - n
                log("IMPROVED %s %d -> %d by %s" % (k, len(BEST[k]), n, tag))
            elif n <= len(BEST[k]) + 2:
                key = json.dumps(prog, separators=(",", ":"))
                if key not in KNOWN[k]:
                    KNOWN[k].add(key)
                    ARCH[k].add(key)
        return gain

    def alt_seeds(k):
        bk = json.dumps(BEST[k], separators=(",", ":"))
        c = [p for p in SEEDS[k] if len(p) <= len(BEST[k]) + WJ_SEED_SLACK and json.dumps(p, separators=(",", ":")) != bk]
        rnd.shuffle(c)
        return c[:8]

    def wj_job(name, k, rounds, variant):
        tapes = [BEST[k]] + alt_seeds(k)
        if variant and len(tapes) > 1:
            alt = rnd.choice(tapes[1:])
            tapes = [alt] + [t for t in tapes if t is not alt]
        accept(k, eng.wj(name, k, rounds, rnd.randrange(1, 2**31), tapes, timeout=max(300, rounds // 8)), name)

    def ak_job(k, setting):
        accept(k, eng.ak(k, setting, rnd.randrange(1, 2**31), timeout=600), "ak_frontier")

    def fresh_pass(tag):
        if not hot:
            return
        R = max(1, min(8, 18 // len(hot)))
        jobs = [(lambda k=k, s=s: ak_job(k, s)) for s in AK_SETTINGS for _ in range(R) for k in hot]
        jobs += [(lambda n=n, k=k, r=r: wj_job(n, k, 4000, True)) for n in ("wj_anneal_diverse", "wj_incremental_diverse") for r in range(R) for k in hot]
        eng.run(jobs, DEADLINE)
        log("%s fresh pass %d hot x%d: %s" % (tag, len(hot), R, eng.stats))

    rank = {k: i for i, k in enumerate(hot)}
    order = sorted(P, key=lambda k: (rank.get(k, 10**6), abs(len(BEST[k]) - 120)))
    if a.slice != "all":
        i, n = (int(x) for x in a.slice.split("/"))
        order = order[i::n]
    log("breadth slice: %d puzzles" % len(order))
    fresh_pass("A")
    cycle = 0
    while time.time() < DEADLINE:
        for i in range(0, len(order), 40):
            if time.time() > DEADLINE:
                break
            sl = order[i:i + 40]
            jobs = [(lambda n=n, k=k: wj_job(n, k, 4000, True)) for n in ("wj_anneal_diverse", "wj_incremental_diverse") for k in sl]
            jobs += [(lambda k=k: wj_job("wj_anneal_diverse", k, 4000, False)) for k in sl]
            jobs += [(lambda k=k, s=s: ak_job(k, s)) for j, k in enumerate(sl) for s in (AK_SETTINGS[j % 3],)]
            eng.run(jobs, DEADLINE)
            log("breadth 4k cycle %d %d-%d: %s | improved %d" % (cycle, i, i + len(sl), eng.stats, len(FOUND)))
            if time.time() > DEADLINE:
                break
            if (i // 40) % 4 == 3:
                fresh_pass("B%d.%d" % (cycle, i))
        deep = hot[:10]
        if deep:
            jobs = [(lambda n=n, k=k: wj_job(n, k, 20000, True)) for n in ("wj_anneal_diverse", "wj_incremental_diverse") for k in deep]
            eng.run(jobs, DEADLINE)
            log("deep 20k on %d hottest: %s | improved %d" % (len(deep), eng.stats, len(FOUND)))
        cycle += 1
        if eng.stats["skip"] > 0 and cycle >= 1:
            break
    total = sum(len(FOUND.get(k, BEST[k])) for k in P)
    summary = dict(seed=a.seed, slice=a.slice, minutes=a.minutes, improved=len(FOUND), gain=sum(len(BEST[k]) - len(FOUND[k]) for k in FOUND),
                   total=total, stats=eng.stats, archive=sum(len(v) for v in ARCH.values()), elapsed=round(time.time() - T0), log=LOG[-40:])
    with gzip.open(os.path.join(a.out, "improvements.jsonl.gz"), "wt", encoding="utf-8") as f:
        for k, p in FOUND.items():
            f.write(json.dumps({"k": k, "len": len(p), "p": p}, separators=(",", ":")) + "\n")
    with gzip.open(os.path.join(a.out, "archive.jsonl.gz"), "wt", encoding="utf-8") as f:
        for k, v in ARCH.items():
            for key in v:
                f.write(json.dumps({"k": k, "p": json.loads(key)}, separators=(",", ":")) + "\n")
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    log("DONE improved=%d gain=%d total=%d archive=%d" % (summary["improved"], summary["gain"], total, summary["archive"]))


if __name__ == "__main__":
    main()
