# santa2026-engines

Search farm for the Kaggle competition *Santa 2026 – The Elf Calculator*: find strictly shorter
straight-line programs than the current merged best, verified by an independent referee (`farm/common.py::replay`).

- `farm/` – worker (`cli.py`), engine wrappers (`engines.py`), referee, Kaggle input fetch (`fetch.sh`).
- `third_party/` – the public Apache-2.0 engine bundles the farm drives, unchanged:
  `atakan_optimizers/` (Atakan Aldemir) and `wangjakie_strategies/` (Wang Jakie), each with its `NOTICE.md`,
  plus goodpjw2008's driver scripts. Every other program in those bundles keeps its author's terms.
- `.github/workflows/farm.yml` – GitHub Actions farm: one job per slice, up to 20 in parallel.

Competition data is never stored here: `farm/fetch.sh` pulls `puzzles.csv`, the current best programs,
the seed bank and the program-pool history at run time through the Kaggle API, so the repository secret
`KAGGLE_API_TOKEN` (contents of your `kaggle.json`, or `username:key`) is required; the account must have
accepted the competition rules.

Set the secret once (the token never goes through chat):

    gh secret set KAGGLE_API_TOKEN --repo AlfredChaos/santa2026-engines < ~/Downloads/kaggle.json

Run one farm round (N slices, M minutes each):

    gh workflow run farm.yml -f slices=10 -f minutes=170 -f seed=1
    gh run watch   # then: gh run download -p 'farm-slice-*'

Each slice uploads `improvements.jsonl.gz` (shorter programs), `archive.jsonl.gz` (equal-length alternative
programs, usable as seeds for later rounds) and `summary.json`.

Locally: `farm/fetch.sh data && python3 -m farm.cli --puzzles data/puzzles.csv --base data/base/submission.csv --seeds data/base/seeds.jsonl.gz --minutes 30 --slice 0/1`
