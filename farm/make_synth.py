"""Synthetic puzzles for a seconds-long smoke test of the farm (no competition data involved).

    python3 -m farm.make_synth /tmp/synth
    python3 -m farm.cli --puzzles /tmp/synth/puzzles.csv --base /tmp/synth/submission.csv --minutes 1 --slice 0/2 --out /tmp/synth/out
"""
import csv
import json
import os
import sys


def main(dest):
    os.makedirs(dest, exist_ok=True)
    rows, sub = [], []
    for n in range(1, 13):
        starts, targets, limit = [n, n + 1], list(range(2 * n, 2 * n + 6)), 10 ** 6
        rows.append({"id": "scored_%04d" % n, "starting_values": json.dumps(starts), "targets": json.dumps(targets),
                     "value_limit": limit, "registers": 48})
        prog = [["/", 0, 0, 5], ["+", 5, 5, 6]]  # r5 = 1, r6 = 2; then r6 += 1 up to each target
        cur = 2
        for t in targets:
            while cur < t:
                prog.append(["+", 6, 5, 6])
                cur += 1
        sub.append({"id": "scored_%04d" % n, "program": json.dumps(prog)})
    with open(os.path.join(dest, "puzzles.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(dest, "submission.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "program"])
        w.writeheader()
        w.writerows(sub)
    print("synth ok:", dest)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/synth")
