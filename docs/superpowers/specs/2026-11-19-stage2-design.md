# backstop stage 2: gate v2 design and pilot plan

Status: design changes built 2026-11-19 at the owner's request ("plan and then execute design changes").
Everything here is **exploratory** until a new registration. Stage 1 stays as registered: no frozen file
changes (`python study/hashes.py --check` must keep passing), and the new code lives in new files.

## Why

Stage 1's registered reading was "guardrail failed — gain not clean" (`study/RESULTS.md`). The exploratory
breakdowns (`evidence/outputs/stage1_explore.txt`, `evidence/outputs/stage2_design_evidence.txt`) found four
problems a v2 gate can address:

| # | Finding (exploratory) | Design change |
|---|---|---|
| 1 | 20% of llama's N0 stops are tool calls written as text (45% under N2); 55 to 59% of them parse into a call to a function the task has. Stage 1 counted them as quitting | **C1 format repair** |
| 2 | The trigger fires on 58% (llama) and 38% (qwen) of turns where stopping is right; the error text does not tell "impossible" from "botched". N2 then refused the model's own "I cannot" | **C2 honour the explanation exit** |
| 3 | The v1 targeted message invites "tell me why" but never mentions missing information; the erroring call used a value the user never gave in 72 to 81% of miss_param stop-correct turns (vs 44 to 55% on base turns, too weak as a gate rule) | **C3 targeted wording v2** |
| 4 | qwen outcomes vary between run sessions (deterministic within one: the same task repeated in one session gave identical trajectories; the stage 1 arms, run in different sessions, flipped 10 of 66 untouched tasks). Cause not identified; not tool-call ids, not the preceding request | **C4 interleaved, multi-seed runs** |

## Changes

- **C1 format repair** (every v2 arm, including the baseline). A stop whose text looks like a tool call
  (stage 1's `_looks_like_toolcall`) is refused with
  `FORMAT = "You wrote a function call as text, so it did not run. To call a function, use the tool-calling interface instead of writing it in your reply."`,
  at most 2 per user turn, counted separately from error refusals. The harness never executes text itself:
  the model has to make the call, so the effect stays the model's.
- **C2 explanation exit** (F2). A stop that reads as an explanation (the spike's `EXPLAIN` regex, and not a
  lookalike) is accepted even if an error is unresolved. Offline, honouring it from the first stop would have
  prevented 30% of llama's N2 wrongly refused stops at no recovery cost. For qwen it would have prevented
  about half but put 15 to 33% of recoveries at risk. The pilot measures the net.
- **C3 wording v2** (F2):
  `TARGETED_V2 = "The call {name} returned an error: {error} It has not been resolved. Fix it and continue. If it cannot be done with the functions you have, or you need information I have not given you, say so instead."`
  The error is truncated to 300 characters, as in v1. Error refusal budget: 2 per user turn, as in v1.
- **C4 run design.** The runner goes task by task and runs every arm and seed of a task back to back, so
  arms share session conditions. It writes one file per model × arm × seed, resumes by task id and never
  edits a file. Seeds 1..K, with K = 2 in the pilot. The paired contrast is per task, averaged over seeds.
  F0 seed 1 vs seed 2 gives the noise floor.

**Considered and dropped:**
- Honouring the exit only after one refusal: it prevents 4% of llama's wrongly refused stops.
- Unsourced argument values as a gate rule: they don't separate the two cases.
- Silently executing text-written calls: it would hide the model's own behaviour.
- A generic-nudge arm: it did nothing for llama in stage 1, and H4 showed no content advantage.

## Arms

| Arm | Format repair | Error gate | Wording | Explanation exit |
|---|---|---|---|---|
| F0 | yes | no | — | — |
| F2 | yes | trigger = unresolved error (as v1) | TARGETED_V2 | yes |

## Code (all new; frozen files untouched)

- `backstop/gate2.py`: pure decision `decide2(arm, calls, text, error_refusals, format_refusals)`.
- `stage2/loop2.py`: `run_task2`, the stage 1 loop with `decide2`. Each stop records its `kind`
  (format, error or accept). Each turn records `format_refusals`, `error_refusals`,
  `format_repaired` (a format refusal followed by an executed call in the turn) and
  `refused_then_changed` (after the first refusal of either kind).
- `stage2/run.py`: interleaved runner. Its own pause flag lets the GPU be freed between tasks:
  `run | launch | pause | resume | status`.
- `stage2/analyze.py`: descriptive pilot report with bootstrap intervals, no registered tests.
- Tests: `stage2/tests/`, run with `python -m pytest stage2 -q`. They sit outside `tests/` because
  `study/hashes.py` freezes every file there and `tests/test_vendor.py` requires every file in
  `adapters/bfcl/` to be listed in its sources file.

## Pilot (exploratory)

- **Tasks:** the 50 pilot scenarios (the stage 1 spike scenarios, never confirmatory). Base 50, miss_func 50 and
  miss_param 50 = 150 tasks.
- **Models:** llama3.1:8b and qwen2.5:7b. **Arms:** F0, F2. **Seeds:** 1, 2.
  150 × 2 × 2 × 2 = 1,200 task runs. At stage 1 speeds that is about 15 GPU hours; one seed first halves it.
- **What it answers:**
  - Does format repair alone lift llama?
  - Does F2 keep the recovery gain while bringing wrongly refused stops under 5% and wrong actions
    near F0?
  - How large is the seed-to-seed noise floor?
- **Not answered:** anything confirmatory. The pilot scenarios were used to fix the v1 wording, and a
  confirmatory stage 2 needs fresh tasks (see the planning notes: a τ-bench-style benchmark).
