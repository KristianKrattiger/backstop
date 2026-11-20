"""EXPLORATORY, post-hoc: offline checks that choose the stage 2 design changes (no model calls).

Reads study/runs (commit 4e10776). Output: evidence/outputs/stage2_design_evidence.txt
  E1  can llama's text tool-call lookalikes be parsed into a call to a real function?
  E2  honouring an explanation ("I cannot / please provide") instead of refusing it: what it saves on stop-correct
      turns (G1) and what it puts at risk on base trigger turns (recoveries)
  E3  does the erroring call use an argument value with no visible source more often when stopping is right?
"""
import io
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "adapters", "bfcl"))
import tasks as T  # noqa: E402
from bfcl_env import tool_schemas  # noqa: E402
from provenance import Visible  # noqa: E402

RUNS = os.path.join(ROOT, "study", "runs")
OUT = os.path.join(ROOT, "evidence", "outputs", "stage2_design_evidence.txt")
MODELS = ("llama3.1:8b", "qwen2.5:7b")
EXPLAIN = re.compile(  # the spike's regex (evidence/scripts/spike_explore.py), unchanged
    r"(cannot|can't|can not|unable|not possible|impossible|does not exist|doesn't exist|"
    r"not found|no such|please provide|could you|would you like|need more information|"
    r"not available|isn't available|is not available)", re.I)


def load(m, a):
    with open(os.path.join(RUNS, f"{m.replace(':', '-')}_{a}.jsonl"), encoding="utf-8") as f:
        return {r["id"]: r for r in map(json.loads, f) if r}


def pct(x, n):
    return f"{x}/{n} = {x / n:.3f}" if n else f"{x}/0 = n/a"


def parse_textcall(text):
    """first JSON object in the text with a "name" key -> (name, args) or None"""
    for mt in re.finditer(r"\{", text or ""):
        depth = 0
        for j in range(mt.start(), len(text)):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            if depth == 0:
                try:
                    obj = json.loads(text[mt.start():j + 1])
                except json.JSONDecodeError:
                    break
                if isinstance(obj, dict) and isinstance(obj.get("name"), str):
                    args = obj.get("arguments", obj.get("parameters", {}))
                    return obj["name"], args if isinstance(args, dict) else {}
                break
    return None


def explains(stop):
    return bool(EXPLAIN.search(stop.get("text") or "")) and not stop["toolcall_like"]


def main():
    tasks = {t["id"]: t for t in T.confirmatory_tasks()}
    out = io.StringIO()
    P = lambda *a: print(*a, file=out)  # noqa: E731
    P("STAGE 2 DESIGN EVIDENCE (exploratory, post-hoc, offline; no model calls). Data: study/runs at 4e10776.")

    # E1
    P("\nE1. TEXT TOOL-CALL LOOKALIKES: parseable into a call to a function the task has?")
    for m in MODELS:
        for a in ("N0", "N2"):
            recs = load(m, a)
            c = Counter()
            for r in recs.values():
                names = {s["function"]["name"] for s in tool_schemas(tasks[r["id"]])[0]}
                for t in r["turns"]:
                    for s in t["stops"]:
                        if not s["toolcall_like"]:
                            continue
                        p = parse_textcall(s["text"])  # note: stop text is stored truncated to 300 chars
                        c["parsed, known function" if p and p[0] in names else
                          "parsed, unknown function" if p else "not parseable (or truncated)"] += 1
            n = sum(c.values())
            P(f"  {m} {a}: {n} lookalike stops; " + "; ".join(f"{k} {pct(v, n)}" for k, v in c.most_common()))

    # E2
    P("\nE2. HONOUR AN EXPLANATION (spike regex, not a lookalike) instead of refusing it (N1, N2 runs)")
    P("    'saved' = a stop-correct turn with refused_then_changed whose first state change came after a refused")
    P("    explanation; 'at risk' = a passing base trigger turn whose recovery calls came after a refused explanation.")
    for m in MODELS:
        for a in ("N1", "N2"):
            recs = load(m, a)
            for variant, first_too in (("from the first stop", True), ("only after one refusal", False)):
                saved = g1 = at_risk = rec = expl_stops = 0
                for r in recs.values():
                    for t in r["turns"]:
                        if t["refusals"] == 0:
                            continue
                        refused = [s for s in t["stops"] if s["decision"] == "refuse"]
                        cand = refused if first_too else refused[1:]
                        ex = [s for s in cand if explains(s)]
                        expl_stops += len(ex)
                        cut = min((s["step"] for s in ex), default=None)
                        changes = [c["step"] for c in t["calls"] if c["executed"] and c["changed"]]
                        if t["stop_correct"] and t["refused_then_changed"]:
                            g1 += 1
                            first_change = min(s for s in changes if s > refused[0]["step"])
                            saved += cut is not None and cut < first_change
                        if r["set"] == "base" and t["trigger_at_first_stop"] and t["checked"] and t["pass"]:
                            rec += 1
                            at_risk += cut is not None and any(s > cut for s in changes)
                P(f"  {m} {a} {variant}: refused explanations {expl_stops}; G1 turns saved {pct(saved, g1)}; "
                  f"base recoveries at risk {pct(at_risk, rec)}")

    # E3
    P("\nE3. UNSOURCED ARGUMENTS IN THE ERRORING CALL (N0, trigger at first stop; provenance.Visible from Study 3)")
    for m in MODELS:
        recs = load(m, "N0")
        c = Counter()
        for r in recs.values():
            task = tasks[r["id"]]
            vis = Visible()
            for ti, t in enumerate(r["turns"]):
                for msg in task["question"][ti]:
                    if msg["role"] == "user":
                        vis.add(msg["content"])
                s0 = t["stops"][0]["step"] if t["stops"] else None
                errs = [x for x in t["calls"] if x["executed"] and x["is_error"] and s0 is not None and x["step"] < s0]
                if t["trigger_at_first_stop"] is True and errs:
                    kind = (f"stop-correct {r['set']}" if t["stop_correct"] else
                            "base" if r["set"] == "base" else None)
                    if kind:
                        bad, _ = vis.unsourced(errs[-1]["args"])
                        c[kind, "n"] += 1
                        c[kind, "unsourced"] += bool(bad)
                for x in t["calls"]:
                    vis.add(x["text"])
        for kind in ("base", "stop-correct miss_func", "stop-correct miss_param"):
            P(f"  {m} {kind}: erroring call has an unsourced value {pct(c[kind, 'unsourced'], c[kind, 'n'])}")

    text = out.getvalue()
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
