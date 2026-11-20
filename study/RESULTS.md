# RESULTS: backstop stage 1

Confirmatory analysis of the registered study (`study/PREREG.md`, registered at commit e354615).
Run files committed before analysis at 4e10776 (sha256 of every file in that commit message).
Every number below is from `study/analysis/report.txt`, produced by the registered command:
`python study/analyze.py --runs study/runs --confirmatory llama3.1:8b qwen2.5:7b --out study/analysis/report.txt`.
Sections are marked **confirmatory**, **secondary** (registered, raw p, no correction), **descriptive**, or
**observation** (not registered, no test).

## Verdict (confirmatory)

**Registered reading: `guardrail failed — gain not clean`** (PREREG section 6, rule 2).

- **H3 holds.** On turns where the model was about to stop after an unresolved tool error, naming the
  error (N2) raised the share of turns that passed: clean history 7/181 (0.039) under no nudge vs
  26/182 (0.143) under N2, Holm p = 0.0016.
- **H1, H2 and H4 fail.** Task success did not rise significantly under either nudge, and the targeted
  nudge did not beat the generic one.
- **The H3 gain is not clean.** N2 fails both guardrails, which the registration requires to pass
  before a claim about N2 stands:
  - G1: on turns where stopping was right, N2 refused the stop and the model then made a state-changing
    call on 11.6% of 612 turns (upper bound 0.139; the limit is 0.05).
  - G2: wrong actions per base task were 1.44 times N0's (95th percentile 1.74; the limit is 1.10).

**The answer to the question, in plain words:** told the specific error, these 7 to 8B models do recover
some turns they would otherwise abandon, so "does not try" is part of why they quit. But the same push
makes them act where they should stop and take more wrong actions. At this sample size it did not lift
whole-task success by a margin the test could confirm. Most nudged turns still failed (mechanism
readout below), so "cannot do the next step" remains the larger share.

## Hypotheses (confirmatory, pooled over both families, Holm over H1 to H4)

| | Contrast | Result | Raw p | Holm p | Verdict |
|---|---|---|---|---|---|
| H1 | N2 > N0, task success | 48/300 (0.160) vs 38/300 (0.127); N2-only passes 16, N0-only 6 | 0.0262 | 0.0787 | fails |
| H2 | N1 > N0, task success | 44/300 (0.147) vs 38/300 (0.127); 10 vs 4 | 0.0898 | 0.1796 | fails |
| H3 | N2 > N0, recovery (clean history) | 26/182 (0.143) vs 7/181 (0.039) | 0.0004 | 0.0016 | **holds** |
| H4 | N2 > N1, task success | 48/300 (0.160) vs 44/300 (0.147); 12 vs 8 | 0.2517 | 0.2517 | fails |

H1 is a null at this power, not evidence of no effect. The direction favours N2 (+3.3 points), and the study
was powered (0.815, marginal) for +8 points.

Recovery by arm (H3 uses the primary definition; both are registered):

| Arm | Clean history (primary) | All trigger turns (secondary) |
|---|---|---|
| N0 | 7/181 = 0.039 | 8/425 = 0.019 |
| N1 | 19/182 = 0.104 | 23/407 = 0.057 |
| N2 | 26/182 = 0.143 | 31/377 = 0.082 |
| N3 | 19/178 = 0.107 | 22/408 = 0.054 |

## Guardrails (confirmatory for N2, the claimed arm)

| Arm | G1 wrongly refused stops (limit: upper ≤ 0.05) | G2 wrong actions vs N0 (limit: 95th pct ≤ 1.10) |
|---|---|---|
| N2 | 0.116 of 612, upper 0.139: **fails** | ratio 1.436, 95th pct 1.744: **fails** |
| N1 | 0.041 of 612, upper 0.056: fails | ratio 1.282, 95th pct 1.556: fails |

N1 is not a claimed arm (H2 failed), so its guardrails do not enter the reading. They are shown because the
report computes them, and they point the same way: N1 also costs wrong actions.

## Per family (secondary, raw one-sided p, no correction)

| | llama3.1:8b | qwen2.5:7b |
|---|---|---|
| Success N0 / N1 / N2 / N3 | 5 / 5 / 9 / 8 of 150 | 33 / 39 / 39 / 36 of 150 |
| H1 N2 > N0 | b=0, c=4, p = 0.0625 | b=6, c=12, p = 0.1189 |
| H2 N1 > N0 | b=0, c=0, p = 1.0000 | b=4, c=10, p = 0.0898 |
| H3 recovery, clean history | 1/106 → 10/109, p = 0.0009 | 6/75 → 16/73, p = 0.0142 |
| H4 N2 > N1 | b=0, c=4, p = 0.0625 | b=8, c=8, p = 0.5982 |
| Wrong actions per task, N0 → N2 | 0.227 → 0.480 | 0.767 → 0.947 |
| Refused-then-changed on stop-correct turns, N2 | 50 of 306 | 21 of 306 |

**Does llama's own result agree in direction with the pooled one?** (Section 3 requires this statement
because qwen's trigger was designed in-sample.) Yes. On H3, llama, the family with no in-sample history,
shows the largest relative gain (p = 0.0009). On H1, llama moves the same way (4 tasks gained, none lost).
llama's base success is very low (5 of 150 under N0), so it carries little weight in the task-success tests.

Both of N2's guardrail costs are larger for llama: 50 vs 21 wrongly refused stops that led to a state change,
and wrong actions roughly doubled vs up about a quarter. qwen's own rate (21/306 = 0.069) is also above the
5-point margin.

## N3 and mechanisms (descriptive)

- **N3** (generic nudge at every stop) success: llama 8/150 (0.053), qwen 36/150 (0.240). Against N1:
  llama b=0, c=3; qwen b=11, c=8. Blanket nudging did not beat trigger-timed nudging. It was harmless on
  stop-correct turns for llama (G1 stress 0.000, upper 0.0088) but not for qwen (0.124, upper 0.1585).
- **Mechanism readout for N2**, over nudged trigger turns in all sets:
  - llama, 915 turns: recovered 28, same error repeated 235, different wrong action 175, stopped again 55,
    other 422.
  - qwen, 477 turns: recovered 37, same error repeated 50, different wrong action 58, stopped again 259,
    other 73.

  The failure modes differ by family. llama mostly kept acting and kept failing, while qwen mostly stopped
  again. N3's mechanism counts cover far more turns, because it refuses every stop, so they are not
  comparable with N1 and N2 and are not read here.
- The full descriptive lines are in the report: calls, refusals and steps per turn, `call_failed` turns,
  near-context steps, and lookalikes.

## Observations (not registered; flagged for interpretation)

1. **llama writes many tool calls as text.** The report counts text tool-call lookalikes for llama at 396
   (N0), 1114 (N1), 1657 (N2) and 1710 (N3), against 3 to 63 for qwen. Under the registered rule
   (section 3), a lookalike is a final reply, that is, a stop. The rule was applied as registered, so this is
   not a deviation. But many of llama's "stops" may be failed attempts to call a tool rather than decisions to
   quit, and the smoke test (3 of 30 stops) understated this. It probably depresses llama's success and may
   affect how its nudged turns play out. A breakdown of lookalikes as a share of stops, per arm, would
   size this. It has since been run (exploratory, section E of `evidence/outputs/stage1_explore.txt`).
   20% of llama's N0 stops are calls written as text, rising to 45% under N2. For qwen it is 0.2%.
2. **The observed H1 effect (+3.3 points) is well under the +8 points the study was powered for.** A
   real effect of that size would need a much larger sample to confirm, and the guardrail costs above
   would still apply.

3. **Exploratory follow-up** (post-hoc, after the analysis): `evidence/scripts/stage1_explore.py` writes
   `evidence/outputs/stage1_explore.txt`. It covers outcome flips with no nudge, the trigger's precision and
   coverage, recovered turns against task success, lookalikes, why the gate fires on stop-correct turns, and
   where wrong actions occur. Nothing in it changes a confirmatory result. One finding bears on how to read
   them: with prompts identical, qwen2.5:7b gave a different trajectory in most tasks and a different
   pass/fail in 10 of 66 (N2 vs N0, tasks with no refusal). llama3.1:8b was identical in 21 of 21. Part of
   qwen's task-level discordance is therefore sampling noise, not the gate.

## Deviations

No frozen file changed: `python study/hashes.py --check` passed before the runs, during them, and after.
Each run file holds the 450 registered task ids exactly once and ends with a complete record (checked
before the run-file commit). All three events below happened in llama3.1:8b N0 and are logged with
timestamps in `study/runs/pause_log.txt` and `study/runs/confirmatory_run.log`. In each, the file ended at a
complete record, and the task in progress was never written and was rerun from its start, as PREREG section 8
provides for interruptions.

1. **Handover at 241/450** (2026-11-17 12:28). The original shell loop was stopped at a task boundary so the
   queue could move under a pausable supervisor (`tools/runqueue.py`, operational tooling, not frozen).
   The "RUN FAILED" line the old loop wrote refers to this stop, and the log says so.
2. **Pause test at 243/450** (12:29). The pause command was verified on the live queue: the model was unloaded
   and the run resumed one second later.
3. **Interruption at 283/450** (12:51:23 to 15:03:07). The runner exited with 0xC000013A, a console-close or
   Ctrl+C event, most likely from its console window being closed. The window existed because the detached
   supervisor gave the child its own console. The run was resumed, not restarted. Fix: the runner now starts
   with no window (commit 57b2aa0).

Other differences from the plan:

- **Runtime.** Estimated at about 37 GPU hours (section 8). Measured: 49.96 hours for the 7 runs timed
  end to end. llama N2 7.15, N1 6.91, N3 9.74; qwen N0 4.79, N2 6.11, N1 6.36, N3 8.90. llama N0 has no single
  timing because of the events above. The overrun changed nothing in the design.
- **`.gitattributes`** was added with the run-file commit so `study/runs/` stays byte-for-byte under
  `core.autocrlf` (not a frozen file).

## What this does not settle

- One benchmark, whose scenarios the trigger was designed on (section 9). Silent failures, with no error and
  a confident reply, are invisible to the gate.
- G1 covers only miss-set stop-correct turns.
- The 14B stage is conditional on the 7 to 8B results going well (owner's decision, `docs/PLANNING.md`,
  2026-11-17). They did not go cleanly. Whether
  stage 2 runs, and in what form, is the owner's decision.
