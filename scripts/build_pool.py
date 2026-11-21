"""Build a task pool from generator seeds (exploratory until registration).

    python scripts/build_pool.py --seeds dev --k 3000 --out pools/generator_dev.jsonl
    python scripts/build_pool.py --seeds test --commit <registration sha> --k N --out pools/test.jsonl

- dev: seeds from study.seeds.DEV_SEEDS in order, until k valid unique tasks are in hand.
- test: the k seeds study.seeds.draw_test_seeds(commit, k) chooses (only after registration).
Each seed's family is drawn from gen/mix.py MIX. Writes the tasks as JSON lines (sorted keys, LF) and a report
next to them (<out>.report.json).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gen.generate import build_pool  # noqa: E402
from study.seeds import DEV_SEEDS, draw_test_seeds  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", choices=("dev", "test"), required=True)
    ap.add_argument("--commit", help="registration commit sha (test seeds only)")
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.seeds == "dev":
        pool, rep = build_pool(DEV_SEEDS, want=args.k)
        if len(pool) < args.k:
            raise SystemExit(f"DEV_SEEDS ran out at {len(pool)} valid tasks")
    else:
        if not args.commit:
            raise SystemExit("--seeds test needs --commit")
        pool, rep = build_pool(draw_test_seeds(args.commit, args.k))
    rep = {"seed_source": args.seeds, "commit": args.commit, "k": args.k, **rep}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        for t in pool:
            f.write(json.dumps(t, sort_keys=True) + "\n")
    with open(args.out + ".report.json", "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rep, indent=2) + "\n")
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
