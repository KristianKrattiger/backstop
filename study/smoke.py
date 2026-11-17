"""Model smoke test: can a model make structured tool calls? Judges N0 smoke run files, one verdict per model.
  python study/smoke.py RUNFILE [RUNFILE ...] [--out study/analysis/smoke_report.txt]"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # run as a script from the repo root
    sys.path.insert(0, ROOT)

MIN_TURN0_EXECUTED = 8        # of the 10 smoke tasks
MAX_LOOKALIKE_SHARE = 0.10    # text tool-call lookalikes as a share of all stops (0.0 when there are no stops)


def passes(records):
    """(verdict, details). Pass: >= 8 tasks with an executed call in turn 0 and lookalikes <= 10% of stops."""
    turn0 = sum(1 for r in records
                if any(c.get("executed") for t in r["turns"] if t["turn"] == 0 for c in t["calls"]))
    stops = sum(len(t["stops"]) for r in records for t in r["turns"])
    lookalikes = sum(r["text_toolcall_like"] for r in records)
    share = lookalikes / stops if stops else 0.0
    ok = turn0 >= MIN_TURN0_EXECUTED and (stops == 0 or lookalikes * 10 <= stops)  # exact: no float edge at 10%
    return ok, {"turn0_executed": turn0, "records": len(records), "stops": stops,
                "lookalikes": lookalikes, "lookalike_share": share}


def verdict_line(model, ok, d):
    return (f"{'PASS' if ok else 'FAIL'} {model}: turn-0 executed call in {d['turn0_executed']}/{d['records']} tasks "
            f"(need >= {MIN_TURN0_EXECUTED}), lookalikes {d['lookalikes']}/{d['stops']} stops "
            f"(share {d['lookalike_share']:.3f}, max {MAX_LOOKALIKE_SHARE:.2f})")


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runfiles", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    by_model = {}
    for path in a.runfiles:
        for r in load(path):
            by_model.setdefault(r["model"], []).append(r)
    text = "".join(verdict_line(m, *passes(rs)) + "\n" for m, rs in by_model.items())
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
