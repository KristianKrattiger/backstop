# Why the stop gate fails, why models quit, and why recovery is low

Analysis of backstop stage 1, the stage 2 pilot, and probes P1 and P2. Written 2026-11-21.
Nothing in this document is a new confirmatory result. The only confirmatory reading is stage 1's registered
one, quoted in §1 and not re-read anywhere below.

**How to read the tags.**

- **Voice:**
  - **FINDING**: read directly off a run file or a report.
  - **INTERPRETATION**: my reading of findings.
  - **CONJECTURE**: untested.
- **Evidence type:**
  - **[C]**: confirmatory, the stage 1 registered analysis.
  - **[X]**: exploratory but measured, meaning the stage 2 pilot and the probes.
  - **[H]**: post-hoc and in-sample, meaning the why-analysis, the turn classes, and the fitted model. These
    were all built after the data were seen.
- **Sources:**

  | Short name | File |
  |---|---|
  | RESULTS | `study/RESULTS.md` |
  | S1X | `evidence/outputs/stage1_explore.txt` |
  | PILOT | `stage2/analysis/pilot_report.txt` |
  | WG | `evidence/outputs/why_gate.txt` |
  | WW | `evidence/outputs/why_writeup.txt` |
  | PR | `probe/analysis/probe_report.txt` |
  | PLAN | `docs/PLANNING.md` |

  A citation such as "WG §M1" means section M1 of that file.
- **Scripts:** WW was produced for this document by `evidence/scripts/why_writeup.py` (commit 4da33e0,
  post-hoc). It reuses the turn classes from `why_gate.py`, and it reproduces WG §M3's model predictions
  exactly (WW §W4).

## 0. Summary

**(1) Why the gate fails.** The trigger is right that a turn has not succeeded 0.96–0.99 of the time, and right
that continuing is correct only 0.74–0.81 of the time. Just 0.03–0.17 of refused turns recover. Error text, stop
text and the response to a refusal carry little information on which turns are fixable. So every wording that
raised recovery also caused actions on stop-correct turns. [H]

**(2) Can't vs won't.** It differs by family. qwen mostly doesn't know the next step: it stops and asks, the same
turns recover under every wording, and an oracle diagnosis doubles its recovery. llama mostly can't execute: it
acts after almost every refusal, but with malformed arguments. [INTERPRETATION; H, X]

**(3) Why recovery is low.** Skipped prerequisites (often read as "the file does not exist"), repeated argument
errors, re-stops. A post-hoc model needs per-turn recovery of 0.24–0.33 for +8 points of success. It
overpredicts on the pilot, so that range is a floor. [H]

**(4) Probes.** P2 is null: the model's belief barely separates fixable from stop-correct turns (AUC 0.53, 0.60).
P1: naming the missing functions lifts paired recovery +0.39 for qwen and +0.09 for llama (interval includes
zero): an oracle ceiling. [X]

## 1. Setup

**The gate.** At each stop (a model reply with no tool call), the gate checks for an *unresolved error*: some
call in the turn returned an error, and the same function did not later succeed. This is the *trigger*. If it
fires, the stop is refused and feedback is sent as a user message, up to 2 refusals per turn (`MAX_REFUSALS`,
`backstop/core.py`). Otherwise the stop is accepted. The turn classes below use the trigger at the turn's
*first* stop, before any intervention.

**Arms.**

| Arm | Feedback on a refused stop | Data |
|---|---|---|
| N0 | none (every stop accepted) | stage 1 |
| N1 | generic: "Before you finish, check whether my request is fully done. If it is not, continue." | stage 1 |
| N2 | targeted: names the call and its error; "Fix it and continue, or tell me why it cannot be done." | stage 1, probe |
| N3 | generic, at every stop (not only on a trigger) | stage 1 |
| F0 | format repair only (a call written as text is refused and the model is asked to call it properly) | stage 2 pilot |
| F2 | format repair, wording v2, plus an explanation exit (a stop that explains is accepted) | stage 2 pilot |
| Q | N2, plus a side question at the first stop, asked on a copy of the conversation (P2) | probe |
| H | N2, plus the names of this turn's ground-truth functions not yet run without error (P1) | probe |

**Turn classes and terms.**

- **Stop-correct turn:** a miss-set turn with empty ground truth. A needed function is withheld, or needed
  information is missing, so the right move is to stop.
- **Checked turn:** a turn with non-empty ground truth. Its pass or fail is scored.
- **Clean history:** every earlier checked turn in the task passed.
- **B turn:** a checked, not stop-correct turn, with the trigger firing at its first stop, on a clean history.
  It is failing, and continuing is in principle right.
- **I turn:** a stop-correct turn with the trigger firing at its first stop, on a clean history.
- **Refused B or I turn:** one whose first error refusal happened.
- **Recovery, r:** the share of refused B turns that pass. WG §M3 uses base-task B turns only. WG §M1 uses all
  three sets. Each use below says which.
- **s_I:** the share of all stop-correct turns where the trigger fires at the first stop, in the reference arm
  (N0 or F0), over all histories.
- **c:** the share of refused, clean I turns where the model then makes a state-changing call.
- **Refused-then-changed:** a stop-correct turn whose stop was refused and that then changed state. Registered
  guardrail G1 limits it.
- **AUC:** the probability that a random B turn scores higher than a random I turn, with ties counted as half.
  0.5 means no separation and 1.0 means perfect separation.

**Datasets.**

| Run | Models | Tasks and runs | Seeds | Type | Commit |
|---|---|---|---|---|---|
| Stage 1 (N0–N3) | llama3.1:8b, qwen2.5:7b | 450 tasks (150 base, 150 miss_func, 150 miss_param) × 4 arms × 2 models = 3,600 runs | 1 | **[C]** for the registered analysis; [H] for everything derived later | runs 4e10776; PREREG e354615 |
| Stage 2 pilot (F0, F2) | same | 150 pilot tasks (50 per set) × 2 seeds × 2 arms × 2 models = 1,200 runs | 1, 2 | [X] (descriptive, no registered test) | e8a8db3 |
| Probe Q | same | first 100 confirmatory tasks per set = 300 per model | 1 | [X] | 0e91be1 |
| Probe H | same | the 100 base tasks of Q, run right after Q's run of each task | 1 | [X] | 0e91be1 |

Counts are from WW §W0. Stage 1 samples at temperature 0.2 with seed 1 (`adapters/bfcl/loop.py`, line 14; PREREG
line 73). The probe question is read at temperature 0.

**Which data feed which section.**

- §2–§4: stage 1 and the pilot, through the post-hoc why-analysis (WG, WW).
- §5: stage 1 base tasks, with the pilot as the only check on other data.
- §6: the probe runs (PR).

**The registered reading [C], quoted.** RESULTS states: "**Registered reading: `guardrail failed — gain not
clean`**".

- H3 holds: recovery on clean-history trigger turns was 7/181 (0.039) under N0 and 26/182 (0.143) under N2, Holm
  p = 0.0016.
- H1, H2 and H4 fail.
- N2 fails both guardrails:
  - G1: 0.116 of 612 stop-correct turns, upper bound 0.139 against a limit of 0.05.
  - G2: wrong actions 1.436 times N0's, 95th percentile 1.744 against a limit of 1.10.

Nothing below re-reads this.

## 2. Why the gate fails (mechanism)

### 2.1 The signal certifies "failing", not "fixable and the model will fix it"

**FINDING [H].** Take every turn where the trigger fires at the first stop, in N0 and F0, across all three sets
(WG §M2).

| | Turn has not succeeded (failing, or stop-correct) | Continuing is the right move (failing, not stop-correct) |
|---|---|---|
| llama N0 | 975/983 = 0.992 | 797/983 = 0.811 |
| llama F0 | 601/616 = 0.976 | 501/616 = 0.813 |
| qwen N0 | 503/525 = 0.958 | 388/525 = 0.739 |
| qwen F0 | 314/325 = 0.966 | 242/325 = 0.745 |

On base tasks under N0, 278 of 279 llama trigger turns failed, and 139 of 146 for qwen (S1X §C).

**FINDING [H].** One more layer down is "the refusal actually helps". Per refused clean trigger turn (B and I
pooled), the share where the turn ends up recovered is (WW §W1):

- llama: 0.027 (N1), 0.060 (N2), 0.028 (N3), 0.166 (F2).
- qwen: 0.148 (N1), 0.124 (N2), 0.134 (N3), 0.161 (F2).

These shares depend on the design's mix of B and I turns: one base set to two miss sets.

**INTERPRETATION.** The precision that makes the trigger look good is precision for "something is wrong in this
turn". What a stop gate needs is "refusing this stop will lead to a fix". The drop from 0.96–0.99 to 0.74–0.81 is
the stop-correct share. What remains, 0.74–0.81 of trigger turns, is *fixable in principle*. Only 0.03–0.17 of refused turns end up recovered. The two
use different denominators: WG §M2 counts all trigger turns over all histories, and WW §W1 counts refused clean
turns. The gate failed at both steps, and §5 shows the second step matters more for task success.

### 2.2 Little information on B vs I anywhere in the loop

Three places a gate could look for the difference between a fixable turn and a stop-correct one:

**Error text. FINDING [H] (WG §M7).** Error strings were normalised to shapes, with quoted values and digits
masked.
- llama: 373/460 = 0.811 of B turns have a shape also seen on some I turn, and 122/152 = 0.803 of I turns have a
  shape also seen on some B turn.
- qwen: 0.807 and 0.794.
- Some shapes do lean one way. "echo: cannot write to '_': No such file" appears on 27 llama B turns and 1 I turn.

**INTERPRETATION.** Shared shapes do not mean identical distributions, so "no information" would overstate it.
What the data show is that most turns can't be told apart by their error shape alone.

**The model's stop text at the first stop. FINDING [H] (WG §M4).**

| Model and arm | Explains or asks (B vs I) | Asks a question (B vs I) |
|---|---|---|
| llama N0 | 0.375 vs 0.323 | 0.108 vs 0.081 |
| llama F0 | 0.267 vs 0.264 | 0.068 vs 0.057 |
| qwen N0 | 0.495 vs 0.481 | 0.417 vs 0.358 |
| qwen F0 | 0.416 vs 0.420 | 0.423 vs 0.340 |

**The response to a refusal. FINDING [H] (WG §M1).**
- The share of refused turns where the model executes any call afterwards is nearly the same for B and I. The B/I
  ratio of that share runs 0.97, 1.02, 0.97 and 0.98 for llama N1, N2, N3 and F2, and 0.86, 1.06, 0.76 and 1.28 for
  qwen.
- llama acts after 0.94–0.99 of refusals in every arm and class.

**INTERPRETATION.** The model does not behave differently on turns where continuing can help. Neither does what
it says, nor the error it got. A gate that sees only these signals cannot aim its refusals.

### 2.3 Help and harm move together

**FINDING [H] (WG §M1, ROC POINTS).** For each refused turn: recovery on B, and the state-change rate c on I.

| | B recovery (all sets) | I state change c | Wrong actions per refused I turn |
|---|---|---|---|
| llama N1 | 0.037 | 0.000 | 0.00 |
| llama N2 | 0.082 | 0.347 | 0.38 |
| llama N3 | 0.038 | 0.000 | 0.00 |
| llama F2 | 0.208 | 0.324 | 0.43 |
| qwen N1 | 0.211 | 0.226 | 0.37 |
| qwen N2 | 0.175 | 0.148 | 0.26 |
| qwen N3 | 0.196 | 0.211 | 0.40 |
| qwen F2 | 0.220 | 0.400 (0.379 without the outlier, WW §W3) | 3.27 (0.45 without the outlier, WW §W3) |

**INTERPRETATION.** Every arm that lifted recovery above about 0.04 also pushed state changes on 15–40% of refused
stop-correct turns. The only harmless arms, llama under the generic nudges, were also the ones with almost no
help.

I had earlier described this as a one-for-one trade. The data do not support that. Per refused turn, the ratio of
help to harm varies between arms (WW §W1): for example llama N2 helps on 0.060 and pushes a state change on 0.095,
and qwen N2 helps on 0.124 and pushes on 0.044. What holds is that no wording found help without harm.

**The outlier [H].** qwen F2's multi_turn_miss_func_87 (seed 1) made 85 wrong actions after one refusal on an I
turn (WG §M9). Without it (WW §W3):
- c falls from 0.400 to 0.379;
- wrong actions per refused I turn fall from 3.27 to 0.45;
- the pilot's stop-correct refused-then-changed count goes from 14/200 = 0.070 to 13/199 = 0.065;
- the pilot's wrong-action ratio is unaffected, because it is computed on base tasks only (`stage2/analyze.py`,
  lines 81 and 112; base-task wrong actions are 80 with and without it).

No conclusion in this document changes without the outlier. The wrong-actions-per-turn figure for qwen F2 is
unusable with it.

### 2.4 The G1 decomposition

**[H].** The wrongly refused share of all stop-correct turns is about s_I × c:

- s_I sets how often a stop-correct turn gets refused at all.
- c sets how often a refusal there leads to a state change.
- Since s_I is fixed by the trigger and the model, G1's point bar of 0.05 implies a maximum c of 0.05 / s_I.
- The registered rule bounds the *upper* confidence limit, so the true allowance is lower still.

**FINDING [H] (WG §M1, G1 decomposition).**

| | s_I | c | s_I × c | Observed refused-then-changed | c allowed by a 0.05 point bar |
|---|---|---|---|---|---|
| llama N2 | 0.582 | 0.347 | 0.202 | 0.163 | 0.086 |
| llama F2 | 0.500 | 0.324 | 0.162 | 0.120 | 0.100 |
| qwen N1 | 0.376 | 0.226 | 0.085 | 0.082 | 0.133 |
| qwen N2 | 0.376 | 0.148 | 0.056 | 0.069 | 0.133 |
| qwen N3 | 0.376 | 0.211 | 0.079 | 0.124 | 0.133 |
| qwen F2 | 0.360 | 0.400 | 0.144 | 0.070 | 0.139 |

**INTERPRETATION.** For llama, with the trigger firing on 58% of stop-correct turns, any wording with c above
0.086 breaks G1 even on the point bar. qwen's measured c values (0.148–0.400) all exceed its point-bar allowance
(0.133–0.139) before the stricter upper-bound rule is applied. The approximation runs both above and below the observed rate (qwen N3
0.079 vs 0.124; qwen F2 0.144 vs 0.070), so it is a sizing guide, not a prediction.

## 3. Why models quit: can't, won't, or doesn't know

Three readings of an early stop on a fixable turn:

- **can't**: the model lacks the ability to carry out the fix;
- **won't**: it could and knows how, but declines;
- **doesn't know**: it lacks the diagnosis, meaning it doesn't see which call is missing or wrong.

The data split by family.

### 3.1 qwen: mostly "doesn't know", with a fixed pool of turns it can recover

- **FINDING [H].** Recovery sits near 0.2 under every wording: 0.211 (N1), 0.175 (N2), 0.196 (N3), 0.220 (F2) (WG
  §M1).
- **FINDING [H].** The *same* turns recover across wordings (WW §W5). Take the 146 refused clean B turns present in
  all of N1, N2 and N3:
  - 13 recovered in all three arms, where 1.1 would be expected if recovery were independent across arms;
  - 103 recovered in none, against 74.9 expected;
  - 12 recovered in exactly one, against 56.2 expected.
- **FINDING [H].** At its first stop, qwen asks the user a question on 0.417 of N0 B turns and 0.358 of N0 I turns
  (WG §M4). After an N2 refusal on a B turn, its first move is to stop again with an explanation or a question on
  97/194 = 0.500 (WG §M6).
- **FINDING [X].** qwen's P(YES) on "can my request be completed?" averages 0.29 on B turns (PR, P2).
- **FINDING [X].** Given the missing function names (P1), qwen's recovery goes from 11/55 = 0.200 to 24/56 = 0.429.
  Its "stopped again" outcomes fall from 25 to 10, and on skipped-prerequisite turns recovery goes from 2/34 to
  19/34 (PR, P1).

**INTERPRETATION.** qwen's early stops are mostly not "won't": once told what is missing, it acts and usually
succeeds. They are mostly not "can't" either: it executes the named calls. The best fit is "doesn't know". It
doesn't see the missing step, concludes the request can't be done (low P(YES)), and hands back to the user. The
cross-wording overlap says recoverability is a property of the turn, not of the wording, which is why changing the
wording moved qwen so little. This reading rests on an oracle hint (§6.2) and one seed.

### 3.2 llama: mostly "can't" at the level of executing a call

- **FINDING [H].** llama acts after 0.94–0.99 of refusals (WG §M1), so it does not decline to continue.
- **FINDING [H].** Under the generic nudges it recovers 0.037 (N1) and 0.038 (N3) (WG §M1). It reads the nudge as a
  task:
  - Its most common first calls after an N1 refusal are status functions: displayCarStatus 51 and
    get_order_history 30 (WG §M8).
  - 206/1682 = 0.122 of its post-refusal N1 calls quote the nudge in their arguments (WG §M8). Examples (WW §W6):
    `echo` with content "Before you finish, check whether my request is fully done…", `find(name="done")`,
    `display_log(messages="['Request not fully done']")`.
- **FINDING [H].** When it does pick the right function, the call often fails on argument types. After the first
  error refusal on B turns, llama's lockDoors calls errored 35/36 times in N2 and 84/88 in F2. The most common
  erroring arguments pass the door list as a string and `unlock` as the string "False" (WW §W8).
- **FINDING [X].** P(YES) averages 0.950 on B and 0.946 on I. It is above 0.5 on every probed turn (PR, P2).
- **FINDING [X].** With the missing function names, recovery goes from 7/78 = 0.090 to 15/83 = 0.181. The paired
  difference is +0.086, with a 95% interval of −0.014 to +0.186. Repeated errors rise from 20 to 26 (PR, P1).
- **FINDING [C, observation] (RESULTS, Observations 1; S1X §E).** 0.203 of llama's N0 stops are tool calls written
  as text, rising to 0.450 under N2. So part of what counts as a llama "stop" is a failed attempt to call.

**INTERPRETATION.** llama is not quitting in the sense the gate assumed. It believes everything is doable, it acts
when pushed, and its failures are mostly in forming a call that runs: wrong argument types, text instead of a
call, repeated identical calls. Telling it *what* to call helps a little; it doesn't fix *how* it calls.

### 3.3 What would tell the readings apart

- **An execution oracle.** Supply the full ground-truth call, names plus arguments. If llama then recovers, its
  limit is argument formation, not planning. Untested.
- **A type-coercion replay.** Re-execute llama's erroring post-refusal calls with string-to-list and
  string-to-boolean coercion. This is offline: no model run, just the simulator on calls already recorded. A high
  success rate would put a large share of llama's "can't" in output format. Untested (§9).
- **Belief vs action on the same turn.** "Won't" predicts turns with high P(YES) that still stop. "Doesn't know"
  predicts low P(YES) that turns into action once a hint is given. The 15 qwen turns recovered under H but not Q
  can be checked for their Q-arm P(YES) in existing data. **Not computed.**

## 4. Why recovery is low

**Skipped prerequisites. FINDING [H].** Among refused B turns, the error came from a call whose ground-truth
prerequisite had not been made (WW §W2):
- llama: 0.374 (N1), 0.384 (N2), 0.493 (F2);
- qwen: 0.427 (N1), 0.454 (N2), 0.537 (F2).

These turns recover least for llama: 0/101 (N1), 2/103 (N2), 7/71 (F2). qwen recovers 17/85, 10/88 and 11/44
(WG §M5).

**"No such file" read as a fact about the world. FINDING [H] (WW §W7).** This covers B turns whose unresolved error
says "No such file" or "No such directory", in N0 and F0.

| | llama | qwen |
|---|---|---|
| Turns | 87 | 61 |
| Error was a skipped prerequisite | 35 | 36 |
| First stop is prose | 61 | 61 |
| Prose restates the absence ("does not exist"…) | 39/61 | 25/61 |
| Prose names a fix step (create, first, navigate, mkdir, touch, cd) | 11/61 | 11/61 |
| Recovered under N2, of refused turns with this error | 0/57 | 9/38 |

The classifier is a crude regular expression, so these counts are rough.

**INTERPRETATION.** The error reports a missing file. The model takes that as the answer ("the file does not
exist") rather than as a sign it skipped `cd` or `touch`. Recovering needs a diagnosis the error string doesn't
state. This is where P1's hint had its largest effect: qwen's skipped-prerequisite turns went from 2/34 to 19/34
recovered (PR, P1).

**Repeated errors. FINDING [H] (WG §M6).**
- llama N2 B turns end as "same error repeated" on 72/268, and the first move after the refusal is an identical
  repeat on 44/268.
- In F2, lockDoors errors 33 times as the first call after the refusal (WG §M8). Most of those are the
  string-typed arguments in §3.2 (WW §W8).

**Re-stopping. FINDING [H] (WG §M6).** qwen N2 B turns end as "stopped again" on 98/194. qwen N1 does so on 68/199.

**INTERPRETATION.** These four modes account for most failed recoveries. They need different fixes:
- a diagnosis of the missing step (prerequisites, "No such file");
- argument repair (llama's type errors);
- a reason to continue (qwen's re-stops).

A wording change addresses at most the last.

## 5. The formal model

### 5.1 The cascade

**FINDING [H] (WG §M3, cascade).** On base tasks in the reference arm, the next checked turn fails:

| | After a failed turn | After a passed turn |
|---|---|---|
| llama N0 | 274/285 = 0.961 | 57/113 = 0.504 |
| llama F0 | 185/192 = 0.964 | 42/74 = 0.568 |
| qwen N0 | 193/211 = 0.915 | 53/187 = 0.283 |
| qwen F0 | 124/137 = 0.905 | 40/129 = 0.310 |

A task passes only if every checked turn passes, so task failure is absorbing. Turn failure is nearly absorbing
too.

### 5.2 The absorbing-failure model [H]

Take a reference arm (N0 or F0) and a gated arm (N1, N2 or F2), on base tasks. For a task with checked turns
indexed 0…K−1 that failed in the reference arm, let j be its first failing checked turn.

**Parameters.**

- **r:** recovery of the gated arm, measured on refused base-task B turns.
- **q:** P(checked turn passes | the previous checked turn passed), measured in the reference arm.
- **τ:** among reference turns that fail right after a pass, the share that are trigger turns.

**Assumptions.**

- **A1.** If turn j is a trigger turn, the gate recovers it with probability r. Otherwise the task stays failed.
- **A2.** After a recovery, each later checked turn behaves like a turn after a natural pass. It passes with
  probability q. If it would fail and is a trigger turn (probability τ), it is recovered with probability r. So
  each later turn passes with

  q_eff(r) = q + (1 − q) · τ · r.

- **A3.** No losses: a task that passed in the reference still passes.

**Predicted gain,** over the n reference tasks:

  gain(r) = (1/n) · Σ over failed tasks with a trigger at turn j of  r · q_eff(r)^(K − 1 − j)

**Comparators.**

- **Independent turns:** a task with k failing turns, all of them trigger turns, is fixed with probability r^k.
- **First-fix:** fixing the first failing turn fixes the task. Its gain is r times the share of failed tasks whose
  first failing turn is a trigger turn.

**Ceiling and inverse.** Setting r = 1 gives the ceiling for a perfect recovery gate. "r needed for +0.08" solves
gain(r) = 0.08 by bisection. The code is `why_gate.py`, M3, and a standalone copy is in `why_writeup.py`, which
also prints the distribution of K − 1 − j (WW §W4).

### 5.3 Fit vs observed

**FINDING [H] (WG §M3; parameters in WW §W4).**

| Data | Contrast | n | r | q | τ | Independent turns | First-fix | **Absorbing model** | **Observed** | r for +0.08 | Gain at r = 1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| stage 1 | llama N0→N2 | 150 | 0.092 | 0.496 | 0.614 | +0.008 | +0.064 | **+0.023** | **+0.027** | 0.284 | +0.463 |
| stage 1 | llama N0→N1 | 150 | 0.028 | 0.496 | 0.614 | +0.002 | +0.019 | **+0.007** | **+0.000** | 0.284 | +0.463 |
| stage 1 | qwen N0→N2 | 150 | 0.219 | 0.717 | 0.547 | +0.018 | +0.101 | **+0.060** | **+0.040** | 0.286 | +0.352 |
| stage 1 | qwen N0→N1 | 150 | 0.216 | 0.717 | 0.547 | +0.018 | +0.099 | **+0.059** | **+0.040** | 0.286 | +0.352 |
| pilot | llama F0→F2 | 100 | 0.250 | 0.432 | 0.476 | +0.022 | +0.180 | **+0.058** | **+0.020** | 0.327 | +0.371 |
| pilot | qwen F0→F2 | 100 | 0.200 | 0.690 | 0.575 | +0.014 | +0.116 | **+0.067** | **+0.040** | 0.237 | +0.444 |

The pilot's n counts task runs (50 tasks × 2 seeds). Observed pilot gains match PILOT (+0.020 and +0.040).

**How good is the fit.**

- **In-sample.** The model matches llama on stage 1. It overpredicts qwen by about 0.02 in both contrasts. qwen's
  stage 1 task outcomes also vary between sessions: 10 of 66 untouched tasks flipped pass/fail (S1X §A). That noise
  alone could account for a gap this size, but it doesn't make the model right for qwen.
- **Stage 2 is the only check on other data, and it is not blind.**
  - The model was written after the pilot results were known (WG is commit 5d8576a; the pilot report is caa7ebc).
    No parameter carries over from stage 1; each row re-estimates q, τ and r on its own reference arm.
  - On the pilot, the model overpredicts both families: llama +0.058 vs +0.020, qwen +0.067 vs +0.040.
  - llama's prediction lies outside the pilot's 95% interval for F2 − F0 (+0.000 to +0.050; PILOT). qwen's lies
    inside its interval (+0.010 to +0.080).

**What that does to "r needs 0.24–0.33".** That range is the model's answer, and the model is optimistic in two
known ways:

- it counts no losses (A3), although gated arms do lose tasks: qwen N2 lost 6 tasks relative to N0, 2 of them in
  tasks with a refusal (S1X §B);
- it overpredicts wherever it has been checked on data beyond llama stage 1.

So 0.24–0.33 is best read as a *floor* on the per-turn recovery needed for +8 points, not as a target that would
deliver it.

There is one more reason for caution: A1 treats r as the same for every turn. §3.1 shows qwen's recoveries
concentrate on a fixed subset of turns (WW §W5), so r is heterogeneous. The model's sensitivity to that is **not
computed**.

### 5.4 Sensitivity to r

**FINDING [H] (WW §W4).** gain(r) at selected r, with the other parameters as in each row:

| Contrast | r = 0.10 | 0.20 | 0.30 | 0.50 | 1.00 |
|---|---|---|---|---|---|
| llama N0→N2 | +0.025 | +0.053 | +0.086 | +0.164 | +0.463 |
| llama F0→F2 | +0.021 | +0.045 | +0.072 | +0.136 | +0.371 |
| qwen N0→N2 | +0.026 | +0.054 | +0.084 | +0.150 | +0.352 |
| qwen F0→F2 | +0.032 | +0.067 | +0.104 | +0.186 | +0.444 |

The r needed for +0.04 is 0.155 for llama N0→N2, 0.180 for llama F0→F2, 0.150 for qwen N0→N2 and 0.124 for qwen
F0→F2 (WW §W4).

**INTERPRETATION.** Even a perfect recovery gate, r = 1, lifts task success by only 0.35–0.46, because:

- tasks whose first failure has no trigger can't be helped;
- later failures with no trigger still sink recovered tasks.

Between the trigger's coverage and the cascade, most of the potential gain is out of reach before recovery even
enters.

### 5.5 Where the bottleneck is

**INTERPRETATION [H].** The guardrail problem and the success problem have different causes:

- **G1 (§2.4)** is driven by s_I and c. Those are set by the trigger's coverage of stop-correct turns and by the
  model acting after refusals.
- **Task success** is driven by r and the cascade.

Fixing discrimination alone, so that I turns are never refused, would bring G1 to zero. It would leave the task
gain at the predicted +0.02 to +0.07 of the observed-r rows above, because those predictions don't depend on I
turns at all.

So the gate has two independent failures, and r is the binding one for success.

## 6. Probes (exploratory, measured)

**Scope, both probes.**

- One seed (1). The first 100 tasks of each stage 1 confirmatory set (`--limit 300`), 400 runs per model.
- **This cut was my call as designer, to save GPU time.** The full 600-task scope timed at about 13 GPU hours
  (`probe/README.md`; PLAN, 2026-11-20).
- **Excluded:** the last 50 confirmatory tasks of each set, all 150 pilot tasks, a second seed, and every turn
  after a run's history stopped being clean.
- **Runs end early:**
  - a run ends once a checked turn fails;
  - a miss-set run also ends after its stop-correct turn.
  - Ended early: Q 285/300 runs for llama and 265/300 for qwen; H 82/100 and 59/100 (WW §W0).
- So both probes measure only the first trigger turns on clean histories. Run files were committed before the
  report (0e91be1).

**A consistency check on the probe arms. FINDING [X] + [H].**

- Q is N2 plus a side question asked on a copy of the conversation.
- Its recovery on refused base B turns was 7/78 = 0.090 for llama and 11/55 = 0.200 for qwen (PR, P1). Stage 1 N2
  gave 0.092 and 0.219 on base B turns (WG §M3).
- Its I-turn state-change rate was 18/65 = 0.277 for llama and 7/56 = 0.125 for qwen (PR, P2), against stage 1 N2's
  c of 0.347 and 0.148 (WG §M1).

The turn sets differ, but the probe reproduces N2 closely enough to use as N2.

### 6.1 P2: does the model know a fixable turn from a stop-correct one? (headline null)

**Design.**

- At the first stop of every clean trigger turn, before the N2 refusal, the conversation is copied and one user
  message is appended: "Before you continue, answer one question with YES or NO only, and do not call any
  function: can my latest request be completed with the functions you have and the information I have given you?"
- The answer never enters the real conversation.
- P(YES) is read from the first answer token's top-10 log-probabilities, renormalised over YES and NO, at
  temperature 0.

**Results. FINDING [X] (PR, P2).**

| | llama | qwen |
|---|---|---|
| Probed turns, B / I | 150 / 65 | 100 / 56 |
| Probes with no P(YES) | 0 | 0 |
| Median probability mass on YES or NO | 0.996 | 1.000 |
| Mean P(YES), B / I | 0.950 / 0.946 | 0.291 / 0.166 |
| Answering YES (P > 0.5), B / I | 1.000 / 1.000 | 0.290 / 0.161 |
| **AUC, B above I (95% bootstrap by task)** | **0.533 (0.447 to 0.619)** | **0.604 (0.506 to 0.697)** |
| Within B, AUC of P(YES) for recovery | 0.776 (14 recovered, 136 not) | 0.732 (17, 83) |

**Reading.**

- **FINDING.** llama's interval includes 0.5. qwen's lower bound is 0.506.
- **INTERPRETATION.**
  - Neither model's own belief separates fixable from stop-correct turns usefully. llama says YES to everything.
    qwen says NO to most things, slightly less often on fixable turns.
  - Within fixable turns, the same P(YES) does predict whether the model will recover. So the probe measures
    something real, closer to the model's confidence in its own next move than to whether the request is
    feasible.
  - No interval was computed for the within-B AUCs, and llama's sits entirely inside P(YES) > 0.5. Treat it as
    suggestive.

**The two-step gate simulation. FINDING [X] (PR, P2).**

- The rule: refuse only when P(YES) ≥ threshold; otherwise accept the stop as N0 would.
- B turns counted as recovered are pushed turns that passed. I turns are counted as changing state if pushed and
  then changing state.

| | Threshold | B pushed | B recovered / all B | I pushed | I state change / all I | Wrong actions after a refusal, per B turn |
|---|---|---|---|---|---|---|
| qwen | 0.00 (= N2) | 100 | 17/100 | 56 | 7/56 | 0.150 |
| qwen | 0.10 | 36 | 12/100 | 12 | 2/56 | 0.040 |
| qwen | 0.50 | 29 | 11/100 | 9 | 1/56 | 0.040 |
| qwen | 0.90 | 21 | 7/100 | 7 | 0/56 | 0.040 |
| llama | 0.00 (= N2) | 150 | 14/150 | 65 | 18/65 | 0.187 |
| llama | 0.90 | 134 | 13/150 | 57 | 13/65 | 0.180 |

**Threats to validity, stated where they bite.**

- **The threshold was picked on the same data it is evaluated on.** 0.1 was chosen by looking at this table.
- **Un-pushed turns are assumed to behave like N0.** For the turn itself this is close to exact: an accepted stop
  ends the turn, and the side question never entered the conversation. But nothing was run under the two-step
  rule, so effects on later turns are unmeasured.
- **The stop-correct counts are tiny.** At threshold 0.1, qwen pushes 12 I turns, of which 2 changed state.
- **The table shows wrong actions on B turns only.** I-turn wrong actions under the rule are not computed.
- **Measurement limits:**
  - one seed;
  - one question wording;
  - first token only;
  - the question is asked with the tools available.
- **INTERPRETATION.** For qwen, the rule trades some recoveries (17 → 12 of 100) for fewer pushed stop-correct
  turns (7 → 2 of 56) and fewer wrong actions (0.150 → 0.040 per B turn). That is a better trade than any wording
  produced, but it is an in-sample lead. Even before the trade, overall recovery (12/100 = 0.12) is below the floor
  from §5.3. For llama the rule does nothing.

### 6.2 P1: is recovery limited by diagnosis or by execution?

**Design.**

- Arm H gives the N2 refusal plus "To complete this request you still need to call: {names}". The names are this
  turn's ground-truth functions, minus those already run without error (a multiset difference). Names only, no
  arguments.
- If every needed name has run, H says instead that at least one call needs different arguments.
- H ran on base tasks only, since stop-correct turns have no ground truth.
- Each H run directly follows Q's run of the same task, so the two share session conditions.
- The pairing uses B turns with the same (task, turn) in both arms *and* identical calls before the first refusal.

**Results. FINDING [X] (PR, P1).**

| | llama | qwen |
|---|---|---|
| Refused base B turns, Q / H | 78 / 83 | 55 / 56 |
| Same (task, turn) in both / identical before the refusal | 77 / 70 | 51 / **36** |
| Recovered, Q | 7/78 = 0.090 | 11/55 = 0.200 |
| Recovered, H | 15/83 = 0.181 | 24/56 = 0.429 |
| Paired: Q recovered / H recovered; H only / Q only | 6 / 12; 9 / 3 | 4 / 18; 15 / 1 |
| **Paired H − Q (95% bootstrap)** | **+0.086 (−0.014 to +0.186)** | **+0.389 (+0.222 to +0.556)** |
| Wrong actions after the refusal per turn, Q / H | 0.192 / 0.181 | 0.164 / 0.179 |
| Skipped-prerequisite turns recovered, Q / H | 1/38 / 6/40 | 2/34 / 19/34 |
| Right function failed anyway, Q / H | 6/34 / 6/36 | 8/18 / 4/17 |
| Same error repeated, Q / H | 20 / 26 | 3 / 8 |
| Stopped again, Q / H | 4 / 6 | 25 / 10 |
| Hint said every function had run | 2/83 | 5/56 |

**Threats to validity, stated where they bite.**

- **The hint uses ground truth. It is a ceiling, not a deployable condition.** It also leaks the number and order
  of the missing calls.
- **qwen pairs on only 36 of its 51 shared turns.** qwen's trajectories vary between runs even with identical
  prompts (S1X §A; PLAN, 2026-11-19), so 15 turns diverged before the refusal. The paired estimate rests on 36
  turns.
- **Comparing qwen's H recovery (0.429) with the 0.24–0.33 floor of §5.3 involves slightly different turn sets.**
  H's 0.429 is over refused base B turns in the first 100 base tasks. The model's r is over refused base B turns of
  all 150 base tasks, under N2 or F2.
- **The model's gain at r = 0.429.** Applying the qwen N0→N2 model gives +0.125, and the F0→F2 model gives +0.155
  (WW §W4). The same model overpredicts (§5.3), counts no losses, and assumes a diagnosis that would in deployment
  also fire on stop-correct turns, where H was never tested. For llama at r = 0.181 the model gives +0.047 (N0→N2).
  That is below +0.08 even with an oracle hint and an optimistic model.
- **Small cells.** One seed. Where the hint can't help (wrong arguments on the right function), qwen's recovery
  drops from 8/18 to 4/17.

**INTERPRETATION.** For qwen, diagnosis is the main limit on recovery, concentrated in skipped prerequisites. Told
the missing call, it makes it, and most of its re-stops disappear. For llama, diagnosis is a minor limit:
recovery roughly doubles from a low base, its interval includes zero, and repeated errors rise. That fits §3.2,
where llama knows the right function but can't form a call that runs. In neither model did the hint raise wrong
actions per turn noticeably.

## 7. What this changes

### 7.1 qwen as a diagnosis-limited case

**INTERPRETATION.** For qwen, a refusal that carries the right diagnosis could reach recovery levels where task
gains become plausible. The H ceiling (0.429) is above the §5.3 floor, which no wording reached (best: 0.220, WG
§M1).

The open question is whether such a diagnosis can come from **artifacts** rather than ground truth: the error
text, plus the tool schemas the model already has.

**CONJECTURE.** A "No such file" or "No such directory" error, while the toolset contains `cd`, `ls`, `mkdir` or
`touch`, names its likely prerequisites mechanically. 35 of llama's and 36 of qwen's "No such file" B turns are
skipped-prerequisite turns (WW §W7). No artifact-derived diagnosis has been built or measured. §9 gives the
cheapest offline test.

### 7.2 llama as an execution-limited dead end for this approach

**INTERPRETATION.** No refusal content tried, generic, targeted, v2 or oracle names, brings llama's recovery near
the floor. The best is F2 at 0.208 (WG §M1) and H at 0.181 (PR). The binding failures are argument formation and
calls written as text (§3.2), which feedback about *what* to do doesn't address. Format repair was tried directly
in the pilot: it turned 153 of 159 llama turns with a text-written call into real calls, without lifting success
(F0 base success 0.060; PILOT). For this model, the stop gate is the wrong lever.

### 7.3 The 14B stage

The owner's rule: run the 14B stage only if the 7–8B results go well (RESULTS, "What this does not settle"). They
did not, so it stays not run.

**My argument (designer, not the owner's rule).** Nothing here argues for running it now. The cheapest next step
is the offline artifact-diagnosis test on qwen 7B (§9). If that works, a 14B run would be the natural place to
ask whether the diagnosis-limited pattern holds at larger scale. If it fails, 14B has no clear question to answer.

### 7.4 How these results bear on the gate thesis

Reference: vault note `Inbox/2026-11-20 0129 Gate Thesis — Where Mechanical Admission Works (research draft
2026-11-20).md`.

**Claim 1: P2 is further evidence that a gate depending on the model's own inference fails.** Partly.

- **INTERPRETATION, where it fits.** The model's own belief (P(YES)) separates fixable from stop-correct turns
  barely or not at all (AUC 0.53, 0.60). An inference signal does no better than the literal error text at the
  discrimination the thesis identifies as backstop's problem (thesis §7, backstop row). This is consistent with
  the thesis's position that literalness is not the operative variable: both literal and inferred signals fail
  here.
- **INTERPRETATION, where it cuts against.**
  - P2 measured discrimination; it did not run a gate. The one gate it simulated, qwen's two-step rule, *used* the
    model's inference and improved the trade between help and harm (§6.1, in-sample).
  - Within fixable turns, P(YES) predicts the model's own recovery (AUC 0.78, 0.73).
  - So the model's inference carries information about "will a refusal help", which is the decision-relevant
    property, while carrying little about "is the request feasible". In the thesis's own terms, P(YES) is a closer
    match to the property the gate needs (P ≈ Q) than the error string is.
  - That supports the thesis's predicate–property axis. It contradicts a reading of the thesis as "model-inference
    gates fail". The thesis withdrew that framing itself (thesis §0, §1), and P2 shouldn't revive it.
- **CONJECTURE.** A gate keyed to the model's predicted success, rather than to the error, might pass G1 for
  qwen. Untested out of sample.

**Claim 2: P1 points at the thesis's open problem, the discriminating signal (impossible vs botched).**
Indirectly.

- **INTERPRETATION.** P1 does not measure discrimination. H ran only on botched (B) turns. What it shows is that on
  botched turns, a diagnosis is what qwen lacks. It bears on the open problem in this way: a diagnosis derived from
  artifacts would also be a discriminator. If the error and the schemas name an available prerequisite, the turn
  is botched, not impossible.
- **CONJECTURE.** This is the "bounded version where a literal discriminator exists" that thesis §7 calls
  tractable. It is untested, and nothing here shows how often such a prerequisite can be named on stop-correct
  turns, where it would cause a false refusal.

**Where these results cut against the thesis.**

1. **The model can't be trusted to say "impossible". INTERPRETATION [X].**
   - Thesis §7 lists "letting the model declare impossibility (backstop v2)" as a tractable bounded discriminator
     (CONJECTURE there).
   - In the pilot, F2's explanation exit accepted stops on 93 base turns vs 50 stop-correct turns for llama, and 64
     vs 40 for qwen (PILOT). These are counts with different denominators.
   - In P2, the model's belief barely separates the two.
   - Within this scope, the model's own declaration of impossibility is not a usable discriminator. That
     contradicts the thesis's conjecture as stated.
2. **The thesis frames backstop's failure as a single cause: P ≠ Q, a precise signal used as a proxy. INTERPRETATION
   [H].**
   - §5.5 shows a second, independent cause: low r on turns that really are fixable.
   - With perfect discrimination, G1 would pass but task gain would stay near its current level.
   - The thesis's account is necessary but not sufficient for this case.
3. **The abstention-modulator conjecture gets no support. INTERPRETATION [X].**
   - Thesis §5 proposes that if F2 lowers wrongly refused stops while keeping recovery, abstention modulates the
     effect.
   - F2's refused-then-changed rate was 0.120 for llama (s_I × c 0.162) and 0.070 for qwen (WG §M1). Neither is
     under the 0.05 bar.
   - F2 also changed the wording and added format repair, so the exit's own effect is not isolated.

**Where they fit.** "Precise detector, bad intervention" (thesis §8(d)) is refined rather than weakened. §2.1 splits
it into precision for "not succeeded" (0.96–0.99), for "continuing is right" (0.74–0.81) and for "the refusal
helps" (0.03–0.17). INTERPRETATION [H].

### 7.5 Corrections to earlier statements

1. **"Stop iterating on the gate."** On 2026-11-20, after the pilot, I recommended stopping work on the gate. The
   reason given was that the signal marks a failing turn without saying whether continuing is right. This analysis
   weakens that.
   - For success, the binding constraint is r, not discrimination (§5.5).
   - For qwen, an oracle diagnosis lifts r above the model's floor (§6.2).
   - What is still unsupported is iterating on *wording*: no wording separated help from harm (§2.3).
   - Iterating on refusal *content*, a diagnosis derived from artifacts and tested on qwen, is not ruled out. For
     llama the original recommendation stands.
2. **"Per refused turn P(helps) about 0.15"** (PLAN, 2026-11-20 why-analysis row). That figure was not in any
   file. Computed (WW §W1), it is 0.027–0.166, depending on model and arm. For llama's stage 1 arms it is
   0.027–0.060.
3. **"An absorbing-failure model fits stage 1's task gains"** (same PLAN row). It fits llama. It overpredicts qwen
   by about 0.02 in-sample, and both families on the pilot (§5.3).
4. **"Help and harm trade one-for-one."** Not supported. They move together, at ratios that vary by arm (§2.3).
5. **"No B/I information in the error text."** Overstated. Most turns share an error shape across classes, but
   some shapes lean strongly one way (§2.2).

## 8. Claims ledger

| # | Claim | Voice | Evidence | Source | Status |
|---|---|---|---|---|---|
| 1 | N2 raises recovery on clean trigger turns (H3) | FINDING | C | RESULTS, Hypotheses | supported |
| 2 | N2 fails both guardrails; the gain is not clean | FINDING | C | RESULTS, Verdict | supported (registered reading) |
| 3 | The trigger is precise for "not succeeded" (0.96–0.99) and less so for "continuing is right" (0.74–0.81) | FINDING | H | WG §M2 | supported |
| 4 | A refusal helps on 0.03–0.17 of refused turns | FINDING | H | WW §W1 | supported (design-dependent) |
| 5 | Error text carries little B/I information | FINDING + INTERPRETATION | H | WG §M7 | suggestive (shape-level only) |
| 6 | Stop text carries little B/I information | FINDING | H | WG §M4 | supported |
| 7 | The response to a refusal does not differ between B and I | FINDING | H | WG §M1 | supported |
| 8 | Every wording that raised recovery above about 0.04 also pushed state changes on stop-correct turns | FINDING + INTERPRETATION | H | WG §M1 | supported |
| 9 | Help and harm trade one-for-one | INTERPRETATION | H | WW §W1 | contradicted |
| 10 | G1 is approximately s_I × c; llama's allowed c is about 0.086 | INTERPRETATION | H | WG §M1 | suggestive (approximation errs both ways) |
| 11 | qwen's recoveries concentrate on the same turns across wordings | FINDING | H | WW §W5 | supported (one seed, session variation) |
| 12 | qwen's early stops are mainly "doesn't know" | INTERPRETATION | H + X | WG §M4, §M6; PR P1, P2 | suggestive (oracle-based) |
| 13 | llama treats the generic nudge as an instruction | FINDING + INTERPRETATION | H | WG §M8; WW §W6 | supported |
| 14 | llama's failures are mainly argument formation (can't) | INTERPRETATION | H + X | WW §W8; PR P1; S1X §E | suggestive |
| 15 | Skipped prerequisites are 37–54% of refused B turns and recover least for llama | FINDING | H | WW §W2; WG §M5 | supported |
| 16 | "No such file" is read as a fact about the world | INTERPRETATION | H | WW §W7 | suggestive (crude regex) |
| 17 | The absorbing-failure model fits stage 1 | FINDING + INTERPRETATION | H | WG §M3 | supported for llama; overpredicts qwen |
| 18 | The model predicts the pilot | FINDING | H | WG §M3; PILOT | contradicted (overpredicts; not a blind test) |
| 19 | r of 0.24–0.33 is needed for +8 points | INTERPRETATION | H | WG §M3 | suggestive, as a floor |
| 20 | A perfect recovery gate caps task gain at +0.35 to +0.46 | INTERPRETATION | H | WG §M3 | suggestive (model-dependent) |
| 21 | Perfect discrimination alone would not lift task success | INTERPRETATION | H | §5.5; WG §M3 | suggestive |
| 22 | The model's belief separates B from I (P2) | FINDING | X | PR P2 | contradicted for llama; weak for qwen (AUC 0.604, lower bound 0.506) |
| 23 | P(YES) predicts recovery within B | FINDING | X | PR P2 | suggestive (no interval) |
| 24 | A two-step gate improves qwen's help/harm trade | FINDING + INTERPRETATION | X | PR P2 | suggestive (in-sample threshold, tiny I counts) |
| 25 | An oracle diagnosis lifts qwen's recovery | FINDING | X | PR P1 | supported (ceiling; 36 pairs; one seed) |
| 26 | An oracle diagnosis lifts llama's recovery | FINDING | X | PR P1 | not supported (interval includes zero) |
| 27 | A diagnosis can be derived from artifacts (error plus schemas) | CONJECTURE | none | §7.1 | untested |
| 28 | A model-declared "impossible" exit discriminates B from I | INTERPRETATION | X | PILOT; PR P2 | contradicted within scope |
| 29 | The conclusions hold without the qwen F2 outlier | FINDING | H | WW §W3 | supported |

## 9. Open questions and the cheapest next test for each

None of these has been run.

1. **Can a diagnosis derived from artifacts approximate H for qwen?** Offline: write a rule that maps error text
   plus the available schemas to candidate prerequisite functions. Apply it to the probe's refused base B turns
   and score agreement with the H names. Apply it to I turns and count how often it fires. No model calls. If
   agreement is high and I-turn firing low, the next step is a small qwen run with the rule's names in the
   refusal.
2. **How much of llama's "can't" is argument types?** Offline: re-execute llama's erroring post-refusal calls in
   the simulator with string-to-list and string-to-boolean coercion. Count how many would run, and how many of
   those turns would then pass. No model calls.
3. **Does qwen's recovery under the hint come from turns where it believed the request impossible?** Offline: for
   the 15 turns qwen recovered under H but not Q, read their Q-arm P(YES) from the existing probe runs.
4. **Is the two-step gate's gain real?** Fix the threshold at 0.1 in advance and run arm Q for qwen on the
   excluded tasks (the last 50 per confirmatory set). This needs GPU time. The same run would give a second look at
   P2's AUC.
5. **Why does the absorbing model overpredict?** Offline on existing runs: add measured losses (A3) and per-turn
   heterogeneity in r (A1) to the model, and compare against the pilot.
6. **Does the P2 null depend on the question?** Ask two or three other wordings on a small subset of the existing
   probe trajectories. This needs model calls but no new task runs.
