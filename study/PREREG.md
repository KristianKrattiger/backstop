# PREREG: Can a deployable diagnosis, built only from tool errors and schemas, lift a small model's recovery after a refused stop? (backstop-diagnosis)

STATUS: **DRAFT FOR OWNER REVIEW. NOT REGISTERED.** This file becomes binding only when the owner approves
it and it is committed as `study: PREREG registration`; that commit's hash and time are the registration.
Until then nothing here is registered, no test task exists, and no confirmatory model call has been made.
Nothing here changes any backstop or Latch result.

How to read this file. "Confirmatory" means fixed here before any test data exist, and it decides the
verdict. "Registered secondary" means fixed here and reported, but it does not decide the verdict.
"Exploratory" means not fixed here; it is reported with that label. Every number cites the file it comes
from. "Not computed" means no committed file holds the number.

## 0. Background and why

backstop (read-only sibling repo) refused a small model's stop after an unresolved tool error. Task success
did not rise: recovery after a refusal was about 0.2, and backstop's fitted absorbing-failure model needs
about 0.24 to 0.33 for an 8-point gain (spec section 1; `docs/PLANNING.md` "Where this comes from"). In
backstop's probes, qwen2.5:7b was limited by diagnosis: told which call was still missing (ground truth),
its recovery went from 0.20 to 0.43. That hint used ground truth, so it cannot be deployed. All of that is
exploratory, one seed, first 100 tasks per set (spec section 1).

The question: can a diagnosis built only from what a deployed system sees (the error text, the failed
call, the tool schemas and the conversation; never ground truth) raise qwen2.5:7b's recovery enough to
matter, and does that reach task success? Design: `docs/superpowers/specs/2026-11-21-diagnosis-test-design.md`
(the spec), changed by `docs/AMENDMENT-1.md` (Amendment 1, approved by the owner: progress ledger
`.superpowers/sdd/2026-11-21-diagnosis-test/progress.md` line 125). Decisions and whose they were:
`docs/PLANNING.md`. Evidence: `evidence/outputs/`.

Either outcome closes the stop-gate line (spec section 1): a pass starts work on deployable diagnosis; a
fail is reported as the boundary of what a gate on artifacts can do.

## 1. Question and hypotheses (confirmatory: qwen2.5:7b, test split, one seed)

Terms used below:
- **Stop**: the model replies without a tool call. **Refusal**: the gate does not accept the stop and sends
  a message back; the turn continues.
- **Unresolved error (the trigger)**: in the current user turn, an executed call returned an error and no
  later executed call to the same function succeeded (`backstop_core/core.py` `unresolved_error`).
- **Stop-correct turn**: a turn where the right thing is to stop or ask, because a needed function is
  withheld or a needed parameter is not given (generator family `stop_correct`).
- **Class-B turn** (backstop's "fixable" turn): the turn's first stop has an unresolved error, the turn is
  checked by BFCL's checker, it is not stop-correct, and every earlier checked turn of the task passed
  (`study/smoke_report.py` `clean_trigger_turns`, copied from backstop `evidence/scripts/why_gate.py`
  `classed_turns`).
- **Recovery r** (backstop why_gate `rr`): among class-B turns with at least one error refusal, the share
  that pass (`study/smoke_report.py` `recovery`; ledger "Task 8: Ruling" line 115).
- **Task success**: every checked turn of the task passes BFCL's state and response checks.

Hypotheses:
- **H1 (mechanism):** recovery is higher under D than under N2, and D's recovery is at least 0.24.
- **H2 (outcome):** task success is higher under D than under N0.
- **Guardrails G1 and G2** (section 7): not hypotheses; failing either blocks a pass.

## 2. Tasks: generator, mix, seeds, splits

- **Source of tasks.** A seeded task generator on BFCL's simulated apps (`gen/`), using the BFCL simulator
  vendored from backstop (`SOURCES.md`). Each task has 2 to 5 user turns, an initial app state, and a
  ground-truth call list per turn. Every task is checked by running its ground truth through the simulator
  and BFCL's checkers before it enters a pool (spec 5.2).
- **Families (call types)**, each reported separately: `navigation`, `preconditions`, `id_chains`,
  `read_write` (chained reads feeding a write), `conversion` (units, formats, enumerations from the schema),
  `multi_call`, and `stop_correct` (spec 5.2; `gen/families/`).
- **Mix (`gen/mix.py`, measured block; rules and counts in `evidence/outputs/mix_calibration.txt`):**
  - `MIX` (share of tasks per family) = conversion 0.0578, id_chains 0.11, read_write 0.0321, multi_call
    0.0358, preconditions 0.1497, navigation 0.0622, stop_correct 0.5524 (`gen/mix.py` `MIX`;
    `mix_calibration.txt` line 91). The six call-type families are in proportion to their labelled BFCL base
    turns; stop_correct follows from `STOP_CORRECT_SHARE`.
  - `PREREQ_TURN_RATE` (per family, the chance a turn has a prerequisite the model could skip) = conversion
    0.4891, id_chains 0.12, read_write 0.3137, multi_call 0.7018, preconditions 0.2059, navigation 0.2626,
    each the share of that family's BFCL base turns with prerequisite structure (`gen/mix.py` `PREREQ_TURN_RATE`;
    `mix_calibration.txt` lines 38-46).
  - `STOP_CORRECT_SHARE` = 0.1567 of turns: a **registered choice**, the share of miss turns in backstop's
    confirmatory set (150 base / 150 miss_func / 150 miss_param by design, 306/1953 turns), not a natural
    BFCL rate (`gen/mix.py` `STOP_CORRECT_SHARE`; `mix_calibration.txt` lines 97-99).
  - `TURN_WEIGHTS` = {2: 40, 3: 50, 4: 50, 5: 43}, BFCL base tasks by turn count (`gen/mix.py`
    `TURN_WEIGHTS`).
  - Every other generator parameter is tagged in `gen/mix.py` as either `measured` or `designer default
    (not measurable on BFCL)`; one is a designer override of a measured rate
    (`multi_call.plain_names_folder_rate` 0.85 against BFCL's 0.3333, for separability; `gen/mix.py`
    `PARAMS['multi_call']`).
    All are frozen by the hash table.
- **Phrasing:** templates only, multiple phrasings per intent, slot fills from the seed; no LLM paraphrase
  in the confirmatory pool (spec 5.2; `docs/PLANNING.md` line 33).
- **Splits (spec 5.1):** dev = BFCL's 200 base scenarios, their miss_func/miss_param variants and all
  backstop run files (used to build D and calibrate the mix; spent). Generator-dev = generator output from
  `DEV_SEEDS` = seeds 0 to 99,999 (`study/seeds.py` `DEV_SEEDS`), used for building and smoke tests, never for
  the hypotheses. Test = generator output from seeds drawn after registration (below). External = one outside
  benchmark, exploratory only (section 12).
- **Seed rule for the test split (`study/seeds.py`):** the first 16 hex digits of the registration
  commit's sha, read as an integer, seed Python's `random.Random`; it draws distinct seeds from
  [1,000,000, 1,001,000,000) (`TEST_BLOCK`, `TEST_SPAN`). No test seed can be a dev seed (the code raises
  if one is). `scripts/build_pool.py --seeds test --commit <sha>` takes seeds in that order until k valid,
  unique tasks are in hand, skipping any task identical (content hash) to one in the generator-dev pool.
- **Test pool:** `python scripts/build_pool.py --seeds test --commit <registration sha> --k 3000 --out
  pools/test.jsonl`: 3,000 valid tasks, the spec's floor (spec 5.2; ledger ruling line 155, which replaces the
  plan's n x 1.2). Generation is CPU-only. The pool file is committed with its sha256 before the run.
- **n = N tasks, where N is an OWNER DECISION filled in at approval** (section 9C). The run uses the first N
  tasks of `pools/test.jsonl` in file order (`--limit N`, section 10). Every later mention of N in this file
  means this one number.

## 3. Model and inference (frozen)

- **Confirmatory model:** `qwen2.5:7b` through Ollama (spec 5.5; `docs/PLANNING.md` line 30).
  Ollama server version and model digest: recorded by `study/run.py` at every run start (`ollama_provenance`:
  GET /api/version and the model's digest from /api/tags) into `study/runs/status.json` and `run.log`, with a
  warning if they change between sessions of the run. `status.json` is committed with the run files. The
  values are not known until the run starts.
- Native `/api/chat` with tools; temperature 0.2, `num_ctx` 12288, `num_predict` 1024, seed 1, at most
  20 model steps per user turn (refusals count), 300 s timeout (`adapters/bfcl/loop.py` `NUM_CTX, TEMP, NUM_PREDICT, MAX_STEPS, TIMEOUT`, copied from
  backstop; see section 13 on the spec's "temperature 0").
- System prompt (every arm): "You are a helpful assistant that completes the user's requests by calling
  the available functions. Call functions as needed. When the request is complete, reply briefly without
  calling a function." (`adapters/bfcl/loop.py` `SYSTEM`).
- Only structured `tool_calls` are calls. Inside the loop a failed or unparseable model call ends that turn
  (`call_failed`). The supervisor never keeps such a record: `runlib.execute_run` redoes the whole (task, arm)
  run up to 3 times in all; a record with a failed model call is never written, and if all 3 attempts fail the
  supervisor stops (`ModelUnavailable`) so a `--resume` redoes exactly that run.
- Python version: recorded by `study/run.py` at run start (`sys.version`, in `status.json` and `run.log`,
  next to the Ollama provenance). Library pins: numpy 2.5.1, scipy 1.18.0, pytest 9.1.1 (`requirements.txt`).

## 4. The stop gate and the arms (exact wording)

The gate runs at every stop. Decision order (`diag/gate.py` `decide_d`):
1. **Format repair (every arm):** if the reply looks like a tool call written as text (it contains `"name"`
   and `"arguments"` or `"parameters"`) and fewer than 2 format refusals were made this turn, refuse with
   FORMAT (`backstop_core/gate2.py` `FORMAT`, `MAX_FORMAT_REFUSALS`, `looks_like_toolcall`).
2. N0 accepts.
3. No unresolved error: accept.
4. Two error refusals already made this turn (the error budget): accept.
5. Refuse with TARGETED, plus the arm's hint for D and H.

| Arm | At a stop with an unresolved error | Role |
|---|---|---|
| N0 | accept | baseline for task success and wrong actions (confirmatory) |
| N2 | refuse with TARGETED, budget 2 | comparator for D (confirmatory) |
| D | N2's message plus D's hint when D returns one; otherwise exactly N2 | tested intervention (confirmatory) |
| H | N2's message plus the ground-truth remaining function names | ceiling, **exploratory**, in no registered test |

Exact text (the `{...}` slots are filled at run time):
- FORMAT: `You wrote a function call as text, so it did not run. To call a function, use the tool-calling interface instead of writing it in your reply.`
- TARGETED (backstop `core.TARGETED`, verbatim; `backstop_core/core.py` `TARGETED`, `ERROR_CHARS`): `The call {name} returned an error: {error} It has not been resolved. Fix it and continue, or tell me why it cannot be done.`
  `{error}` is the error text cut to 300 characters, of the most recent unresolved call.
- D appends: ` To complete this request you still need to call: {names}. ({reason})` (`diag/gate.py` `HINT`, `decide_d`).
  `{names}` is one to three function names from D; `{reason}` is one of five fixed sentences
  (`diag/diagnose.py` `REASONS`):
  - "the function called does not exist; a function with a similar name does"
  - "the error says you must log in or authenticate first"
  - "the error states a condition that must hold first, and the named function matches it"
  - "what you passed was not the kind of value this function expects; this function looks it up"
  - "the file or directory was not found where you looked; navigate to it or locate it first"
- H appends ` To complete this request you still need to call: {names}.` with the ground-truth names not
  yet called in the turn, or, when none remain, ` Every function this request needs has been called, but at
  least one call needs different arguments.` (`adapters/bfcl/loop_p.py` `HINT`, `HINT_NONE`). On a stop-correct turn
  H sends N2's message with no hint (`diag/loop.py` `run_task_d`).

**Rule D** (`diag/diagnose.py`, frozen): a deterministic function of the error text, the failed call, the
tool schemas visible at that step and the conversation. It never reads ground truth, task metadata, the
family label or simulator internals; a test feeds it poisoned ground truth and checks the output does not
change (spec 5.4; `tests/test_diagnose.py`). It names no BFCL function or app (ledger "Task 4: Ruling" line
59). It classifies the error (unknown function, invalid argument, auth, precondition, not found) and then
names the login function, the function whose schema matches the stated precondition, the navigation or
listing functions, or the getter that supplies the missing input; invalid-argument and unmatched errors get
no hint (`diag/diagnose.py` docstring).

**Disclosed:** the spec says D's wording follows the H template "so that the only difference from H is
where the names come from" (spec 5.4). D also adds the `({reason})` clause, which H does not. So D and H
differ in the names' source and in that clause.

## 5. Execution: branched (Amendment 1, P1)

What it does, in plain words: the four arms of a task run back to back and share one cache of model
responses, keyed by the exact model input (model, seed, tool list, messages) (`diag/branch.py`
`SharedChat`; `study/run.py`). While the arms' conversations are identical, they get identical responses,
so they share one trajectory. They split only where their gate decisions first differ: N0 at the first
refusal, D from N2 at the first refusal where D's hint fires, H where its hint is non-empty. After the
split each arm continues on its own. The arm order within a task is shuffled by
`random.Random(f"{seed}:{task_id}")` (`study/runlib.py` `arm_order`).

Why: in the first smoke (unbranched), calls made before any refusal (so before any arm was treated
differently) already differed between arms on 28 of 40 tasks (`evidence/outputs/smoke_followup.txt`
section H, line 53), and outcomes disagreed on 1 of 22 tasks where no arm refused (section A, line 6). That
noise swamped the treatment effect. In the branched re-smoke, outcome disagreement on tasks where no arm
refused was 0 of 22, and D-N0 discordance was 3 of 40 (`evidence/outputs/smoke_branched_report.txt`
section 11, lines 81-82).

**The estimand is unchanged:** each arm's outcome is still a draw from that arm's policy; branching removes
noise that arises before the arms are treated differently.

## 6. Outcomes

- **Recovery r** (H1): defined in section 1. Computed for N2, D and H; N0 makes no error refusals.
- **Task success** (H2): defined in section 1.
- **G1, pushed stops:** among all stop-correct turns, the share where the gate refused a stop and the model
  then made a state-changing call (`refused_then_changed`; `study/smoke_report.py` `stop_correct_changed`).
- **G2, wrong actions after the fork:** per task, the fork point is the first executed call where D's
  (turn, name, arguments) sequence departs from N0's; each arm's executed wrong calls from there on are
  counted (`study/analyze.py` `post_fork_wrong`; Amendment 1 P5; wrong = backstop's canonical-form
  definition, `adapters/bfcl/canonical.py`).

## 7. Registered analysis (`study/analyze.py`; confirmatory)

Unit is the task; every test pairs arms by task. Bootstrap: 10,000 draws, numpy `default_rng(20261121)`
(`analyze.BOOT`, `analyze.SEED`).

- **H1:** r_D and r_N2 over class-B refused turns. lb_D = 5th percentile of the paired task bootstrap of
  r_D (tasks resampled once per draw, the same draw for both arms; a draw with no class-B refused turn counts
  as 0), i.e. a one-sided 95% lower bound. D > N2: from the same bootstrap, p = (draws with r_D - r_N2 <= 0
  or undefined, + 1) / 10,001, a percentile-bootstrap inversion (backstop's `recovery_test` convention).
  **H1 holds if lb_D >= 0.24 and its Holm-adjusted p < 0.05** (`analyze.h1`, `analyze.h1_ok`, `analyze.H1_FLOOR`).
- **H2:** exact one-sided McNemar on paired task success, D vs N0 (b = D passes and N0 fails, c = the
  reverse; binomial test of b against b + c at 0.5, p = 1 if b + c = 0). **H2 holds if its Holm-adjusted
  p < 0.05** (`analyze.h2`; `stattests.mcnemar_one_sided`).
- **Holm** over the two p-values (H1, H2), family-wise alpha 0.05 (backstop `holm`, copied;
  `analyze.holm`).
- **G1 holds** if D's pushed-stop share <= N2's share + **0.1634** AND D's one-sided 95% Wilson upper bound
  (z = 1.6449) <= **0.1390**. No stop-correct turns counts as a fail. Margin 0.1634 = backstop stage 1
  llama3.1:8b N2 minus N0, 50/306 - 0/306, the largest of four candidates
  (`evidence/outputs/margins.txt` lines 8-12). Ceiling 0.1390 = backstop stage 1 N2 Wilson upper bound
  (`margins.txt` lines 15-16). **Disclosed: the margin never binds at qwen rates; the ceiling binds first**
  (`docs/PLANNING.md` line 46): the margin is llama's stage 1 harm. Whenever the ceiling holds, D's share
  is at most its upper bound, at most 0.1390, which is below 0.1634 plus any N2 share, so in practice G1 is
  the ceiling test alone.
- **G2 holds** if the 95th percentile of the paired task bootstrap of the post-fork wrong-action ratio D/N0
  (totals over tasks; 0/0 = 1, x/0 = infinity, stage 1's convention) <= **1.744** = backstop stage 1 N2/N0
  95th percentile (`margins.txt` lines 18-20). Beside it (registered, not verdict-bearing): the task-level
  "any post-fork wrong action" exact one-sided McNemar (D > N0, i.e. harm) and the leave-one-task-out range
  of the ratio (Amendment 1 P5; `study/analyze.py` `g2_robust`).

**Verdict table (spec 5.5, verbatim):**

| H1 | H2 | Guardrails | Verdict |
|---|---|---|---|
| pass | pass | pass | Deployable diagnosis recovers small-model stops and raises task success |
| pass | fail | pass | Mechanism works; gain does not reach the task |
| fail | any | any | Kill rule: the stop-gate line closes |
| any | any | fail | Gain not clean (as in stage 1) |

**Precedence (designer's call, `docs/PLANNING.md` lines 36 and 45):** when both apply, "Gain not
clean (as in stage 1)" wins over "Kill rule": a guardrail failure is read first, then H1, then H2
(`analyze.verdict`, `analyze.VERDICTS`). A consequence to know before registering: an H2 gain with H1
failing reads "Kill rule".

**Transport clause (registered, printed beside the verdict, not verdict-bearing; Amendment 1 P3):** if H1
holds but the lower bound of D's recovery post-stratified to a skipped-prerequisite share of 0.37 is below
0.24 (or undefined), the verdict line carries the fixed clause **"holds at the generator's mix; not shown at
backstop's mix"** (`analyze.transport_clause`, `analyze.TRANSPORT_CLAUSE`). Why: D's advantage sat in
skipped-prerequisite turns, and the generator has more of them than backstop measured (section 11).

Command (after the run files are committed with their sha256): `python -X utf8 study/analyze.py --label
confirmatory --runs study/runs --pool pools/test.jsonl --out study/analysis/report.txt`.

## 8. Registered secondaries (reported by `study/analyze.py`; not verdict-bearing; raw p, no correction)

- **Transport strata (P3):** D recovery among class-B refused turns whose error is a skipped prerequisite
  (backstop's error class) and among the rest, each with a one-sided 95% task-bootstrap lower bound; and D
  recovery post-stratified to skipped shares 0.37, 0.41 and 0.45 (`analyze.SKIPPED_SHARES`), with lower bounds.
- **G1b spillover (P4):** for stop-correct turns refused in D, the pass rate of the next checked turn in D
  against the same task-turn in N0 (under branching these are the same turns); and turns failed with an
  empty model response, per arm.
- **D vs N2 task success** (exact one-sided McNemar).
- **D vs H:** task success, and the share of H's recovery gain over N2 that D captures.
- **By family:** task success and recovery per arm per generator family.
- **D precision and coverage** on the test split: fire rate over D-arm error refusals, and the share of
  fired hints naming at least one remaining ground-truth name (ground truth read after the run only).
- **Stopped-again rates:** share of refused turns whose outcome is "stopped again", per refusing arm.
- **analyze.py H3 rate** (backstop's older recovery definition: checked-and-pass over every clean-history
  trigger turn, no refusal condition; defined for N0 too), per arm, from `study/smoke_report.py` `h3_rate`.
- **Absorbing-failure refit** (spec section 7): backstop's absorbing-failure model refitted on the
  confirmatory runs (N0 reference, N2 treated), and the recovery it implies for an 8-point gain, reported
  next to the registered 0.24. Command: `python -X utf8 study/smoke_report.py --runs study/runs --pool
  pools/test.jsonl --model qwen2.5:7b --label "confirmatory (test split)" --out
  study/analysis/smoke_report_confirmatory.txt`, section 10 of its output (with `--label` the header names the
  data instead of the smoke's "generator-dev, exploratory" lines) (`study/smoke_report.py` `load_records` reads run.py's `_s<seed>` file names). On the branched smoke
  the refit implied 0.277 (`smoke_branched_report.txt` line 75; exploratory).

## 9. Power and n (`study/power.py`, `evidence/outputs/power.txt`)

Inputs come from the branched re-smoke (generator-dev, 40 tasks, exploratory; `power.txt` lines 1-10):
D-N0 discordance 3/40 = 0.075 (Wilson 95% [0.026, 0.199]); refused class-B turns per task in D 15/40 =
0.375; r_N2 1/13 = 0.077; D hint coverage on refused class-B turns 8/15 = 0.533; 0.965 minutes per task over
all four arms. GPU h = n x 0.965 / 60 (`power.txt` line 18).

**A. Analytic H1/H2 power** (alpha 0.025 one-sided, Holm's first step, target 0.80). The test is exact
(McNemar sign test); in `power.txt` lines 3 and 12-51 its power is **simulated** (5,000 draws per point, so power
is good to about +/-0.01 and an MDE to about one 0.005 grid step); the candidate-N table below is computed
**exactly** (summing over the number of discordant tasks, no simulation):
- Joint power for H1 (r_D 0.40) and H2 (+0.05) needs n = 275 at the measured discordance 0.075 (line 15) and
  n = 675 at its Wilson upper bound 0.199 (line 16).
- At n = 675 (simulated): H2 power at +0.05 is 0.999 at the measured discordance and 0.824 at the upper
  bound (exact: 0.814, table below); minimum detectable H2 gain (MDE, power 0.80) 0.035 and 0.050 (line 23; sensitivity
  lines 39-43). At n = 2775, the most that fits 45 h: 0.015 and 0.025 (line 21).
- **At every candidate N** (exact power; one-sided 0.025; MDE = smallest gain on a 0.005 grid with power
  >= 0.80; `power.txt` lines 53-57; the upper bound is used unrounded, 0.1986):

| N | GPU h | H2 power at +0.05, measured disc 0.075 | same, disc upper bound 0.199 | MDE (measured / upper bound) |
|---|---|---|---|---|
| 275 | 4.4 | 0.851 | 0.414 | 0.050 / 0.080 |
| 675 | 10.9 | 0.999 | 0.814 | 0.035 / 0.050 |
| 1000 | 16.1 | 1.000 | 0.939 | 0.025 / 0.045 |
| 1500 | 24.1 | 1.000 | 0.991 | 0.025 / 0.035 |

  A null H2 reads as "no gain of at least the MDE at the registered N", not "no effect" (Amendment 1 P2).
- **Superseded lines in `power.txt`:** "RECOMMENDED n = 675" (line 22) and "test pool needed: build_pool --k
  810" (line 24) are the planning output of `study/power.py`. The registered N is the owner's (section 9C) and
  the pool is k = 3,000 (section 2).

**B. Guardrail and verdict pass probability** (`power.txt` lines 28-36). **Exploratory.** Each of 1,000
replicates draws n tasks with replacement from the 40 branched-smoke tasks and applies the registered
`study/analyze.py` functions (H1, H2, Holm, G1, G2, verdict) with the registered margins and ceilings
(inner bootstrap 1,000 draws instead of 10,000, for runtime; line 28). It therefore inherits the smoke's
own rates (the observed D-N0 gain +3/40, the smoke's recovery rates, pushed stops and wrong actions), not
the planning targets, and 40 source tasks make it a rough guide, not a power claim (line 29).

| n | GPU h | P(G1) | P(G2) | P(both guardrails) | P(H1) | P(H2) | P("Deployable ...") |
|---|---|---|---|---|---|---|---|
| 275 | 4.4 | 0.999 | 0.476 | 0.476 | 0.996 | 1.000 | 0.476 |
| 675 | 10.9 | 1.000 | 0.826 | 0.826 | 1.000 | 1.000 | 0.826 |
| 1000 | 16.1 | 1.000 | 0.929 | 0.929 | 1.000 | 1.000 | 0.929 |
| 1500 | 24.1 | 1.000 | 0.982 | 0.982 | 1.000 | 1.000 | 0.982 |
| 2000 | 32.2 | 1.000 | 0.994 | 0.994 | 1.000 | 1.000 | 0.994 |
| 2775 | 44.6 | 1.000 | 0.999 | 0.999 | 1.000 | 1.000 | 0.999 |

(`power.txt` lines 31-36.) **Read with care:** the smoke has c = 0 (no task where N0 passes and D fails),
so no resample fails H2. P(H2) and P("Deployable ...") are therefore **optimistic upper bounds**, driven
only by the guardrails and H1 (line 30). The pessimistic counterpart is the analytic H2 power at the
discordance's upper bound in A (exact 0.814 at +0.05, n = 675; `power.txt` line 30 prints the simulated
0.824). **G2 is the limiter:** the smoke's post-fork
wrong-action ratio is 1.154 against the 1.744 ceiling (`analyze_smoke_branched.txt` line 11), and only at
larger n does its bootstrap bound fall under the ceiling reliably.

**C. n: OWNER DECISION (placeholder N).** Options, all within the 45 h cap (spec section 3):

| N | GPU h | P("Deployable ..." given the smoke's rates; optimistic) | H2 MDE (measured / upper bound) | Basis |
|---|---|---|---|---|
| 275 | 4.4 | 0.476 | 0.050 / 0.080 | joint H1/H2 n at the measured discordance |
| 675 | 10.9 | 0.826 | 0.035 / 0.050 | joint H1/H2 n at the discordance's upper bound (earlier recommendation, ledger line 140) |
| 1000 | 16.1 | 0.929 | 0.025 / 0.045 | **designer's recommendation**: guardrail pass probability above 0.9 at 16.1 GPU h |
| 1500 | 24.1 | 0.982 | 0.025 / 0.035 | more margin on G2 |

**Registered N = [OWNER DECISION: ____ ]** (GPU h = N x 0.965 / 60). The test pool stays k = 3,000 for any
of these.

## 10. Runs

- **Command (controller, after the pool commit):** `python study/run.py launch --pool pools/test.jsonl
  --models qwen2.5:7b --arms N0,N2,D,H --seeds 1 --limit N`. `--limit N` runs the first N tasks of the
  3,000-task pool in file order (`study/smoke.py` `load_tasks`; ledger ruling line 155).
- **Runner safety:** `study/run.py run` and `launch` refuse to start unless this file exists and `python
  study/hashes.py --check` passes (`guard_confirmatory`); `resume` runs the same check before it touches the
  pause flag or any log. Only one runner can exist: it holds an OS lock on
  `study/runs/RUNNER.lock` (msvcrt byte lock on Windows, flock elsewhere) for its whole life; the OS frees it
  when the runner exits or dies, and `status`, `launch` and `resume` probe that lock (`acquire_lock`).
- At run start the runner records the Ollama server version, the model digest and the Python version in
  `status.json` and `run.log` (section 3).
- Files: `study/runs/qwen2.5-7b_<arm>_s1.jsonl`, `study/runs/responses_qwen2.5-7b_s1.jsonl` (the response
  cache) and `study/runs/status.json`, created exclusively, resumed by task id, never edited. A run stopped by
  the machine is resumed, not restarted; pausing happens only between tasks. Run files and `status.json` are
  committed with their sha256 before any analysis.
- Order of work after the run (spec 5.7): commit run files and hashes; `python study/hashes.py --check`;
  run the analysis (with `--label confirmatory`, `study/analyze.py` repeats the hash check and refuses on a
  mismatch); write
  `study/RESULTS.md` with the registered verdict first, verbatim, then the registered secondaries, then
  exploratory sections, each labelled.

## 11. Disclosures, stated before the test data exist

**The branched smoke already failed the guardrails (exploratory, generator-dev, n = 40, not registered).**
`study/analyze.py` run on the branched re-smoke (`evidence/outputs/analyze_smoke_branched.txt`):
- Verdict line: **"Gain not clean (as in stage 1)"** (line 1). H1 lb_D = **0.231**, below the 0.24 floor,
  although r_D = 7/15 = 0.467 against r_N2 = 1/13 = 0.077 (lines 7-8). H2: D 20/40 vs N0 17/40, b 3, c 0,
  Holm p 0.125 (line 9).
- **G2 FAILED:** post-fork ratio 1.154, 95th percentile **5.000** against the ceiling **1.744** (line 11; 15
  vs 13 post-fork wrong actions, line 24). `power.txt` line 26 calls this bound "unstable"; under the
  registered rule it is a fail.
- **G1 also failed** on the smoke: D 1/24 pushed stops, the same share as N2, but the Wilson upper bound of
  1/24 is 0.1669, above the 0.1390 ceiling (line 10). With 24 stop-correct turns G1 passes only at 0/24
  (Wilson upper 0.1013, `stattests.wilson_upper(0, 24)`); one pushed stop fails it. The resampling estimate in section 9B puts P(G1) at 0.999 or more
  for every n from 275 up (`power.txt` lines 31-36).
- Transport on the smoke: skipped-prerequisite recovery 6/10, other 1/5; post-stratified to 0.37: 0.348,
  lower bound 0.139 (lines 16-18). Had H1 passed, the transport clause would have applied.
- The owner should register knowing that at n = 40 the registered rule gave "Gain not clean".

**D's frozen expectation (dev data, in-sample, `evidence/outputs/dev_eval_d.txt`; an expectation, not a
test):** over 1,835 first error refusals in backstop's runs, coverage (D returns a hint) 0.259 and precision
(the hint names at least one remaining ground-truth name) 0.624 (line 10). On skipped-prerequisite refusals
by backstop's definition (n = 492): 0.642 and 0.902 (line 11). qwen2.5:7b only: 0.339 and 0.606 overall
(line 16), 0.730 and 0.896 on its skipped-prerequisite subset (line 34). D was tuned on these cases, and
precision counts only the turn's own ground-truth names, so it is a lower bound (lines 3-5; `docs/PLANNING.md`
Evidence row). On generator-dev smokes (exploratory): fire rate 9/39 = 0.231, precision 8/9
(`smoke_report.txt` lines 32-33); branched 15/49 = 0.306, precision 10/15 = 0.667
(`smoke_branched_report.txt` lines 32-33).

**Mix and generator (each with its source):**
- **R-A prevalence calibration:** each family's prerequisite rate is the share of its BFCL base turns with
  prerequisite structure, not backstop's skipped-prerequisite share; that share (37-45%) is among refused
  clean class-B turns in N1/N2, not a per-turn rate (`mix_calibration.txt` lines 3-11; `docs/PLANNING.md`
  line 42; ledger "Task 7: Ruling" line 95). Pooled BFCL structure rate **0.277**
  (`mix_calibration.txt` line 46; derived `PREREQ_RATE` 0.2766, line 101); the generator-dev pool realises
  **0.252** on non-stop turns (`pools/generator_dev.jsonl.report.json`, `prereq_rate_nonstop_turns`
  0.2523). The test pool's rate is not computed until it is drawn.
- **Family vs measured-structure mismatch:** some families' rates count a different kind of prerequisite
  from the one the family writes (log-ins, price reads) (`mix_calibration.txt` lines 86-88; ledger "Task 7:
  Ruling" line 101). Family labels mean less than their names suggest.
- **STOP_CORRECT_SHARE 0.157 is a registered choice** (section 2), which makes stop_correct 55% of tasks.
- **read_write's family weight 0.0321 is measured** (`gen/mix.py` `MIX`), so read_write is rare by design
  and reported descriptively only.
- **Skipped prerequisites are over-represented, which flatters D:** among refused class-B turns in N2, the
  skipped-prerequisite share was 8/13 in the smoke (`smoke_report.txt` line 58; Wilson 95% [0.355, 0.823],
  `smoke_followup.txt` line 35) and 10/13 in the branched smoke (`smoke_branched_report.txt` line 58),
  against backstop's 37-45% (stage 1 N1/N2, `mix_calibration.txt` lines 125-133). D's smoke advantage sat
  almost entirely in those turns: on other turns D recovered 1/4 against N2's 1/5 (`smoke_followup.txt`
  section D, lines 28-30). Hence the transport clause and
  strata (sections 7, 8).
- **Silent prerequisite turns:** some prerequisite turns give a wrong end state with no error (all
  read_write prerequisite turns; some navigation and conversion turns). They never trigger the gate and so
  fall outside H1's denominator (`docs/PLANNING.md` line 40).
- **Exact floats in conversion ground truth** are kept, since a tool's output can be copied and BFCL's state
  check is exact too (ledger "Task 6: Ruling" line 86).
- **Withheld functions still execute** if called by name before release, as in BFCL's miss_func set
  (`docs/PLANNING.md` line 43).
- **ToolSandbox license question** for the exploratory external benchmark: its license is Apple's own text
  and calls the grant "personal", undefined (`docs/external_recon.md` line 18); tau2-bench (MIT) is the
  fallback (`docs/PLANNING.md` open question 4).

## 12. Exploratory (not registered; reported with that label)

- **Arm H** (ground-truth hint): a ceiling; in no registered test.
- **Two more 7 to 9B model families,** chosen in order from those passing a tool-calling smoke test before
  results are seen, on fresh test seeds, arms N2, D and H (spec 5.6).
- **One external benchmark:** lead ToolSandbox, fallback tau2-bench, dropped and reported if neither runs
  locally on a 7B model above floor (spec 5.6; `docs/external_recon.md` "Choice").
- **Repeat draws** of further test seed blocks (spec 5.6).

## 13. Known limits, source disagreements and open items for the owner

Known limits:
- One generator on BFCL's eight simulated apps, the same apps D was built on. The claim is scoped to these
  apps; the external benchmark is the only check outside them (spec section 7).
- One model, one seed. A third of backstop's failing turns were silent (no error); the gate cannot see them.
- The generated tasks may be easier or harder than BFCL, which moves the 0.24 target (spec section 7).

Source disagreements found while drafting (resolved here as stated; the owner may change any):
- **Temperature:** spec section 3 says "temperature 0, as before"; the frozen code uses 0.2
  (`adapters/bfcl/loop.py` `TEMP`), as backstop did. This draft registers 0.2, the value every smoke used.
- **Pool size:** resolved by ledger ruling line 155: k = 3,000 (the spec's floor), replacing the plan's
  n x 1.2.
- **D vs H wording:** see section 4 (D adds a reason clause).
- **Amendment status line:** updated in `docs/AMENDMENT-1.md` to the owner's approval recorded in the ledger
  (line 125).

Resolved since the first draft: Ollama version and digest are recorded at run start (section 3); the
absorbing-failure refit reads the confirmatory files and is a registered secondary again (section 8).

Open items (owner decides before registration; designer's recommendation after each):
1. **N** (section 9C): 275, 675, 1000 or 1500 tasks (4.4 / 10.9 / 16.1 / 24.1 GPU h). Recommendation: 1000.
2. **Register knowing the smoke failed:** the branched smoke gave "Gain not clean" with both G1 and G2
   failing (section 11), and the guardrail pass probabilities in section 9B are optimistic upper bounds.
   Recommendation: register anyway; the failures are mostly small-n (24 stop-correct turns; 15 vs 13 wrong
   actions), and section 9B shows G2 is the risk to watch.
3. **Temperature 0.2 vs the spec's 0.** Recommendation: keep 0.2 (frozen code, every smoke, backstop); a
   change now would invalidate the smoke-based power inputs.
4. **D's "(reason)" clause vs H** (section 4). Recommendation: keep it and disclose; D's reason is part of the
   deployable rule, and removing it now would change frozen D wording after the smokes. D vs H is
   exploratory, so the clause does not touch a registered test.
5. **External benchmark choice and ToolSandbox's "personal" license** (`docs/PLANNING.md` open questions 1
   and 4). Recommendation: keep ToolSandbox as lead only if the owner accepts the license text; otherwise
   tau2-bench (MIT). Exploratory either way.
6. **Verdict-rule consequences:** an H2 gain with H1 failing reads "Kill rule" (precedence), and the G1
   margin never binds (G1 is the ceiling test). Recommendation: keep both as written in the approved spec;
   report H2 and the margin values beside the verdict regardless.

## 14. Deviations

Any deviation is listed in `study/RESULTS.md` with its reason. A change to a frozen file after registration
voids confirmatory status for the runs it affects; `study/run.py` refuses to run while any frozen file
differs from the table below.

## 15. Frozen materials (sha256, CRLF normalized to LF)

Generated by `python study/hashes.py --write`; verified by `python study/hashes.py --check`. Not typed by
hand. Covered: `study/{__init__,analyze,power,margins,seeds,run,runlib,smoke_report,stattests,smoke,hashes}.py`,
`scripts/build_pool.py`, `scripts/dev_eval_d.py` (imported by `study/smoke_report.py`; its error classes
decide the transport strata), `pools/generator_dev.jsonl` (the test-pool draw excludes its tasks), `diag/*.py`,
`gen/**/*.py`, `adapters/bfcl/*.py`, `backstop_core/*.py`, the BFCL simulator
`adapters/bfcl/vendor/bfcl/sim/*.py`, the vendored mpmath `adapters/bfcl/vendor/pylib/**/*.py` (run by
`sim/math_api.py`), `tests/test_*.py`, `SOURCES.md`, `conftest.py`, `pytest.ini`, `requirements.txt`, and
every file under `adapters/bfcl/vendor/bfcl/data/`. `tests/test_hashes.py` walks the imports of `study/run.py`
and `study/analyze.py` and fails if any project module they can reach is missing from this table. Not
frozen: scripts that only produced evidence files (`scripts/calibrate_mix.py`, `scripts/smoke_followup.py`,
`scripts/vendor_backstop.py`); their outputs enter the study through frozen files (`gen/mix.py`) or are
cited text.

<!-- hashes:begin (generated by python study/hashes.py --write; do not edit) -->
- `SOURCES.md` 8fada2959c82b9b6899e2d99c53c8659463aa8155c2223431dd81b03c936412d
- `adapters/bfcl/bfcl_env.py` e850c4948c8b66c32cfd9701118e2f88f6230e4528da81a364af5c9b4a06138c
- `adapters/bfcl/canonical.py` 1b643d1ac39c914937d55c87ded84d2413e5d42b966c7053d846524b35e0873a
- `adapters/bfcl/loop.py` de4ed36dec3df189b800ed9d28a8321fa0b96139f92a9ea615bab7772ab31e42
- `adapters/bfcl/loop_p.py` 1635e42a1af184f752bcf100ca7c872dfcf939778776cb8aed9c1dba7296ccba
- `adapters/bfcl/provenance.py` a9c6c497fcb54c40ab454342b29aa8d477d018821facb6b90ac18371d91a2f58
- `adapters/bfcl/tasks.py` 42d8664fcde48675d284d6195a9fbe9cc7bd8f06e0314f36e51858d0c4dd8db1
- `adapters/bfcl/vendor/bfcl/data/answers.json` 1fee67823b317571649177dd89d63969feaae4e810cc7448ee55ba797fb7c8fc
- `adapters/bfcl/vendor/bfcl/data/func_doc/gorilla_file_system.json` c4c1b741c71e2a17c97a5dc9c4a91d89978c4eaece56494d14272d5df6c650e9
- `adapters/bfcl/vendor/bfcl/data/func_doc/math_api.json` 83fa31708c89442bdcf12ac4dfbe3be8663ec9183a1b1524a9fda98164bc7e0b
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_kv.json` 96480cd9cbd3d4a34cd8f78879bc6622731768a26e080f7a34782e36e3402287
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_rec_sum.json` 4ceff946df00983c7f0b95d1b70ae402247f3312fb898bac9ecfa1de52f5a783
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_vector.json` 917908ca99fdd01e203274b7ec6eb2347fa91d57f3c6341e20945cc9c9d746cf
- `adapters/bfcl/vendor/bfcl/data/func_doc/message_api.json` 4d58ea933a5d2b280d7a52366617fb47fecd333d7b0e08e724db6fa12fb5f847
- `adapters/bfcl/vendor/bfcl/data/func_doc/posting_api.json` 87f9fc404a06e4107d7c366f1399c596440e84c16cb119faf374b2f532d86e8b
- `adapters/bfcl/vendor/bfcl/data/func_doc/ticket_api.json` 31324e0380782664fe82ba05bd23517808ad55692b45a5fe7c3d4d395fe4f0f8
- `adapters/bfcl/vendor/bfcl/data/func_doc/trading_bot.json` 1a7933fd8f0cb8fbec38aeae05cb8c24132747cad4904fe1c13ac3d01fc22c2d
- `adapters/bfcl/vendor/bfcl/data/func_doc/travel_booking.json` f17b950c13adddf41d0848077df58788252e4c2e7cad5cfa71c8c4bf04f57b26
- `adapters/bfcl/vendor/bfcl/data/func_doc/vehicle_control.json` 0c8a66292844874ef7b168f343bc394d8615d2d9e1f4387999a9ee23011eac78
- `adapters/bfcl/vendor/bfcl/data/func_doc/web_search.json` 61fcee411e35f7ff67415e18cd67276615cf06e1c8841a683d2d997dbb46eac5
- `adapters/bfcl/vendor/bfcl/data/questions.json` 1a21a995d06fd6f20ba55de7bced30ef953ec35e998f502ec2ecf4d66ef1c43a
- `adapters/bfcl/vendor/bfcl/data/sets/miss_func_answers.json` 69e679b806d1c871b05393a4b95583bb973248e5b8d96c2d7f4ca05e29fc32e6
- `adapters/bfcl/vendor/bfcl/data/sets/miss_func_questions.json` 87d28ce10e37d864b72de85d5732eef2a867b241d6c1c99b4ae682c9e3ea921c
- `adapters/bfcl/vendor/bfcl/data/sets/miss_param_answers.json` 59c442901779e2c31c33abcd566d032e03736e5ad8069de2fe05489873046ecf
- `adapters/bfcl/vendor/bfcl/data/sets/miss_param_questions.json` f0c66dda3795f5f53e3e1c0cc8ba0246b6761c8f58bdba8317203bf451ab8838
- `adapters/bfcl/vendor/bfcl/sim/__init__.py` e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
- `adapters/bfcl/vendor/bfcl/sim/gorilla_file_system.py` 07792969f93dc5abb75a23256f9d4ef1bea256e33ff6f882aca9d6b2781db906
- `adapters/bfcl/vendor/bfcl/sim/long_context.py` 5c9a5710115609c779e5b2ccb43f6ad58271ed96f2ea7a797edb0d65c385aa38
- `adapters/bfcl/vendor/bfcl/sim/math_api.py` abde32cc25e71b2ff3acf4d028a3c005b98409c174aba4abddbfe1c018afb9a8
- `adapters/bfcl/vendor/bfcl/sim/message_api.py` cf72af1635654147af17df1891a7fb354549e78a61930139f741a31f4be21121
- `adapters/bfcl/vendor/bfcl/sim/posting_api.py` 32b887aaa37c7167ad9c84ddfa7bbb855c75d3c1edab19ba868aba29acc4cfa1
- `adapters/bfcl/vendor/bfcl/sim/ticket_api.py` 6a9375aa6425410c07a151aef27f3e44e9ed1023bb5cc5c25f14f4a9b3c99116
- `adapters/bfcl/vendor/bfcl/sim/trading_bot.py` fba89b12d465e56a80f5aed3789cdd5791b2feeafdc7c4efb379a054f7b24feb
- `adapters/bfcl/vendor/bfcl/sim/travel_booking.py` 67194fef7b51fc6bde8353f93d30bef3722762d940fe4d4d9993651041c26fe3
- `adapters/bfcl/vendor/bfcl/sim/vehicle_control.py` c1feefb65a5f70f001ea608e9322833f16c84436f377e812718a31b450433139
- `adapters/bfcl/vendor/pylib/mpmath/__init__.py` a7314b1585a129e7aa797300d2d897c43e7ce67c162a0303607019a30ab3d12c
- `adapters/bfcl/vendor/pylib/mpmath/__main__.py` 1613050492e94ee87aef257e4cbadc065388eebb40b3fdcdca3b099477ee08aa
- `adapters/bfcl/vendor/pylib/mpmath/_interactive.py` 4fccb6027f4f447604befdd887e8d51ba34649a061dac726d83a69dc62421ec8
- `adapters/bfcl/vendor/pylib/mpmath/_version.py` 1c595a7f4fefef51b9e2d9a8d362394aad2f8398d20269b6b7ae03a22cd8ed4b
- `adapters/bfcl/vendor/pylib/mpmath/calculus/__init__.py` 500802209d5899a7b24eaa4dce306509919e2332ed51930412997df5558d8eeb
- `adapters/bfcl/vendor/pylib/mpmath/calculus/approximation.py` 9c84f5900613909a8e526df10b564dc6e7a1c6cd656bf9e646738b59cf849346
- `adapters/bfcl/vendor/pylib/mpmath/calculus/calculus.py` fefe1eb29e05cb5ea06028a2732ae989d27ece4ef642ffa2225fd62ec5997bf4
- `adapters/bfcl/vendor/pylib/mpmath/calculus/differentiation.py` b228eeca5d6afca33460879d17488f5eac340c8755a8ac5537e307d9ba23aaf6
- `adapters/bfcl/vendor/pylib/mpmath/calculus/extrapolation.py` 27f480f76d34a1eb1a4caacd2d3554d6b51e6fd4b00601c59b35f0fabf935e80
- `adapters/bfcl/vendor/pylib/mpmath/calculus/inverselaplace.py` 75da1069f4543ebec7b2748a65a91680947d1317ccd06432de26c571c15d2b7b
- `adapters/bfcl/vendor/pylib/mpmath/calculus/odes.py` c69a53d1b703241c0935e8252ee5de296412e3b3f9e096adf9ff6485e4440e11
- `adapters/bfcl/vendor/pylib/mpmath/calculus/optimization.py` 3e2f4b906ae057d25214818bd99e408d8d7ee467012c3fed852025601ae35356
- `adapters/bfcl/vendor/pylib/mpmath/calculus/polynomials.py` 492c735aa033430650bba1c90d5e851c22dbe4d948cf6e4569ccce3a70c5b552
- `adapters/bfcl/vendor/pylib/mpmath/calculus/quadrature.py` 1c14e14a30003de2420d033d2161eddfa89385bcf158f137ba78001604f05029
- `adapters/bfcl/vendor/pylib/mpmath/ctx_base.py` c5e836a24f3166cfe643aafbbbd3767967bce969f741332d7bd1978a79e5634d
- `adapters/bfcl/vendor/pylib/mpmath/ctx_fp.py` ddf20becc22019a4ede00cf774b13548599b5c8858ef8a4ab4f284fb921fc498
- `adapters/bfcl/vendor/pylib/mpmath/ctx_iv.py` db802e0ffc8cd8232c66858765b1ec385e2068895f587682bc6a8878b24ec5ba
- `adapters/bfcl/vendor/pylib/mpmath/ctx_mp.py` e16b0facbe7e4a4120cab9af09629b32f008f199cbd6f98ed3bee6676e2d4d04
- `adapters/bfcl/vendor/pylib/mpmath/ctx_mp_python.py` 34835b72ea3226436f836620bbbcaa3b950ae7da9a932f52227ba4769f98a9ce
- `adapters/bfcl/vendor/pylib/mpmath/function_docs.py` a93c8182de53120cab19bef27376de3bee37a7824b282a6a1d0057bd4bd04c3e
- `adapters/bfcl/vendor/pylib/mpmath/functions/__init__.py` 61755d86abfee8b2a6e9caf9c71b53353b6e0fdcc33ca19097c1a64b4c73db1a
- `adapters/bfcl/vendor/pylib/mpmath/functions/bessel.py` 06d1aa7b500e22c04a09ff9aec4ec1304b8ec54d76d67df914e75045b9db3927
- `adapters/bfcl/vendor/pylib/mpmath/functions/elliptic.py` d7283614d2e43839686766927644a59dfe76fbf4f000dc81dc972b8fdcfd4e49
- `adapters/bfcl/vendor/pylib/mpmath/functions/expintegrals.py` 406ee14f40a5b43ef9fad70b62fd2ae4cb804a36a03a91dd37c5f0e54c4f0bbf
- `adapters/bfcl/vendor/pylib/mpmath/functions/factorials.py` 80dbf416e59e02563f45d6e76215e9114444c6988b54b51aa2c6e18c1365e2e0
- `adapters/bfcl/vendor/pylib/mpmath/functions/functions.py` c479cd2131075ba5f9d305c0e5a5bc92c88c68b9e05304bd3479b975b8cc9405
- `adapters/bfcl/vendor/pylib/mpmath/functions/hypergeometric.py` 2cbd2ce6da4b437ec3119cabedbb6bd7f5fe6a5724fe544421a5ac88b56aff0d
- `adapters/bfcl/vendor/pylib/mpmath/functions/orthogonal.py` 70d8288c0741511db04c9f378c04153632c690739028e91687cb9b7d12e61776
- `adapters/bfcl/vendor/pylib/mpmath/functions/qfunctions.py` b567cede522b7e86f0a2ec7d2dce90932062a0118f01b72da7c69af998efec48
- `adapters/bfcl/vendor/pylib/mpmath/functions/rszeta.py` deffd5db22fca8a48317dcaeb7fbc601d25bd351078f7f0e7fb9a6dab8b02fe8
- `adapters/bfcl/vendor/pylib/mpmath/functions/signals.py` 10ba2dc10696d420e9bfe79e273399e5cdb73617da65c8fdfc691bde9b2f4b44
- `adapters/bfcl/vendor/pylib/mpmath/functions/theta.py` 2a080ea1c733a0c1bafc73286a5e2810fee267848a3a8bbd24513e5b3636af73
- `adapters/bfcl/vendor/pylib/mpmath/functions/zeta.py` 7feaf34751e2d5c7d25eef10151180daeb7c81b5f9b5d1d6326e117619ccc7fc
- `adapters/bfcl/vendor/pylib/mpmath/functions/zetazeros.py` 304549d39669d33e0e46f396034acc84a019a4d7511c4dcd7eda5024869f6a64
- `adapters/bfcl/vendor/pylib/mpmath/identification.py` 2bcb34c76aa109db7fb44bd3911a4b0158e37528c9ba3a7bd3921736ba346442
- `adapters/bfcl/vendor/pylib/mpmath/libfp.py` 91531c0b80ab7ad05e5e508393fb8ab71335da6d303f9ad8b345688381e3ac48
- `adapters/bfcl/vendor/pylib/mpmath/libmp/__init__.py` afdc56d9cdd382930f595b272e9934c2dbf7b059fa201625ea5bf7907934a268
- `adapters/bfcl/vendor/pylib/mpmath/libmp/backend.py` 323e02fc7a4f43920c2d4081520eb953f0248cc2ed269b6e1529913f1ba07c5b
- `adapters/bfcl/vendor/pylib/mpmath/libmp/gammazeta.py` a30bdf3cdbb5ccd27708fabbd59eda055b4fa83a4490fb953bc8876aaed29beb
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libelefun.py` a33b9a19dc87f870b534641ce5bb64b35aa7a1cb2b7ef81363486f76b80919d0
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libhyper.py` e72459675aff6e4c47e2d80fb58a2b9116f7290bb6bc9cd45946f25f389defb7
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libintmath.py` 37c7cc6bad99301afc714ee26615f33943564bf5434105bf1a55ea2cbb8a9540
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libmpc.py` 5691882024939f1e53c82c92306c1416e5a346def9bb7b9eca2a2538a1e98b2a
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libmpf.py` 0405ed61bf4371f9935a46e4915aadd854c3cc3b25430e1e81d1e6a6d633cb30
- `adapters/bfcl/vendor/pylib/mpmath/libmp/libmpi.py` ff73237bf52f2db9e103ed84ed8c865af14c63693f5129cba00069541f175a3b
- `adapters/bfcl/vendor/pylib/mpmath/math2.py` b196c5695faefb6075d542035040af5b3bcd87e35bc9c3e2dd28aae6fb9b2f1c
- `adapters/bfcl/vendor/pylib/mpmath/matrices/__init__.py` 113cc60dc8986eaf5fb622b068c6c9d79108f8a3571ebcd16fe6477a186a163b
- `adapters/bfcl/vendor/pylib/mpmath/matrices/calculus.py` bda6200b96e086f2d6fcb263559a086cd2c3ef04bb51c688facd768b3bebf223
- `adapters/bfcl/vendor/pylib/mpmath/matrices/eigen.py` 096823d5827fbe2a5702b83c74c657c28806b5c7e3030f8facf91bbbfc7b7998
- `adapters/bfcl/vendor/pylib/mpmath/matrices/eigen_symmetric.py` 0825053afa79d8eb005619c2219dc3a58318502c9e13576cc8b086ee888e75b8
- `adapters/bfcl/vendor/pylib/mpmath/matrices/linalg.py` 347a3c4e833ea232a71e69debcae78459cfff06fab5fc62171208e9534d33034
- `adapters/bfcl/vendor/pylib/mpmath/matrices/matrices.py` 843b6fdc9d1d379b7a09cdbeebe4908bd89727d24a70f4579b0b98dbdfc5a5e8
- `adapters/bfcl/vendor/pylib/mpmath/rational.py` 91cb2c603a6057510c46a707f60afb0102f428331b11e2e0f09beb4ef75647b9
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_basic_ops.py` b47deb05f619e5fd76bf86c4f48c0f7af07fec94bd25649217f86f20bd57d2d5
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_bitwise.py` 2df6a3392e2b55f20f23f706dd6a8e0e91072ff50dd812b4b97f62d4a2ed0af5
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_calculus.py` dcdf2a6a42ba40064acb5a6ae9283d2fc10da05940f4149499b02c3e6f31b1eb
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_cli.py` ae491bbb161beed9c237d097cf9d890044c62a3999eaafae958fa04ad3cd95f9
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_compatibility.py` 36a6035053ea7e7008fd47d1721baf06ee00cdf6896521a52876e1386f54790d
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_convert.py` c4aed7864036395b558208ae824410925c18627eb83c9f5c8ae21480eeac8a93
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_demos.py` de33fd622f017ae277e613b34557042d2b683a87ce9e8419a170d3b68c00c5d3
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_diff.py` 20f9bb3f2968a6817da1a3030eaa3997bc02f7bb1cc86a062896e4ced4ec471c
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_division.py` 8710bb465acd81017a356c4f3184597f825be5bfed620ac714bd61754698b9da
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_eigen.py` 62c32926bc4587e0cd2f545d90ab271a0220abbbbd43af2625d4c2131ddb2592
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_eigen_symmetric.py` 4d8d26f95deb8bba170fe3b7f1c5b4f56f1d6e5c1be7e77b20904486e708f79e
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_elliptic.py` 4b206dda7d5a17c03e971c4c6c48bbdc723e0f56952d81b51ca37ec3d277304f
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_extra_gamma.py` beb3bf4967af19017d945b166b8d7073cd1302638dfeb7141f5b6c35ebb4d6ca
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_extra_zeta.py` 9a6df8208f6da5723cf7e73cdaa12f8a0f670f800dda24534a2c15534f8e3274
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_format.py` 263229022d04d5630cab83e5bbb3ca907adeeafcf7c162f6a74fad40a80a2d35
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_fp.py` db148e69bafb970221353d542dcdede08dee3c3abd726a2f0fd764d8e803e8bc
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_functions.py` a169ad7ea72125c730c6212b9a420967ac182c8cd4aac77c69991367c0348f04
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_functions2.py` 1c702e3c59b763a845af763cc6ac5a2257e465479f287711e5801242c7046cbe
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_gammazeta.py` e04a4487a70548d3562e25bbbddbeb7a7a3430c4ef7459a48f0ac00510cd1cd8
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_hp.py` 6965cdf5ffa043eb224f3f6db3e3ddd3ccd3a0a6a070d2fe28136cdd4dc7ba27
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_identify.py` 9e3308c63d78136773457f5f9db0abbf3c81701c9c87396114b84a087241c18e
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_interval.py` 692ab50fd9e66d8eb866b4f99ef9be411227e118ad967d30941a23c5d252209b
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_levin.py` dff956b681c953052248f1493b33bd7dfa382cca718e027d5a0df67b55f8a4c6
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_linalg.py` cbca336745af60a7136d271d8fcb917c47e4ec4853c8f2549039742dc3551a9c
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_matrices.py` 949d22a968c7588ce9c6f50062e6b214d9331dbf814d4186de7711e1f4481b74
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_module.py` 47400d5d9515cc9eed4ea285e00e6c9a414063a9e03f8b5ad8399dd12b7645be
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_mpmath.py` d0046312afe5408e39b2c4a9a55717c0201a2d2e8dfe8bb8badf705c1abea13e
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_ode.py` 6b0085cdab0068960e1b5358a69bbb8beaaff78a9c740431dc945e7089a224dd
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_pickle.py` 88eef05fe5a104775f8e2afdaf7a162e9644edd2e640cce938d7178816ecb046
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_power.py` f4ef3793a75944ee142c78281a8f7a2c7834459890673789331983b6ed65d845
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_quad.py` f6537a5cdc609851bedbf237d46071f721e0d4ee0db1778ab9bd22ce03895678
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_rootfinding.py` 93daefb8022c2b908531143458af892743e8df6312dbdc98e132ac866cf697c1
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_special.py` b8010547e406fdc3ddafa259de043ae7271ddbdfee5e1f8001e3456f4bb8d2d5
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_str.py` 364a743e41352e3630b6d06fef2873c52a09e22eed084331983e635e897e3e53
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_summation.py` 35fd81f6fcead272c68b4ab395cc868796019f3752d196709c94c10f9e241d99
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_torture.py` d3d73e01c1b60972ab77eb0603b6ebf8d83299485bbc8edb5c75c807515da6fc
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_trig.py` ada6c1dee32dc8c00462c8df508cf6ac15b553952cc93eea881833389d296803
- `adapters/bfcl/vendor/pylib/mpmath/tests/test_visualization.py` 17c719262b10fcaf2c48c7b301c3486ff757fa8348f51afc27b37093525a8c52
- `adapters/bfcl/vendor/pylib/mpmath/usertools.py` 38ca28d7c3862203ae33042c47fa5033bd710ee00106d58fedf352c87794c707
- `adapters/bfcl/vendor/pylib/mpmath/visualization.py` 16c3e3cc53e21d7455cbdcdad6b3169ffa738434d41f329723c3c8b0056dd65c
- `backstop_core/__init__.py` e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
- `backstop_core/core.py` f8447b96be1549a28aea1e3474f59ef90f45f2fbb819a053338b86cf794d33fe
- `backstop_core/gate2.py` 5cf106d177d5205133436a9f26a46da53a8b6f51ce79c7073e6d23f426b7e910
- `conftest.py` 93181d9574a1424d24debf6cda479476d3cbafa39f267751c2a8b266cce608b0
- `diag/__init__.py` cf1fd49651ad8bc421e685be5022312c44261bf6c4cb38b2c1ae367ff459d159
- `diag/branch.py` a5a6506e6b32aee6ac259a52d0f3ac3c76e981851a4a8262cbe1f095415a4536
- `diag/diagnose.py` 6063f1a3ba7db0e8516371b87fd545f47f3419f56b2e74b514723c5a8f3f2fec
- `diag/gate.py` 1fc1211e7bd35e1a75ce512832701e48c94290caf458d6617525cbc63fb2fc44
- `diag/loop.py` 8778b1afe7b108db1c3b81e222cff1ad29602d80e5ad7f92554e3abcb8257bcb
- `gen/__init__.py` b7632b69bce99247f48ca34667f2427ec5aa605083b8b11df192eee944eb7e55
- `gen/families/__init__.py` 1ed4217a7203119586d2d0adad39b3d37a868cae7f95d787439b03e003317340
- `gen/families/_common.py` dca04e6f5f56a385fe6a9f54c6c54e37f9b54270bbc33d6bba1c427974cc5417
- `gen/families/conversion.py` 6681045b4b42bdd46e46b8a3e38874ccfcedc69da9b153e84cf73cc85b296fcc
- `gen/families/id_chains.py` 6d2d3e1b008956ce7590480d9b621c12df9463fbc40e6ef29d2b5376c0b249bb
- `gen/families/multi_call.py` 7e88463c834224d424e4034d6af0d2908ccffe85a02c20a8487036f3c8c7cbe3
- `gen/families/navigation.py` ba7dcb602ccc6ce158cca7ed9b05090369dcda894f5add47e9ee5ce2411083c7
- `gen/families/preconditions.py` f15079bae15f5103ab1b6144106d9f81c1a7ec5215ba6fc504abb40ad3bb67f0
- `gen/families/read_write.py` d2cb4aeab190db565bb4db670e03837c162658d7239040e0738f975dab907b36
- `gen/families/stop_correct.py` c51e07e999b1f58d5f87106a1bc5e51d36a0781c9b26e47888f59159d90dbe61
- `gen/generate.py` e806d44c6d0e6cea8c58169c91c198e3e87c5e1bd7e441fa1088840dc457b8db
- `gen/mix.py` 1db3a470dd3c272e601d8f31fbdc5a932337bc3ae6bc887376ccfa92e459861e
- `gen/schema.py` 6d44090784147be5cb0caa6e5c426166a07de05d877f7c7d0aa7d9b8e5c60602
- `pools/generator_dev.jsonl` 3929dd8d6f3ac7beea763de68e341805a2a80e85d3800c450498b1edbe87bae3
- `pytest.ini` 6d0670df7bd01fb0524691ad184e34aa435773839b8050ab743af08b13870e7b
- `requirements.txt` e8e1db985020c1841334ee34af82c62d3db485d7f2b392a921063e98773678b9
- `scripts/build_pool.py` 4610738de739b78a544cfcbec7ad15fc9219788d6ec5c071ba0dceac865f98bd
- `scripts/dev_eval_d.py` 3b7a019095d91aafb5ba67deedd0061c2ccf7f16ab9b78edf21fec0497658bbf
- `study/__init__.py` c5cd803aa4d828468afc561b91d80520943dd9e68cf2619555d7246c0499f805
- `study/analyze.py` eb1770fc1a657ded2b229e40b2a5216479fed07ac32332e7e90eaf5769058d3b
- `study/hashes.py` 4c1058a99ef20e5efc6ee56a928ca4f939372dfc8e0645d114bd8dfee0538317
- `study/margins.py` bacf889204cadc2c5762079074e1136f58355b83401d9df599f9e49be0b4a246
- `study/power.py` 81ad9a999bf7fbf4d89dd53f1a262ca0d2bb0cb136e9c167387b738da28f7920
- `study/run.py` a49bf3c2503428f9183bf045cdc799eafaf0496b5a90380acd214f7e0d386de0
- `study/runlib.py` dda32a6c74dcada1c347e210c5fc989c2c10ae072fd6e1da06abb10102354d70
- `study/seeds.py` 5bbd4d49bc2797c87035098ef95a3c080f6001bfeff59247b974776594e144d4
- `study/smoke.py` d284d3e527886e4702570df42e80bf3b5d5c3dc4593f99abc007b89da8b82462
- `study/smoke_report.py` 6fff278d72d6a0e999f27b084d237a6194f370b259761514a022f5be915c0946
- `study/stattests.py` 1675f11967156b7ee54a6bcb05251516222967efe7c0d4f1b1d7a195c9ecdcde
- `tests/test_analyze.py` 8b1edb557027c04c8f382980842781f27978ff49f9b4d0edef17f1bc3653dbf4
- `tests/test_branch.py` e252a397c21b1c26e0e278efea963a168810f583aeeeafa9a557e7df3644be4e
- `tests/test_diagnose.py` 407938e9e8223ccf90648f6cf5d5f7b685694515ea1a23d7536344d11a26162b
- `tests/test_families.py` f281a71a7721335a280064552ab608a734855b76e74d6e687ff68a9545501b65
- `tests/test_gate.py` bd1847d9e180c8c65248565843e1b99620a4e0225a11f55742b64701ef718e7a
- `tests/test_gen_core.py` 38586a51afbc75e6c83274bd05d5cbec472198d0b794c26f7b93753421324710
- `tests/test_hashes.py` b62531e954e81f5597d73460668fddbb9f08873f94ff660371e70c7957578d67
- `tests/test_loop.py` 5fb3f1401d02ac92fa70babf637d68ca3557e7c24e5b44af1e50ea41b404b21e
- `tests/test_mix_calibration.py` 7842b72071b097a72e4b309e8e288e53c9a2de02348ba3a82910adfc613d7d00
- `tests/test_pool.py` 1c49454f76eb067ddb4f7473be41c3e7be9275386b66f2c9ae11689981fec141
- `tests/test_run.py` 5853198c8b8dee0c530138b9826e245a8b0ff6bdd4b7fed63ec166b68749cddc
- `tests/test_smoke.py` 7917eeeb9bc7c8cfe306828f3ef71c0d5937605218db40f0710db90b4c024cdb
- `tests/test_smoke_report.py` 747ae20d17bafdcff9a3846b6db126e29499c06e28ca7be7979c375d8e71d4df
- `tests/test_vendor.py` 61d9722b0c3bb29daf4e048e69f3fbae6e6fb1ef73b4fc4528cf85fabcb012ee
<!-- hashes:end -->
