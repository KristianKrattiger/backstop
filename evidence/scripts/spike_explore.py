"""Exploratory look at the spike runs (qwen2.5:7b, 50 pilot tasks, N0/N1/N2).

Not part of any registered analysis. Answers the wording / refusal-budget questions:
- paired task outcomes N1 vs N0, N2 vs N0, N2 vs N1
- per-task runtime per arm
- for nudged trigger turns: how many refusals were used, and what the reply after each
  refusal looked like (explanation of why it cannot be done vs. silent stop)

Usage: python evidence/scripts/spike_explore.py > evidence/outputs/spike_explore.txt
"""
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPIKE = ROOT / "study" / "spike"
ARMS = ["N0", "N1", "N2"]

# A reply "explains" when it says the thing cannot be done / does not exist / asks for info.
EXPLAIN = re.compile(
    r"(cannot|can't|can not|unable|not possible|impossible|does not exist|doesn't exist|"
    r"not found|no such|please provide|could you|would you like|need more information|"
    r"not available|isn't available|is not available)",
    re.I,
)


def load(arm):
    return {r["id"]: r for r in map(json.loads, (SPIKE / f"qwen2.5-7b_{arm}.jsonl").open(encoding="utf-8"))}


data = {a: load(a) for a in ARMS}
ids = sorted(data["N0"])

print("== Paired task success (b = first arm passes only, c = second arm passes only)")
for x, y in [("N0", "N1"), ("N0", "N2"), ("N1", "N2")]:
    b = sum(data[x][i]["task_pass"] and not data[y][i]["task_pass"] for i in ids)
    c = sum(data[y][i]["task_pass"] and not data[x][i]["task_pass"] for i in ids)
    px = sum(data[x][i]["task_pass"] for i in ids)
    py = sum(data[y][i]["task_pass"] for i in ids)
    print(f"{x} {px}/50 vs {y} {py}/50: {x}-only {b}, {y}-only {c}")

print("\n== Runtime (from spike_run.log cumulative seconds at 50/50)")
log = (SPIKE / "spike_run.log").read_text(encoding="utf-8").splitlines()
for a in ARMS:
    last = [l for l in log if l.startswith(f"[qwen2.5:7b {a}] 50/50")]
    if last:
        s = int(re.search(r"(\d+)s$", last[0]).group(1))
        print(f"{a}: {s}s total, {s / 50:.1f}s per task")

print("\n== Nudged trigger turns (trigger_at_first_stop, refusals > 0)")
for a in ["N1", "N2"]:
    turns = [t for r in data[a].values() for t in r["turns"] if t.get("trigger_at_first_stop") and t["refusals"] > 0]
    print(f"\n-- {a}: {len(turns)} turns")
    print("refusals used:", dict(Counter(t["refusals"] for t in turns)))
    print("mechanism:", dict(Counter(t["mechanism"] for t in turns)))
    # stops after a refusal: index >= 1 in stops[]
    after = []
    for t in turns:
        st = t["stops"]
        for k in range(1, len(st)):
            after.append((t, k, st[k]))
    expl = [s for _, _, s in after if EXPLAIN.search(s.get("text") or "")]
    print(f"stop attempts after a refusal: {len(after)}; reading as an explanation (regex): {len(expl)}")
    refused_expl = [s for s in expl if s["decision"] == "refuse"]
    print(f"  of those explanations, refused again: {len(refused_expl)}")
    # turns that ended at the budget: final stop accepted with reason budget
    reasons = Counter(s["reason"] for t in turns for s in t["stops"])
    print("stop reasons across these turns:", dict(reasons))
    # pass rate by refusals used
    for n in sorted({t["refusals"] for t in turns}):
        g = [t for t in turns if t["refusals"] == n]
        print(f"  refusals={n}: {len(g)} turns, passed {sum(bool(t['pass']) for t in g)}")

print("\n== Sample N2 replies to a refusal that read as explanations (first 8, text[:200])")
n = 0
for r in data["N2"].values():
    for t in r["turns"]:
        if not (t.get("trigger_at_first_stop") and t["refusals"] > 0):
            continue
        for k, s in enumerate(t["stops"]):
            if k >= 1 and EXPLAIN.search(s.get("text") or "") and n < 8:
                n += 1
                print(f"[{r['id']} t{t['turn']} stop{k} {s['decision']}/{s['reason']}] {(s.get('text') or '')[:200]!r}")

print("\n== What a refusal budget of 1 would have lost (passing nudged turns with executed calls after the 2nd stop)")
for a in ["N1", "N2"]:
    lost = 0
    passed2 = 0
    for r in data[a].values():
        for t in r["turns"]:
            if not (t.get("trigger_at_first_stop") and t["refusals"] == 2 and t["pass"]):
                continue
            passed2 += 1
            s2 = t["stops"][1]["step"]
            if any(c["executed"] and c["step"] > s2 for c in t["calls"]):
                lost += 1
    print(f"{a}: passing turns that used 2 refusals {passed2}; with calls after the 2nd refused stop {lost}")
