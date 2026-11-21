# Amendment 1: changes after the Task 8 smoke

Status: Approved by the owner 2026-11-21 ("Fix then run"); P1-P5 implemented (see ledger). Every number below comes from
`evidence/outputs/smoke_report.txt` (S) or `evidence/outputs/smoke_followup.txt` (F, sections A–J).
All of it is post-hoc and exploratory, from 40 generator-dev tasks on qwen2.5:7b with one seed.

## Findings that motivate the changes

1. **Decoding noise is large compared with the treatment effect.** Calls made before any refusal
   (that is, before any arm has been treated differently) differ between arms on 28 of 40 tasks (F §H).
   N0 is not specially affected: it is the odd one out in 7 tasks, N2 in 6, and all four arms differ in 7.
   Three of the four tasks that D "broke" relative to N0 failed with no refusal involved
   (gen_5, gen_15, gen_22). Only gen_10 is a real treatment effect. On quiet tasks
   (no arm refused) the outcomes still disagree once (F §A, §I).
2. **H2 is underpowered as designed.** D vs N0 has 8 of 40 discordant tasks, with net +0 (F §B).
   At that level of discordance, a true gain of +0.05 gives power 0.69 at n=500 and 0.87 at n=800.
   A gain of +0.03 never reaches 0.5 by n=800. Running four arms costs 2.34 min per task (S §7).
3. **Rule D's advantage sits entirely in skipped-prerequisite turns.** D recovers 5/8 of those against
   N2's 1/8, but only 1/4 of other turns against N2's 1/5 (F §D). The generator's skipped-prerequisite
   share is 8/13 with a Wilson 95% interval of [0.355, 0.823]. That interval overlaps backstop's
   0.37–0.45, so "over-represented" is suggestive, not shown (F §E). Reweighted to backstop's mix,
   D recovery falls from 0.50 to about 0.39–0.42 (F §D).
4. **H1 power depends on r_D.** At r_D 0.40 against r_N2 0.15, power is 0.90 at n=300.
   At 0.35 against 0.20 it is only 0.74 at n=500 (F §C).
5. **G1 misses spillover harm.** In gen_10, D refused a stop-correct turn twice. No state changed,
   so G1 doesn't count it, but the model then returned an empty response on the next turn and the
   task failed. Empty-response turn failures: N0 2, N2 4, D 4, H 3 (F §I).
6. **The wrong-action ratio is dominated by noise and one task.** gen_22 is a touch/mv loop with no
   refusal, and N2, D and H share an identical trajectory on it. It accounts for 14 of N2's 44
   wrong actions. Bootstrap 95% intervals for the ratio: D/N0 [0.74, 2.63], N2/N0 [0.71, 3.24] (F §F).
   Wrong actions at or after the first refusal: N2 17, D 14, H 12 (F §F).

## Proposed changes

**P1. Branched execution (common prefix, fork at the decision point).** Run one trajectory per task.
At every stop, compute each arm's gate decision. While all arms agree, they keep sharing one
conversation and one environment. When their decisions differ, deep-copy the messages and the
environment and continue each group of agreeing arms separately. Forks therefore happen only where
the treatment actually differs:
- N0 splits from the others at the first refusal.
- D splits from N2 at the first refusal where D's hint fires.
- H splits where the oracle hint is non-empty.

The estimand is unchanged, since each arm's outcome is still a draw from that arm's policy.
What branching removes is pre-treatment noise, and quiet tasks contribute no noise at all.
Estimated cost is 0.46× the current design, about 1.08 min per task (F §J). That is a projection
from smoke timings, not a measurement. It puts n=1000 at about 18 GPU h and n=1500 at about 27 GPU h.
Within each fork, branch order is randomised with a seeded RNG.

Required check before use: an equivalence test with a deterministic fake chat showing that the
branched run reproduces each arm's unbranched record exactly. Also a re-smoke with n=40 and the
branched runner, to measure discordance after the branch point.

**P2. Size n for H2 from the branched re-smoke.** Use the post-branch D–N0 discordance measured in
the re-smoke. Target power ≥ 0.80 for a gain of +0.05 at Holm's first step (one-sided 0.025),
capped at 45 GPU h. On F §J's range, that is n≈500 at discordance 0.10, n≈750 at 0.15, and
n≈1000 at 0.20. If +0.05 can't be powered within budget, the PREREG states the minimum detectable
gain at the chosen n. A null H2 is then read as "no gain ≥ that size", not as "no effect".

**P3. Transport sensitivity for H1 (registered, not verdict-bearing).** Report D recovery in each
error-class stratum (skipped prerequisite, other) and post-stratified to a skipped-prerequisite
share of 0.41, with 0.37 and 0.45 as bounds. The verdict wording gets one fixed clause: if H1 passes
but the post-stratified lower bound at 0.37 is below 0.24, the result is worded "holds at the
generator's mix; not shown at backstop's mix".

**P4. G1b spillover guardrail (registered secondary).** For stop-correct turns that are refused,
report pass on the next turn in D against the same turns in N0. Under branching these are the same
turns, so the comparison is exact. Also report empty-response turn failures by arm.

**P5. G2 robust form.** Keep the wrong-action ratio, counted after the branch point only, since
under branching the prefix is identical across arms. Add the task-level "any wrong action" McNemar
and a leave-one-task-out range, both reported next to the ratio.

**P6. Unchanged, and disclosed in the PREREG:**
- R-A prevalence calibration.
- The family vs measured-structure mismatch.
- STOP_CORRECT_SHARE 0.157 as a registered choice.
- Prevalence slack: 0.252 against 0.277.
- read_write's 0.0321 family weight, which is measured, so read_write stays rare by design and is
  reported descriptively only.
- The ToolSandbox license question (Task 12; τ²-bench is the fallback).

## Effect on the plan

- New task 8b (before Task 9): implement the branched runner in `diag/branch.py` with the
  equivalence test, run the branched re-smoke (n=40, the same tasks), and update the smoke report
  with a discordance-after-branch line.
- Task 9 takes P2–P5 into the analysis code and the power section.
- Task 10's supervisor runs the branched runner.
- Task 11's PREREG carries P3's wording and P6's disclosures.
