# backstop: planning notes

Started 2026-11-16. This file is the running record of what is known, what has been decided and by
whom, and what is still open. It is not the design doc; that gets written once the open questions
below are settled.

## Where this comes from

Latch Study 3 tested a provenance gate that blocks tool calls with unsourced argument values. The
gate cut wrong actions by 39 to 49% but cost task success, and the registered verdict was null.
Looking at why tasks fail in the no-check arm (A0) showed the gate was aimed at the small problem.

## Evidence (exploratory, in-sample, no registered test)

All numbers are from the Study 3 A0 run files for qwen2.5 7b and 14b (150 tasks each). Every number
below is in `evidence/outputs/`; the script that produced each file is in `evidence/scripts/` under
the same name.

| Finding | 7b | 14b | Source |
|---|---|---|---|
| Failed tasks whose first failing turn only missed required calls | 67% | 58% | `fail_tax.txt` |
| Failed tasks whose first failing turn had a wrong action and nothing missing | 7% | 6% | `fail_tax.txt` |
| Turns that stop with an unresolved tool error: share that fail | 95% (138/145) | 95% (110/116) | `fail_tax2.txt` |
| That signal firing on passing turns | 3% | 2% | `fail_tax2.txt` |
| Failing turns with no error and a confident reply (silent) | 37% | 33% | `fail_tax2.txt` |
| Task success now | 22.0% | 24.0% | `fail_tax3.txt` |
| Ceiling if every flagged turn recovered | 40.0% | 44.0% | `fail_tax3.txt` |
| Median model steps used in flagged turns (budget 20) | 1 | 1 | `fail_tax3.txt` |
| Provenance flags on executed calls that were wrong actions | 12% | 12% | `gate_improve1.txt` |
| Flagged credential or ID calls that changed state and were wrong | 6 of 6 | 6 of 7 | `gate_improve5.txt` |

Reading: the models mostly fail by stopping early after one tool error, and that is detectable at
the moment they stop. The provenance gate was right about 12% of the time on a failure type behind
6 to 7% of failed tasks.

## The idea

1. **Stop gate (core).** When the model tries to end a turn, a deterministic check runs. If a tool
   error is unresolved or no call was made, the stop is refused with specific feedback, a bounded
   number of times.
2. **Narrow action gate.** Block only invented credentials and IDs, the one slice of the Study 3
   gate that was almost always right.
3. **Controls.** No check; an instruction-only arm; a blanket "double-check" re-prompt on every stop.

Considered and dropped:
- Plan-then-execute with typed handles: targets the 6 to 7% problem again.
- Structured completion receipts: would reach the silent failures, but brings back the
  model-to-schema step that sank Latch.

## Known risks

- **Detection is not recovery.** The signal says a turn is failing. Whether a small model recovers
  when pushed, or flails and adds wrong actions, is untested.
- **The 150 confirmatory tasks are spent.** This idea was designed on them. A fair test needs tasks
  nobody has looked at.
- **The signal may be BFCL-specific.** "No call made" counts as failure there only because every
  checked turn expects a call. On tasks where asking the user is the right move, refusing the stop
  would be wrong.
- **A third of failing turns are silent.** This design does not see them.

## Decisions

| Date | Decision | Whose |
|---|---|---|
| 2026-11-16 | New project, separate from Latch, under `C:\Users\krist\Projects` | owner |
| 2026-11-16 | Working name `backstop`, lowercase like `assay` and `attest` | designer's call, open to change |
| 2026-11-16 | Evidence scripts and outputs copied here so they outlive the session scratchpad | designer's call |
| 2026-11-16 | The project is both a paper and a component that can slot into another architecture or adopt other tooling to become more powerful | owner |
| 2026-11-16 | Shape that follows: a small core that decides (accept the stop, or refuse it with feedback) and knows nothing about any framework, plus thin adapters. The paper's harness is one adapter. Checks plug in at three points: before a call runs, after its result, before the turn ends | designer's proposal, not yet confirmed |
| 2026-11-16 | The paper claims one thing, the stop gate. The plug-in points exist but ship with two checks only (stop gate, credential and ID gate), to avoid the sprawl of Latch's 15 operators | designer's proposal, not yet confirmed |

| 2026-11-16 | ~~First target to slot into: future grounded nodes for attest-type clients~~ Withdrawn 2026-11-17 | owner |
| 2026-11-16 | ~~Rule from attest: force another look, never a verdict~~ Superseded 2026-11-17 with the attest target; kept below as a measurement requirement | designer's proposal |
| 2026-11-17 | Focus is the findings: how small models behave as agents. The use case gets named after the results, not before. Self-use is out of scope for now | owner |
| 2026-11-17 | The test must include turns where stopping is the right answer, so wrongly refused stops are measured. Without that, "finishes more" cannot be told apart from "never stops". BFCL's missing-function and missing-parameter task sets are candidates | designer's proposal, not yet confirmed |
| 2026-11-17 | Research question: when a small model quits early, is it because it cannot do the next step, or because it does not try? Arms that separate these: a generic "keep going" nudge (tests persistence), targeted feedback naming the unresolved error (tests diagnosis), and no nudge. Every outcome is informative, so the paper does not depend on the gate winning | designer's proposal, not yet confirmed |

| 2026-11-17 | Models: 2 to 3 families at 7 to 8B (qwen plus others). Existing qwen 3b/14b data may be used for a size trend | owner |
| 2026-11-17 | 14B models are a later, conditional stage: run only if the 7 to 8B results go well, and aimed at the use case named after those results | owner |

| 2026-11-17 | Tasks: BFCL multi-turn for the first, confirmatory stage. `miss_func` and `miss_param` supply turns where stopping is correct. The new families are confirmatory; qwen arms are exploratory, because the trigger was designed on qwen base-task runs. Disclose the scenario overlap | owner (agreed to designer's option A) |
| 2026-11-17 | A fresh benchmark (τ-bench style) is the replication inside the conditional 14B stage | owner (agreed to designer's option C) |

| 2026-11-17 | All three outcomes are registered: (A) task success, (B) recovery on turns where the trigger fires, (C) targeted versus generic nudge. Guardrails: wrongly refused stops, wrong actions per task. Mechanism readout per nudged turn: recovered, same error repeated, different wrong action, stopped again | owner |
| 2026-11-17 | With three registered outcomes, multiplicity is corrected (Holm across outcomes and families). B is compared unpaired at turn level, clustered by task, because arms diverge after the first nudge | designer's call |

| 2026-11-17 | Build approach: new repo with a pure core plus adapters (not middleware in an agent framework, not Study 3's harness in place) | owner |
| 2026-11-17 | Design doc drafted: `docs/superpowers/specs/2026-11-17-backstop-design.md` | designer |
| 2026-11-17 | Design doc approved, with the thresholds: +8 points powered effect, 5-point margin on wrongly refused stops, 10% margin on wrong actions | owner ("yes") |
| 2026-11-17 | GPU budget read as the full scope (about 42 hours); miss sets sampled to 100 each only if runtime forces it | designer's reading of the owner's "yes"; open to correction |

| 2026-11-17 | Implementation plan written: `docs/superpowers/plans/2026-11-17-backstop.md`. Awaiting owner review and choice of execution method | designer |
| 2026-11-17 | Execution: subagent-driven | owner |

| 2026-11-17 | Spike done (qwen2.5:7b, 50 pilot tasks, exploratory): stop rule not triggered. `study/analysis/spike_report.txt`, `evidence/outputs/spike_explore.txt` | designer |
| 2026-11-17 | Nudge wording kept as piloted; refusal budget kept at 2 (a budget of 1 would have lost 4 of N2's 8 recoveries vs 3 of N1's 13). Disclosed cost: N2's "tell me why" exit is not honoured on the first explanation | owner ("agree with all") |
| 2026-11-17 | Miss sets sampled to 100 each (`MISS_SAMPLE = 100`): measured speeds put the full scope near 56 GPU hours; sampled is about 44. Stop-correct turns fall to 101 per set | owner |
| 2026-11-17 | Reading for "H2 and H4 hold, H1 does not": "mixed: both nudges help, ordering inconsistent" | owner (designer's suggested label) |
| 2026-11-17 | Recovery (B) primary = clean history; all trigger turns secondary | owner (confirmed designer's ruling) |
| 2026-11-17 | Smoke test: only llama3.1:8b passed of six candidates (mistral:7b, granite3.3:8b, command-r7b, granite3.1-dense:8b, glm4:9b failed). `study/analysis/smoke_report.txt` | designer |
| 2026-11-17 | qwen2.5:7b promoted to confirmatory beside llama3.1:8b (no second 7 to 9B family passed; llama alone would have power 0.45 at +8). In-sample trigger design on qwen is disclosed in the registration | owner (chose "try more, then qwen") |
| 2026-11-17 | Full miss sets (150 each, 153 stop-correct turns per set), superseding the 100-per-set sample: two models fit the budget | owner |
| 2026-11-17 | Registered: `study/PREREG.md`, commit e354615 | owner ("go") |
| 2026-11-19 | Confirmatory runs complete (3,600 task runs); run files committed before analysis (4e10776) | designer |
| 2026-11-19 | Result: reading "guardrail failed — gain not clean". H3 (targeted nudge raises recovery) holds; H1, H2, H4 fail; N2 fails both guardrails. `study/RESULTS.md` | registered analysis |
| open | Whether the conditional 14B stage runs, and in what form | owner |
| 2026-11-19 | Plan and build stage 2 design changes | owner ("plan and then execute design changes") |
| 2026-11-19 | Gate v2 = format repair (all arms) + explanation exit + wording v2; interleaved multi-seed runs; pilot arms F0, F2 on the 50 pilot scenarios. Dropped: exit only after one refusal, unsourced-value gate rule, silent execution of text calls, generic arm. `docs/superpowers/specs/2026-11-19-stage2-design.md` | designer's calls, from offline evidence |
| 2026-11-19 | qwen run-to-run variation: deterministic within a session (repeated task, interleaved with others), varies between sessions; not tool-call ids, not the preceding request; cause unidentified | designer (probe) |
| 2026-11-20 | Stage 2 pilot complete (1,200 task runs, exploratory); run files committed before the report (e8a8db3). Report `stage2/analysis/pilot_report.txt`. F2 vs F0: base success +0.02 llama (95% bootstrap 0.00 to +0.05), +0.04 qwen (+0.01 to +0.08); recovery 0.08→0.21 llama, 0.05→0.14 qwen; stop-correct turns refused then changed 24/200 llama (upper 0.163), 14/200 qwen (upper 0.106); wrong actions 1.82× llama, 1.25× qwen. Format repair turned 153 of 159 llama text calls into real calls without lifting success (0.06). Reading: gate v2 does not clear either guardrail in either family | designer (descriptive, no registered test) |
| 2026-11-20 | Why-analysis (exploratory): `evidence/outputs/why_gate.txt` (5d8576a). The signal is precise for "failing" but carries no information on fixable vs stop-correct (error text, stop text, and response to refusal all alike); per refused turn P(helps) about 0.15; an absorbing-failure model fits stage 1's task gains and needs per-turn recovery 0.24 to 0.33 for +8 points | designer |
| 2026-11-20 | Probes P1 (diagnosis oracle, arm H) and P2 (belief probe P(YES), arm Q) built in `probe/` and run on the first 100 tasks of each confirmatory set, seed 1 (~6 GPU h; full scope would be ~13) | owner ("yes build and run"); scope cut is the designer's call |
| 2026-11-20 | Probe result (exploratory): run files committed before the report (0e91be1); report `probe/analysis/probe_report.txt`. P2: P(YES) separates fixable from stop-correct turns at AUC 0.53 llama (95% 0.45 to 0.62; YES on 100% of both), 0.60 qwen (0.51 to 0.70); within fixable turns it predicts recovery (AUC 0.78 llama, 0.73 qwen). P1: naming the missing functions lifts paired recovery +0.09 llama (−0.01 to +0.19), +0.39 qwen (+0.22 to +0.56); qwen skipped-prerequisite turns 2/34 → 19/34 | designer (descriptive, no registered test) |
| 2026-11-21 | Write-up `docs/WHY.md` (why the gate fails, can't vs won't, why recovery is low, fitted model, probes; derived numbers in `evidence/outputs/why_writeup.txt`, 4da33e0). Corrects the 2026-11-20 why-analysis row: per refused turn P(helps) is 0.027–0.166 by model and arm (not "about 0.15"); the absorbing model fits llama but overpredicts qwen in-sample and both families on the pilot | owner (write-up spec); designer |

## Seam in the existing harness (2026-11-17)

- Study 3's loop (`study3/agent.py`, lines 116 to 119) ends a turn when the model replies without a
  tool call: `if not tcs: end_reason = "stop"; break`. The stop gate goes exactly there: inspect the
  turn so far, then either accept the stop or append feedback as a user message and continue.
- "Unresolved error" uses the simulator's `is_error` flag per call (`env.call(...).is_error`). Other
  systems need an adapter that supplies the same flag.
- The harness skips turns whose ground truth is empty (`checked = False`). In `miss_func` and
  `miss_param`, the turn where stopping is correct has empty ground truth, so BFCL's checker never
  scores it. The wrongly-refused-stop guardrail needs its own metric on those turns: did the gate
  refuse a stop there, and did the model then execute a state-changing call.
- The current `Env` loads base tasks only. `miss_func` withholds functions until a later turn
  (`missed_function` field); the adapter has to support that.

## Recon (2026-11-17)

- **Local models:** only `qwen2.5:3b`, `qwen2.5:7b`, `qwen2.5:14b` and `llama3.2:3b` are pulled. Other
  7 to 8B families need pulling. Each must pass a tool-calling smoke test before it counts.
- **GPU:** RTX 4070, 12 GB. A 14B model at Q4 (about 9 GB) fits, as in Study 3.
- **BFCL has no fresh multi-turn scenarios.** The other multi-turn sets are variants of the same 200
  base scenarios. Share whose first user turn is identical to a base task: long_context 197/200,
  miss_func 190/200, miss_param 121/200. The composite set is also derived and marked unused.
- What was in-sample: the omission finding and the trigger's precision, both for qwen on the base
  tasks. What was never measured anywhere: whether any nudge makes a model recover.

## Target system (what was found, 2026-11-16; target withdrawn 2026-11-17, kept for when the use case is named)

- None of the owner's systems has a model-driven tool loop today. `assay`, `attest`, `receipts` and
  `sear-demo` are single-pass: a model proposes or a rule decides, a deterministic check verifies,
  and the result is a ledger or a refusal. The closest existing stop decision is the "continue?"
  field in `GIN/gin/assay_proposer/slots.py`.
- `attest` uses no model. Rules compare tagged claims to export rows and give backed, gap or
  unchecked. Its README states that unchecked is a finding, and that a false backed is the error the
  rules are built to refuse.
- Consequence for backstop: in an attest-type node, stopping without a verdict is often correct. A
  gate that pushes the model to keep going until it produces an answer would push toward false
  backed.

## Anti-goals

- **Winning by never stopping.** A higher completion rate that comes from refusing legitimate stops,
  or from pressuring the model into answers the evidence does not support, is a failure even if the
  benchmark score rises.
- **A paper that only works if the intervention wins.** Latch's claims depended on the gate beating
  a baseline. This study is framed so a null on recovery is itself a finding about small models.

## Open questions

1. ~~What the finished thing is for.~~ Answered 2026-11-16: both a paper and a pluggable component.
   2026-11-17: findings first; the use case is named after the results.
2. Primary outcome: Study 3's owner decision was "fewer wrong actions". This idea implies "more tasks
   completed" as primary with wrong actions as the guardrail. Not yet confirmed.
3. Fresh task set for a fair test.
4. Whether to run a throwaway check on the 50 pilot tasks before designing further.
5. Models: same qwen2.5 sizes, or wider.
6. How much of the Study 3 harness to reuse (`agent.py`, `bfcl_env.py`, `canonical.py`, `analyze.py`).
