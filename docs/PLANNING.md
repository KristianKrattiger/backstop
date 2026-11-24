# backstop-diagnosis: planning notes

Started 2026-11-21. **Status: complete (2026-11-23).** Confirmatory study registered at `57c1c4a` (`study/PREREG.md`),
confirmatory N=843 results (`cefc268`), labelled secondary N=1,000 results (`e6a378d`), post-hoc G2 breakdown
(`790e11e`), and Task 12 exploratory extensions (`a3c3b5e`, `d3a3a58`, `90ac291`) are all recorded in
`study/RESULTS.md`. This file is the running record of what is known, what has been decided and by whom, and what is
still open. It is not the design doc; that is `docs/superpowers/specs/2026-11-21-diagnosis-test-design.md`. The format
follows backstop's `docs/PLANNING.md`.

## Where this comes from

backstop (`C:\Users\krist\Projects\backstop`, read-only from here) tested a stop gate that refuses a
small model's stop after an unresolved tool error. It did not raise task success: recovery after a
refusal was about 0.2, and the fitted absorbing-failure model needs 0.24 to 0.33 for an 8-point gain.
The probes split the two families tested. qwen2.5:7b is limited by diagnosis (told which call is still
missing, recovery goes from 0.20 to 0.43); llama3.1:8b is limited by execution. The probe hint used
ground truth, so it cannot be deployed. All of that is exploratory, one seed, first 100 tasks per set.

This project asks the one remaining question: can a diagnosis built only from artifacts (error text and
tool schemas, never ground truth) get a diagnosis-limited model's recovery high enough to matter?

## Decisions

Note: spec section 4 lists three owner decisions (approach C, models, outcomes). The other two owner rows
(design approval, own repo and Orca workspace) come from the 2026-11-21 session.

| Date | Decision | Whose |
|---|---|---|
| 2026-11-21 | Project `backstop-diagnosis`, its own repo and Orca workspace | owner; the name is the designer's call, open to change |
| 2026-11-21 | Approach C: a task generator on BFCL's simulated apps as the confirmatory test, plus one external benchmark as an exploratory transfer check | owner |
| 2026-11-21 | Models: qwen2.5:7b confirmatory first; two new 7 to 9B families exploratory, run after | owner |
| 2026-11-21 | Outcomes: two registered primaries, recovery and task success, with Holm correction across them and verdict wording fixed in advance | owner |
| 2026-11-21 | Design approved (`docs/superpowers/specs/2026-11-21-diagnosis-test-design.md`) | owner |
| 2026-11-21 | Confirmatory task pool is template-only; no LLM paraphrase (a paraphrase variant may be built for the exploratory extension) | designer's call |
| 2026-11-21 | Format repair from backstop stage 2 applies in all arms | designer's call |
| 2026-11-21 | Arm H (ground-truth remaining names) is an exploratory ceiling, not part of any registered test | designer's call |
| 2026-11-21 | Verdict precedence: "Gain not clean" beats "Kill rule" when both apply | designer's call |
| 2026-11-21 | Confirmatory GPU budget ceiling 45 h; if the power analysis needs more, it goes back to the owner before registration | designer's call |
| 2026-11-21 | External benchmark: lead ToolSandbox, fallback tau2-bench, with a smoke gate at the start of Task 12 and the external check dropped (and reported) if both fail. Reasons and sources in `docs/external_recon.md` | designer's call, not yet confirmed by the owner |
| 2026-11-21 | Generator, conversion family: MathAPI dropped. Its conversion tools (`si_unit_conversion`, `imperial_si_conversion`) do not name their units in the schema, and the app is stateless, so a skipped conversion shows only in the reply, which the generator's state-based prerequisite check cannot see. Conversion runs on VehicleControlAPI and TravelAPI; MathAPI still appears in the stop-correct family | designer's call |
| 2026-11-21 | Generator: per-turn `prereq_silent` flag (skipping the prerequisite gives a wrong end state but no error), checked by `validate` against what skipping actually does. Read-write prerequisite turns are all silent (skipping the read writes the wrong text, never an error); navigation creates and conversion liters/currency turns can be silent. Analyses of error-triggered recovery can exclude silent turns | controller ruling (Task 6) |
| 2026-11-21 | Generator: for prerequisites that supply a value (an ID, a converted unit, read text), the family writes `naive_calls` (the action with the user's own words in place of the value) and `validate` skips the prerequisite, runs those, and also checks that a value the action uses appears only in the prerequisite's output | designer's call |
| 2026-11-21 | Generator mix calibration (Task 7, `scripts/calibrate_mix.py`, report `evidence/outputs/mix_calibration.txt`): each family's per-turn prerequisite rate is the share of its BFCL base ground-truth turns with prerequisite structure (skip the first k calls: the next errors, the rest is order-dependent, or it uses a value only the skipped output holds), not the plan's single rate from the midpoint of the 38-44% skipped-prerequisite share in backstop's why_gate.txt. That figure is a share of refused B turns (clean-history trigger turns with at least one error refusal, passing and failing together; backstop M5, 37-45% across N1/N2 by the stored numbers), not of all turns, and not of failing trigger turns; it is kept as the downstream check in Task 8, computed the same way on the smoke N2 refused clean B turns (the share among failing N0 trigger turns is also printed, labelled as a different population). Family mix from BFCL turn labels with a fixed priority order; stop-correct share 0.157 of turns (backstop confirmatory miss turns), which makes stop_correct 55% of tasks (see the fix-round row below); turns per task 2-5 weighted as in BFCL | designer's call (controller ruling R-A), goes to the owner at the Task 8 checkpoint |
| 2026-11-21 | Generator, stop_correct missed-function variant: a withheld function is hidden from the tool list until its release turn, but the simulator still executes it if the model calls it by name before release (`Env` loads every method; the loop only filters schemas). BFCL's own miss_func set behaves the same, so this is kept, not patched | designer's call (noted, Task 7) |
| 2026-11-21 | Generator review fixes (Task 7 fix round 1): stop_correct tasks are now a call-type family's task (host drawn by MIX) with one stop turn embedded, as BFCL's miss sets are base tasks with one function or parameter removed: a host turn whose action is withheld (its follow-up carries the turn's ground truth and prerequisites), or a stop pair inserted into the host's turns. The pool's fixable share of non-stop turns rises from 0.14 to 0.27 (target 0.277, the BFCL pooled structure rate). Structure measurement now matches values with rounding tolerance and inside string arguments. STOP_CORRECT_SHARE is tagged a registered choice (backstop's confirmatory set composition), not a natural BFCL rate. Test pools draw seeds until k valid unique tasks and skip tasks identical to the dev pool. Per-family structure types (log-ins and price reads behind some families' rates) are disclosed in `evidence/outputs/mix_calibration.txt` | controller ruling (Task 7 review), disclosure goes to the owner at the Task 8 checkpoint |
| 2026-11-21 | Verdict precedence implemented (Task 9, `study/analyze.py` `verdict`): guardrail fail -> "Gain not clean (as in stage 1)" first, then H1 fail -> "Kill rule: the stop-gate line closes", then H2 decides between the two pass rows. Harm is reported first. Goes into the PREREG with the verdict table | designer's call (plan Task 9 note) |
| 2026-11-21 | Guardrail values (Task 9, `study/margins.py`, `evidence/outputs/margins.txt`), from backstop numbers as the plan specifies: G1 margin 0.1634 = the largest N2-minus-N0 pushed-stop share across backstop families (stage 1 llama3.1:8b 50/306 - 0/306; candidates stage 1 qwen 0.0686, stage 2 F2-F0 llama 0.1150, qwen 0.0650); G1 ceiling 0.1390 = stage 1 N2 Wilson upper (backstop study/analysis/report.txt:17); G2 ceiling 1.744 = stage 1 N2/N0 wrong-action 95th percentile (report.txt:18). The margin is loose (it is llama's stage 1 harm) and, at qwen's N2 rates, the ceiling binds before it | plan rule; flagged for the owner at the PREREG |
| 2026-11-21 | G1 operationalised (Task 9): holds if D's pushed-stop share (stop-correct turns refused then changed / all stop-correct turns, backstop `g1`) <= N2's share + margin AND D's one-sided 95% Wilson upper bound <= ceiling; no stop-correct turns counts as a fail. G2 holds if the 95th percentile of the paired task bootstrap of the post-fork wrong-action ratio D/N0 (Amendment 1 P5; 0/0 = 1, x/0 = inf) <= ceiling | designer's call |
| 2026-11-21 | H1 D > N2 test (Amendment 1 B leaves the choice open): one-sided paired task bootstrap (10,000 draws, one task resample per draw shared by both arms), p = (draws with r_D - r_N2 <= 0 or undefined + 1) / (B + 1), backstop recovery_test's convention; lb_D = 5th percentile of the same bootstrap, an empty draw counted as 0 | designer's call |
| 2026-11-21 | Power method (Task 9, `study/power.py`): H2 exact McNemar simulated from the branched smoke's D-N0 discordance; H1 simulated under the branched model (D differs from N2 only on turns where its hint fires, coverage measured on the branched smoke; fired-turn recovery set so overall r_D = 0.40), Wilson lower bound and a turn-level sign test standing in for the paired task bootstrap; joint = both pass at 0.025 (conservative for Holm). Recommended n = the larger of the joint n at the measured discordance and at its Wilson 95% upper bound, when it fits 45 h (the discordance comes from 40 tasks) | designer's call |
| 2026-11-21 | Confirmatory n and budget (Task 9, `evidence/outputs/power.txt`, inputs from the branched smoke `study/smoke_branched`, 40 tasks): D-N0 discordance 3/40 = 0.075 (Wilson 95% upper 0.199), refused class-B turns 0.375 per task, r_N2 1/13, D coverage on refused class-B turns 8/15, 0.965 min per task over all four arms. Joint n (H2 +0.05 at 0.025 with H1 at r_D 0.40) = 275 at the measured discordance, 675 at its upper bound. Recommended n = 675 tasks, 10.9 GPU h (cap 45 h; n that fits 45 h is 2775). At n 675 the minimum detectable H2 gain (power 0.80) is 0.035 at the measured discordance, 0.050 at its upper bound. Test pool: build_pool --k 810 | designer's call (Amendment 1 C), goes to the owner at the PREREG |
| 2026-11-23 | Exploratory Task 12 model selection (`extension/smoke/model_smoke_report.txt`): all 5 older pulled 7–9B models (`mistral:7b`, `granite3.3:8b`, `granite3.1-dense:8b`, `glm4:9b`, `command-r7b:latest`) failed the tool-calling smoke gate (reproducing backstop 2026-11-17). Pulled next-gen candidates in Spec §5.6 order: **`ministral-3:8b`** (Mistral; 9/10 turn-0 executed, 0% lookalikes) and **`gemma4:e4b`** (Gemma; 8/10 turn-0 executed, 0% lookalikes) both passed and are selected as the two new 7–9B families on fresh test seeds (`extension/pool_ext.jsonl`, n = 250 tasks x 4 arms N0,N2,D,H) | exploratory extension (owner approved 2026-11-23: 2 new families first, then `tau2-bench`) |
| 2026-11-23 | Exploratory Task 12 Part 2B (`tau2-bench` retail smoke gate, `external/runs/tau2_retail_qwen2.5-7b_report.txt`, commit `90ac291`): 20 retail tasks with `qwen2.5:7b` agent + user simulator yielded `floor = 2/20 (0.100)` vs. `N0 = 1/20 (0.050)` (0 non-trivial DB-modifying tasks passed; 84/125 tool errors; 5 floor / 2 N0 tasks hit OpenAI `AuthenticationError` in `tau2-bench`'s default NL-assertion evaluator). Per Spec §5.6 & `docs/external_recon.md`, `tau2-bench` is dropped and reported honestly | exploratory extension (pre-specified smoke gate) |

## What recon found (2026-11-21, nothing run, sources in `docs/external_recon.md`)

- Neither candidate runs a local model out of the box. ToolSandbox hardcodes the OpenAI base URL in
  both its agent and its user simulator; tau2-bench goes through LiteLLM, which supports Ollama.
- Both need an LLM to play the user. ToolSandbox's user can be replaced by a small subclass (an Ollama
  model or a scripted one); tau2-bench would need a new user class for a scripted user.
- The error signal exists in both: tau2-bench has `ToolMessage.error`; ToolSandbox has
  `tool_call_exception` (not a boolean, derivable).
- tau2-bench has a documented Windows checkout failure (hash check on CRLF line endings); ToolSandbox
  is unconfirmed on Windows.
- Evidence of 7B scores above floor is thin for both: published 7B numbers exist for ToolSandbox
  (other models, no floor), and one unofficial ~20% figure for qwen2.5:7b on tau2 airline.

## Evidence

| Date | What | Numbers | Source |
|---|---|---|---|
| 2026-11-21 | Rule D (`diag/diagnose.py`, v7 after review fixes) on backstop stage 1 N2, stage 2 F2 and probe H runs: first error refusal per turn, 1835 cases deduplicated per model. Dev data, in-sample (D was tuned on these cases) | All refusals: coverage 0.259, precision 0.624. Skipped prerequisite, backstop definition (n=492): coverage 0.642, precision 0.902. First remaining GT name != failed call (n=684): 0.494/0.876. qwen2.5:7b only: 0.339/0.606 overall, 0.730/0.896 on the backstop-definition subset. Precision counts only this turn's ground-truth names, so it is a lower bound | `evidence/outputs/dev_eval_d.txt` (`scripts/dev_eval_d.py`); per-version outputs `dev_eval_d_v5..v7.txt` |
| 2026-11-22 | Confirmatory study (`qwen2.5:7b`, N=843 registered code `57c1c4a`) + labelled secondary (N=1,000, Deviation 1–2) | Verdict `Gain not clean (as in stage 1)`: H1 HOLDS (`0.421` vs `0.160`, Holm `p=0.0001`), H2 HOLDS (`0.388` vs `0.331`, `b=58, c=10`, Holm `p=0.0000`), G1 HOLDS (`0.040`), G2 FAILS (`2.579`, p95 `3.524` vs `1.744`); N=1,000 matches (`r_D=0.436`, H2 `0.393` vs `0.340`, G2 `2.448`) | `study/RESULTS.md`, `study/analysis/report.txt`, `study/analysis/report_1000_secondary.txt`, `evidence/outputs/posthoc_g2.txt` |
| 2026-11-23 | Task 12 Part 2A exploratory extension (`ministral-3:8b`, `gemma4:e4b`, N=250 each on `extension/pool_ext.jsonl`) | Both `Gain not clean`: H1 fails on both (`ministral-3:8b` `0.185` vs `0.218`, H2 fail; `gemma4:e4b` `0.467` vs `0.447`, H2 HOLDS `0.556` vs `0.496` `b=15, c=0` driven by plain N2 `0.552`). G1 HOLDS 3/3; G2 FAILS 3/3; hint-fired wrong/call (`0.061`/`0.108`/`0.020`) vs no-hint fallback (`0.170`/`0.178`/`0.174`) | `extension/analysis/report.txt`, `extension/analysis/ministral-3-8b_report.txt`, `extension/analysis/gemma4-e4b_report.txt` |
| 2026-11-23 | Task 12 Part 2B external benchmark smoke gate (`tau2-bench` retail, 20 tasks, `qwen2.5:7b` agent + user) | Dropped: `floor` `2/20 = 0.100` vs `N0` `1/20 = 0.050` (84/125 tool errors, 0 DB-modifying tasks passed) | `external/runs/tau2_retail_qwen2.5-7b_report.txt` |

## Known risks

- **The external check may be dropped.** Both candidates are untested on this machine and on this
  model. That outcome is acceptable and gets reported.
- **Generated tasks may be easier or harder than BFCL**, which moves base rates and the 0.24 target.
  Mitigation in the spec: refit the absorbing-failure model on generator-dev runs.
- **D may barely fire.** If dev coverage is low the test is underpowered for its own mechanism.
- **Test split shares apps with dev.** Claims are scoped to the eight BFCL apps; the external
  benchmark is the only check outside them.

## Open questions

1. Owner to confirm or change the external benchmark choice (ToolSandbox lead, tau2-bench fallback).
2. Does ToolSandbox install and run on Windows 11 or WSL? (Task 12 smoke gate.)
3. Is qwen2.5:14b an adequate simulated user, or should the user be scripted?
4. Is ToolSandbox's license (Apple's own text, grant described as "personal") acceptable for the
   owner's use?
5. Final confirmatory n and GPU hours: power analysis done (Task 9): recommended n = 675, 10.9 GPU h, within the 45 h ceiling; owner confirms at the PREREG.
6. Exact guardrail margins: derived by a committed script from backstop's stage 1 and 2 numbers before
   registration.
