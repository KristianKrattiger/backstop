"""Summarize spike run files: how often a refusal at the first stop led to a passing checked turn.
  python study/spike_report.py RUNFILE [RUNFILE ...] --out study/analysis/spike_report.txt"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # run as a script from the repo root
    sys.path.insert(0, ROOT)

STOP_THRESHOLD = 0.10  # N2 recovery_rate below this stops the build


def summarize(records):
    turns = [t for r in records for t in r["turns"]]
    triggered = [t for t in turns if t["trigger_at_first_stop"] is True]
    recovered = sum(1 for t in triggered if t["checked"] and t["pass"])
    mechanisms = {}
    for t in turns:
        if t["refusals"] > 0:
            mechanisms[t["mechanism"]] = mechanisms.get(t["mechanism"], 0) + 1
    return {
        "triggered_turns": len(triggered),
        "recovered": recovered,
        "recovery_rate": recovered / len(triggered) if triggered else 0.0,
        "mechanism_counts": mechanisms,
        "refusals_per_turn": sum(t["refusals"] for t in turns) / len(turns) if turns else 0.0,
        "task_success": sum(1 for r in records if r["task_pass"]) / len(records) if records else 0.0,
    }


def format_report(name, s):
    lines = [f"== {name}",
             f"triggered_turns: {s['triggered_turns']}",
             f"recovered: {s['recovered']}",
             f"recovery_rate: {s['recovery_rate']:.3f}"
             + ("  (no triggered turns; rate reported as 0.0)" if not s["triggered_turns"] else ""),
             f"mechanism_counts: {json.dumps(s['mechanism_counts'], sort_keys=True)}",
             f"refusals_per_turn: {s['refusals_per_turn']:.3f}",
             f"task_success: {s['task_success']:.3f}"]
    return "\n".join(lines)


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runfiles", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sections, n2_rates = [], []
    for path in a.runfiles:
        records = load(path)
        s = summarize(records)
        sections.append(format_report(path, s))
        if any(r["arm"] == "N2" for r in records):  # N2 is identified by the records, not the filename
            n2_rates.append(s["recovery_rate"])
    if n2_rates:
        fired = any(rate < STOP_THRESHOLD for rate in n2_rates)
        sections.append("SPIKE STOP RULE: " + ("TRIGGERED" if fired else "not triggered"))
    text = "\n\n".join(sections) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
