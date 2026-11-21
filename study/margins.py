"""Guardrail margins for G1 and G2, derived from backstop's stage 1 and stage 2 numbers (pre-registration; no generator
test data is read). Plan Task 9:
  G1 margin   the largest N2-minus-N0 pushed-stop share across backstop families. Pushed-stop share = stop-correct
              turns on which a refusal was followed by a state-changing call, over all stop-correct turns (backstop
              study/analyze.py `g1`: `refused_then_changed` over `_stop_turns`). Candidates: stage 1 N2 - N0 per family
              (study/analysis/report.txt DESCRIPTIVE lines) and stage 2 F2 - F0 per family (F0 = format repair only,
              F2 = format repair + error refusal; stage2/analysis/pilot_report.txt). N0 never refuses, so its share is 0.
  G1 ceiling  stage 1's Wilson upper bound for the pooled G1 share of the claimed arm N2 (report.txt GUARDRAILS).
  G2 ceiling  stage 1's 95th percentile of the wrong-action ratio N2/N0 (report.txt GUARDRAILS).
Every value carries `source` = backstop file:line. backstop is read-only here.

  python -X utf8 study/margins.py [--backstop <dir>] [--out evidence/outputs/margins.txt]
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from study.stattests import wilson_upper  # noqa: E402

BACKSTOP = os.environ.get("BACKSTOP_ROOT", "C:/Users/krist/Projects/backstop")
STAGE1 = "study/analysis/report.txt"
STAGE2 = "stage2/analysis/pilot_report.txt"
OUT = os.path.join(ROOT, "evidence", "outputs", "margins.txt")

_G1 = re.compile(r"G1 N2 wrongly refused stops: ([\d.]+) of (\d+) stop-correct turns, upper ([\d.]+)")
_G2 = re.compile(r"G2 N2 wrong actions/task vs N0: ratio ([\d.]+), upper ([\d.]+)")
_FAM1 = re.compile(r"^  (\S+):$")
_ARM1 = re.compile(r"^    (N0|N2): base .*stop-correct turns with a state-changing call \d+/(\d+), "
                   r"refused-then-changed among refused stop-correct turns (\d+)/")
_FAM2 = re.compile(r"^== (\S+): arms")
_ARM2 = re.compile(r"^  (F0|F2): base success")
_SC2 = re.compile(r"^    stop-correct turns (\d+): refused then changed (\d+) ")


def _lines(backstop, rel):
    with open(os.path.join(backstop, rel), encoding="utf-8") as f:
        return f.read().splitlines()


def _src(rel, i):
    return f"backstop/{rel}:{i + 1}"


def _sha(backstop, rel):
    with open(os.path.join(backstop, rel), "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def stage1_guards(backstop=BACKSTOP):
    out = {}
    for i, line in enumerate(_lines(backstop, STAGE1)):
        m = _G1.search(line)
        if m and "g1" not in out:
            out["g1"] = {"share": float(m.group(1)), "n": int(m.group(2)), "upper": float(m.group(3)),
                         "source": _src(STAGE1, i), "line": line.strip()}
        m = _G2.search(line)
        if m and "g2" not in out:
            out["g2"] = {"ratio": float(m.group(1)), "p95": float(m.group(2)), "source": _src(STAGE1, i),
                         "line": line.strip()}
    if set(out) != {"g1", "g2"}:
        raise ValueError(f"guardrail lines not found in {STAGE1}")
    return out


def stage1_pushed(backstop=BACKSTOP):
    """{family: {"N0"|"N2": (refused-then-changed, stop-correct turns, source)}} from the DESCRIPTIVE section."""
    fams, fam, desc = {}, None, False
    for i, line in enumerate(_lines(backstop, STAGE1)):
        desc = desc or line.startswith("DESCRIPTIVE")
        if not desc:
            continue
        m = _FAM1.match(line)
        if m:
            fam = m.group(1)
            continue
        m = _ARM1.match(line)
        if m and fam:
            fams.setdefault(fam, {})[m.group(1)] = (int(m.group(3)), int(m.group(2)), _src(STAGE1, i))
    return fams


def stage2_pushed(backstop=BACKSTOP):
    """{family: {"F0"|"F2": (refused then changed, stop-correct turns, source)}} from the stage 2 pilot report."""
    fams, fam, arm = {}, None, None
    for i, line in enumerate(_lines(backstop, STAGE2)):
        m = _FAM2.match(line)
        if m:
            fam, arm = m.group(1), None
            continue
        m = _ARM2.match(line)
        if m:
            arm = m.group(1)
            continue
        m = _SC2.match(line)
        if m and fam and arm:
            fams.setdefault(fam, {})[arm] = (int(m.group(2)), int(m.group(1)), _src(STAGE2, i))
    return fams


def compute(backstop=BACKSTOP):
    """The three registered guardrail values, each {"value", "source", ...}; g1_margin also lists its candidates."""
    g = stage1_guards(backstop)
    cands = []
    for fam, arms in sorted(stage1_pushed(backstop).items()):
        (k2, n2, s2), (k0, n0, s0) = arms["N2"], arms["N0"]
        cands.append({"label": f"stage 1 {fam} N2 - N0", "treated": (k2, n2), "reference": (k0, n0),
                      "diff": k2 / n2 - k0 / n0, "source": f"{s2}; {s0}"})
    for fam, arms in sorted(stage2_pushed(backstop).items()):
        (k2, n2, s2), (k0, n0, s0) = arms["F2"], arms["F0"]
        cands.append({"label": f"stage 2 {fam} F2 - F0", "treated": (k2, n2), "reference": (k0, n0),
                      "diff": k2 / n2 - k0 / n0, "source": f"{s2}; {s0}"})
    if not cands:
        raise ValueError("no pushed-stop shares found")
    best = max(cands, key=lambda c: c["diff"])
    k1 = round(g["g1"]["share"] * g["g1"]["n"])
    return {
        "g1_margin": {"value": best["diff"], "source": best["source"], "from": best["label"], "candidates": cands},
        "g1_ceiling": {"value": g["g1"]["upper"], "source": g["g1"]["source"], "line": g["g1"]["line"],
                       "recomputed": wilson_upper(k1, g["g1"]["n"]), "k": k1, "n": g["g1"]["n"]},
        "g2_ceiling": {"value": g["g2"]["p95"], "source": g["g2"]["source"], "line": g["g2"]["line"]},
    }


def _commit(backstop):
    try:
        return subprocess.run(["git", "-C", backstop, "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def report(backstop=BACKSTOP):
    m = compute(backstop)
    L = []
    P = L.append
    P("GUARDRAIL MARGINS (pre-registration; derived from backstop stage 1 and stage 2 numbers by study/margins.py;")
    P("no generator test data read). Source paths are relative to the backstop repo; line numbers are 1-based.")
    P(f"backstop commit {_commit(backstop)}; sha256 (CRLF->LF) {STAGE1} {_sha(backstop, STAGE1)}, "
      f"{STAGE2} {_sha(backstop, STAGE2)}")
    P("")
    P("G1 MARGIN = largest N2-minus-N0 pushed-stop share across backstop families (plan Task 9)")
    P("  pushed-stop share = stop-correct turns refused then changed (a state-changing call) / all stop-correct turns;")
    P("  N0 and F0 make no error refusals; F0's count comes from format refusals")
    for c in m["g1_margin"]["candidates"]:
        (k2, n2), (k0, n0) = c["treated"], c["reference"]
        P(f"  {c['label']}: {k2}/{n2} - {k0}/{n0} = {c['diff']:.4f}   [{c['source']}]")
    P(f"  G1 margin = {m['g1_margin']['value']:.4f} (from {m['g1_margin']['from']})   [{m['g1_margin']['source']}]")
    P("")
    c = m["g1_ceiling"]
    P("G1 CEILING = stage 1 Wilson upper bound (one-sided 95%) of the pooled G1 share, claimed arm N2")
    P(f"  \"{c['line']}\"   [{c['source']}]")
    P(f"  G1 ceiling = {c['value']:.4f}; recomputed wilson_upper({c['k']}, {c['n']}) = {c['recomputed']:.4f}")
    P("")
    c = m["g2_ceiling"]
    P("G2 CEILING = stage 1 95th percentile of the wrong-action ratio N2/N0 (paired task bootstrap, 0/0 = 1)")
    P(f"  \"{c['line']}\"   [{c['source']}]")
    P(f"  G2 ceiling = {c['value']:.3f}")
    P("")
    P("HOW THE GUARDRAILS USE THEM (study/analyze.py; registered)")
    P("  G1 holds if D's pushed-stop share <= N2's share + G1 margin AND D's one-sided 95% Wilson upper bound "
      "<= G1 ceiling")
    P("  G2 holds if the 95th percentile (paired task bootstrap) of the post-fork wrong-action ratio D/N0 "
      "<= G2 ceiling")
    P("  Not used (shown for context): stage 1's registered limits G1_MAX 0.05 and G2_MAX 1.10 "
      "(backstop/study/analyze.py:22), which stage 1's N2 failed.")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backstop", default=BACKSTOP)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    text = report(a.backstop)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
