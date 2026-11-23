"""Exploratory Task 12 Step 1: Model tool-calling smoke test (adapted from backstop/study/smoke.py).

Tests candidate 7-9B Ollama models in fixed pre-specified order on the first 10 tasks of
`pools/generator_dev.jsonl` (arm N0, seed 1) and selects the first `--need` distinct model
families that pass backstop's exact tool-calling criteria:
  - >= 8 of 10 tasks with at least one executed structured tool call in turn 0
  - text tool-call lookalikes <= 10% of all stops (exact: lookalikes * 10 <= stops)

Exploratory infrastructure; touches no frozen files and no test-split tasks.
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diag.loop import run_task_d  # noqa: E402
from study.runlib import check_ollama  # noqa: E402
from study.smoke import load_tasks  # noqa: E402

MIN_TURN0_EXECUTED = 8        # backstop/study/smoke.py verbatim
MAX_LOOKALIKE_SHARE = 0.10    # backstop/study/smoke.py verbatim

# Candidate order from spec §5.6 (Mistral, Gemma, Granite, plus earlier pulled 7-9B families)
DEFAULT_CANDIDATES = [
    ("mistral", "mistral:7b"),
    ("granite", "granite3.3:8b"),
    ("granite", "granite3.1-dense:8b"),
    ("glm4", "glm4:9b"),
    ("command-r", "command-r7b:latest"),
    ("mistral", "ministral-3:8b"),
    ("gemma", "gemma4:e4b"),
    ("granite", "granite4.2:8b"),
    ("hermes", "hermes3:8b"),
]


def passes(records):
    """Exact rule from backstop/study/smoke.py."""
    turn0 = sum(1 for r in records
                if any(c.get("executed") for t in r["turns"] if t["turn"] == 0 for c in t["calls"]))
    stops = sum(len(t["stops"]) for r in records for t in r["turns"])
    lookalikes = sum(r["text_toolcall_like"] for r in records)
    call_failed = sum(1 for r in records for t in r["turns"] if t.get("end_reason") == "call_failed")
    n_pass = sum(1 for r in records if r["task_pass"])
    share = lookalikes / stops if stops else 0.0
    ok = (len(records) >= MIN_TURN0_EXECUTED and call_failed == 0
          and turn0 >= MIN_TURN0_EXECUTED and (stops == 0 or lookalikes * 10 <= stops))
    return ok, {"turn0_executed": turn0, "records": len(records), "stops": stops,
                "lookalikes": lookalikes, "lookalike_share": share,
                "call_failed_turns": call_failed, "task_pass": n_pass}


def verdict_line(model, ok, d):
    return (f"{'PASS' if ok else 'FAIL'} {model}: turn-0 executed call in {d['turn0_executed']}/{d['records']} tasks "
            f"(need >= {MIN_TURN0_EXECUTED}), lookalikes {d['lookalikes']}/{d['stops']} stops "
            f"(share {d['lookalike_share']:.3f}, max {MAX_LOOKALIKE_SHARE:.2f}), "
            f"call_failed_turns={d['call_failed_turns']}, N0_pass={d['task_pass']}/{d['records']}")


def slug(model):
    return model.replace(":", "-")


def run_candidate(model, tasks, out_dir, seed=1, retries=2):
    out_path = os.path.join(out_dir, f"{slug(model)}_N0.jsonl")
    records = []
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
    done_ids = {r["id"] for r in records}
    check_ollama(model)
    for idx, task in enumerate(tasks, 1):
        if task["id"] in done_ids:
            continue
        rec = None
        for attempt in range(retries + 1):
            t0 = time.monotonic()
            rec = run_task_d(task, "N0", model, seed)
            rec["elapsed_s"] = round(time.monotonic() - t0, 2)
            rec["attempts"] = attempt + 1
            failed = [t["turn"] for t in rec["turns"] if t.get("end_reason") == "call_failed"]
            if not failed:
                break
            print(f"  [{model}] {idx}/{len(tasks)} {task['id']} call_failed turns={failed} (attempt {attempt+1}/{retries+1})",
                  flush=True)
        with open(out_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        records.append(rec)
        t0_exec = any(c.get("executed") for t in rec["turns"] if t["turn"] == 0 for c in t["calls"])
        print(f"  [{model}] {idx}/{len(tasks)} {task['id']} pass={rec['task_pass']} "
              f"t0_exec={t0_exec} lookalikes={rec['text_toolcall_like']} {rec['elapsed_s']:.1f}s", flush=True)
    return records


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pool", default=os.path.join(ROOT, "pools", "generator_dev.jsonl"))
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--need", type=int, default=2, help="stop once this many distinct families pass")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "extension", "smoke"))
    a = ap.parse_args(argv)

    os.makedirs(a.out_dir, exist_ok=True)
    tasks = load_tasks(a.pool, a.limit)
    selected = []
    passed_families = set()
    report_lines = [
        "EXPLORATORY MODEL SELECTION SMOKE TEST (Task 12 Step 1; backstop/study/smoke.py rules)",
        f"Pool: {os.path.relpath(a.pool, ROOT)} (first {len(tasks)} tasks, dev split, arm N0, seed {a.seed})",
        f"Rule: turn-0 executed call >= {MIN_TURN0_EXECUTED}/{len(tasks)}, lookalike share <= {MAX_LOOKALIKE_SHARE:.2f}, 0 call_failed turns.",
        f"Candidate order: {[m for _, m in DEFAULT_CANDIDATES]}",
        "",
    ]

    for family, model in DEFAULT_CANDIDATES:
        if len(selected) >= a.need:
            report_lines.append(f"SKIP {model}: already selected {a.need} passing families ({selected})")
            continue
        if family in passed_families:
            report_lines.append(f"SKIP {model}: family {family!r} already passed")
            continue
        print(f"=== Testing {model} (family={family}) ===", flush=True)
        try:
            recs = run_candidate(model, tasks, a.out_dir, seed=a.seed)
            ok, d = passes(recs)
            line = verdict_line(model, ok, d)
        except Exception as e:
            ok = False
            line = f"FAIL {model}: {type(e).__name__}: {e}"
        print(line, flush=True)
        report_lines.append(line)
        if ok:
            passed_families.add(family)
            selected.append(model)

    report_lines.append("")
    report_lines.append(f"SELECTED ({len(selected)}/{a.need}): {selected}")
    report = "\n".join(report_lines) + "\n"
    rep_path = os.path.join(a.out_dir, "model_smoke_report.txt")
    with open(rep_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(report)
    print("\n" + report, end="", flush=True)


if __name__ == "__main__":
    main()
