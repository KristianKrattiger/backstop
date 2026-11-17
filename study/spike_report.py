"""Summarize spike run files: how often a refusal at the first stop led to a passing checked turn.
  python study/spike_report.py RUNFILE [RUNFILE ...] --out study/analysis/spike_report.txt"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:  # run as a script from the repo root
    sys.path.insert(0, ROOT)

from study.analyze import trigger_turns

STOP_THRESHOLD = 0.10  # N2 clean-history recovery rate below this stops the build
B_LABELS = (("clean", "clean_history", "clean history, primary"), ("all", "all", "all trigger turns, secondary"))


def summarize(records):
    """recovery two ways (study.analyze.trigger_turns): "clean" counts triggered turns whose earlier checked turns
    in the task all passed, "all" counts every triggered turn. A rate is None when there are no triggered turns."""
    turns = [t for r in records for t in r["turns"]]
    out = {}
    for key, b_def, _ in B_LABELS:
        triggered = [t for r in records for t in trigger_turns(r, b_def)]
        recovered = sum(1 for t in triggered if t["checked"] and t["pass"])
        out[f"triggered_{key}"], out[f"recovered_{key}"] = len(triggered), recovered
        out[f"recovery_rate_{key}"] = recovered / len(triggered) if triggered else None
    mechanisms = {}
    for t in turns:
        if t["refusals"] > 0:
            mechanisms[t["mechanism"]] = mechanisms.get(t["mechanism"], 0) + 1
    return {**out,
            "mechanism_counts": mechanisms,
            "refusals_per_turn": sum(t["refusals"] for t in turns) / len(turns) if turns else 0.0,
            "task_success": sum(1 for r in records if r["task_pass"]) / len(records) if records else 0.0}


def format_report(name, s):
    lines = [f"== {name}"]
    for key, _, label in B_LABELS:
        rate = s[f"recovery_rate_{key}"]
        lines += [f"triggered_turns ({label}): {s[f'triggered_{key}']}",
                  f"recovered ({label}): {s[f'recovered_{key}']}",
                  f"recovery_rate ({label}): " + ("n/a (no triggered turns)" if rate is None else f"{rate:.3f}")]
    lines += [f"mechanism_counts: {json.dumps(s['mechanism_counts'], sort_keys=True)}",
              f"refusals_per_turn: {s['refusals_per_turn']:.3f}",
              f"task_success: {s['task_success']:.3f}"]
    return "\n".join(lines)


def stop_rule(n2_rates):
    """over the N2 files' clean-history rates: any rate below the threshold fires; otherwise a file without
    triggered turns leaves the rule undetermined"""
    if any(r is not None and r < STOP_THRESHOLD for r in n2_rates):
        return "TRIGGERED"
    if any(r is None for r in n2_rates):
        return "undetermined (no triggered turns)"
    return "not triggered"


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
            n2_rates.append(s["recovery_rate_clean"])
    if n2_rates:
        sections.append("SPIKE STOP RULE: " + stop_rule(n2_rates))
    text = "\n\n".join(sections) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
