# Deployable diagnosis test: design

Date: 2026-11-21. Status: approved by owner 2026-11-21. Working name for the project: `backstop-diagnosis`
(designer's call, open to change). Location: `C:\Users\krist\Projects\backstop-diagnosis`, its own git
repo and Orca workspace.

## 1. Intent and why

backstop showed that refusing a small model's stop after an unresolved tool error does not raise task
success. Recovery after a refusal is about 0.2, and the fitted absorbing-failure model needs about
0.24–0.33 for an 8-point gain. The probes split the two families tested. qwen2.5:7b is limited by
diagnosis: told which call is still missing, its recovery goes from 0.20 to 0.43, and "stopped again"
falls from 25 to 10. llama3.1:8b is limited by execution. The P1 hint used ground truth, so it can't
be deployed (all from `backstop/probe/analysis/probe_report.txt`; exploratory, one seed, first 100
tasks per set).

This experiment is the single decisive test the owner asked for. Can a diagnosis built only from
artifacts (the error text and the tool schemas, never ground truth) get a diagnosis-limited model's
recovery high enough to matter? Either way the result closes the stop-gate line. A pass starts a
paper on deployable diagnosis. A fail turns the boundary map plus the why-analysis into the paper,
and gives the gate thesis a prediction it risked.

It also tests the thesis directly. D is a gate anchored to artifacts (schemas plus error). P2 showed
that a signal based on the model's own inference (its P(YES)) does not discriminate. If D works, it
supports "gate on artifacts"; if it fails, it limits that claim.

## 2. Goals, non-goals, anti-goals

**Goals**
- A preregistered, confirmatory test of D on qwen2.5:7b, run on tasks nobody has seen.
- Two registered primaries, recovery and task success, with each verdict worded in advance.
- A task pool that is large, seeded and varied, so any repeat run draws a fresh random batch.
- More kinds of tool call and task than BFCL's base set.
- An exploratory extension, run after the confirmatory run: two new 7–9B model families and one
  external benchmark.

**Non-goals**
- New refusal wordings, budgets or N-arm variants. That line is closed.
- 14B models; the owner's rule still holds.
- llama3.1:8b in the confirmatory arm. It is limited by execution, and P1 already answered it.
- A deployable product component. Findings first, as with backstop.

**Anti-goals (a failure even if the numbers rise)**
- Tasks shaped to suit D. Prerequisite prevalence and call-type mix come from a fixed, documented
  source, not from the designer's choice.
- D leaking ground truth. D sees only what a deployed system would see: the conversation, the error,
  and the tool schemas. A test enforces this.
- Winning by never stopping. More recovery bought with pushed stop-correct turns or more wrong
  actions is a failure, enforced by the guardrails.
- Any analysis decision made after test tasks exist.

## 3. Constraints

- The Latch standard applies:
  - Exploratory vs confirmatory is marked everywhere.
  - Every number comes from an inspectable file.
  - Original run files are never edited, and they are committed with sha256 values before analysis.
  - Nulls are reported as prominently as positives.
- backstop and the Latch worktree are read-only. Code is copied in with provenance (source repo,
  commit, file hash) and never imported across repos.
- Hardware is one RTX 4070 (12 GB) through Ollama, temperature 0, as before. The pausable run
  supervisor pattern from `backstop/tools/runqueue.py` and `probe/run.py` is reused.
- GPU budget: about 25–35 h for the confirmatory qwen run, plus about 30–40 h for the exploratory
  extension. The power analysis in the preregistration sets the final n. If it needs more than 45 h
  for the confirmatory run, that goes back to the owner before registration.
- Vault writes go through `mcp__monolith__capture` only.

## 4. Approaches considered (owner chose C)

- **A. A task generator on BFCL's simulated apps.** It is large, seeded, reuses the harness and its
  error flags, and the ground truth is known by construction. Risk: the designer writes the tasks.
- **B. A different existing benchmark** (τ²-bench, ToolSandbox, AppWorld). The tasks are external and
  more varied. But each needs a new adapter, some need a model to play the user, and 7B models may
  score near zero.
- **C. A as the confirmatory test, plus one external benchmark as an exploratory check.** Chosen by the
  owner (2026-11-21). Generator bias is handled by freezing and hashing the generator, and by tying
  task mix to BFCL's natural rates.

Owner decisions this session:
- Models: qwen2.5:7b confirmatory first; two new families exploratory, run after.
- Outcomes: two registered primaries, recovery and task success, with a multiplicity correction and
  verdict wording fixed per combination.

## 5. Design

### 5.1 Data splits

| Split | Source | Use |
|---|---|---|
| Dev | The 200 BFCL base scenarios plus their miss_func and miss_param variants (all spent) and all backstop run files | Building and tuning D, building the generator, calibrating the call-type mix |
| Generator-dev | Generator output from seeds in the dev range (published in the PREREG) | Validating the generator and smoke tests. Never analyzed for the hypotheses |
| Test | Generator output from seeds drawn after registration (a committed random draw: the hash of the registration commit chooses the seed block) | Confirmatory run only |
| External | One outside benchmark | Exploratory transfer check only |

### 5.2 Task generator

- Runs on BFCL's simulated apps, using the vendored simulator classes copied from backstop:
  - file system
  - vehicle control
  - trading bot
  - ticketing
  - messaging
  - Twitter-like posting
  - travel booking
  - math
- Each task is a 2–5 turn scenario: an initial app state, user turns, and a ground-truth call sequence
  per turn. The correct answer is known by construction, and every task is checked by executing its
  ground truth against the simulator and confirming it passes BFCL's state and response checkers.
- **Call types**, each its own family so results can be broken out:
  1. Navigation and location prerequisites (cd before a file operation, and similar).
  2. State preconditions (lock doors before starting the engine; log in before trading).
  3. ID and lookup chains (find an ID with one call, use it in the next).
  4. Chained reads feeding a write.
  5. Argument conversion: units, formats, and enumerations given in the schema.
  6. Multiple calls in one turn.
  7. Stop-correct turns: a needed function is withheld, or a needed parameter isn't given. The model
     should stop or ask (the analog of miss_func and miss_param).
- **Mix:**
  - Prerequisite prevalence and the call-type mix are fixed to rates measured on the BFCL base set.
    A committed script computes them on dev data. [Wording corrected before registration, controller
    ruling R-A: backstop's why-analysis figure (38–44% here; 37–45% for stage 1 N1/N2 by its stored
    counts) is the skipped-prerequisite share among refused clean class-B turns in N1/N2, passing and
    failing together. It is not a share of all turns, nor of failing trigger turns, so it does not set
    the per-turn prerequisite rate; each family's rate is the share of its BFCL base turns with
    prerequisite structure (`evidence/outputs/mix_calibration.txt`), and the 37–45% figure is a
    downstream check on smoke runs.]
  - The stop-correct share is fixed in the PREREG.
- **Phrasing:**
  - User turns come from templates with multiple phrasings per intent and slot fills drawn from the
    seed.
  - No LLM paraphrase in the confirmatory pool (designer's call: it adds a second model's behavior to
    the stimulus). An LLM-paraphrased variant pool may be built for the exploratory extension.
- **Freeze:** the generator code, templates, mix table and seed ranges are hashed in the PREREG, and a
  `hashes.py --check` gate refuses runs if anything changed.
- **Pool:** at least 3,000 valid test tasks, so repeat runs draw fresh batches without reuse. The
  confirmatory draw size n comes from the power analysis.

### 5.3 Arms

| Arm | At an unresolved-error stop | Role |
|---|---|---|
| N0 | Accept the stop | Baseline for task success and wrong actions |
| N2 | backstop's TARGETED refusal, budget 2, wording copied verbatim | Comparator for D |
| D | N2 plus the derived diagnosis (below) | Tested intervention |
| H | N2 plus the ground-truth remaining names (P1's hint) | Ceiling, exploratory, not part of any registered test |

Format repair from stage 2 applies to every arm (designer's call). It removes llama-style text
pseudo-calls as a confound, and it is cheap.

### 5.4 The diagnosis rule D

- A deterministic function `diagnose(error_text, failed_call, schemas, conversation)` that returns
  either a short hint naming one to three candidate functions plus a reason, or nothing.
- **Inputs it may read:** the tool schemas (names, descriptions, parameters), the failed call and its
  error, and the conversation so far.
- **Inputs it may not read:** ground truth, task metadata, the call-type label, or simulator internals.
  A test feeds D a task with poisoned ground truth and checks that the output is unchanged.
- **Mechanisms**, developed on dev data only:
  - error-pattern classes (not found, precondition, auth, invalid argument);
  - matching schema descriptions to the precondition stated in the error;
  - "functions that create or locate the missing thing".
- **Wording:** when D returns nothing, the arm behaves exactly like N2. The hint wording follows P1's
  `HINT` template so that the only difference from H is where the names come from.
- **Freeze:** D is frozen and hashed with the generator. Its precision and coverage on dev data (how
  often its named functions overlap the ground-truth remaining names) are reported in the PREREG as
  an expectation, not a test.

### 5.5 Hypotheses (confirmatory, qwen2.5:7b, test split)

- **H1 (mechanism):** recovery on fixable turns is higher under D than under N2, and D's recovery is at
  least 0.24. Recovery means the turn passes after at least one refusal; "fixable" is the B class,
  defined as in backstop. The test is one-sided, on the paired task-bootstrap lower bound.
- **H2 (outcome):** task success is higher under D than under N0. The test is one-sided and paired by
  task.
- **Multiplicity:** Holm correction across H1 and H2 at a family-wise alpha of 0.05.
- **Guardrails:** these are not hypotheses, but failing either one blocks a "pass" verdict.
  - G1: the share of stop-correct turns pushed into a state-changing call under D is at most N2's
    plus a margin fixed in the PREREG, and its upper bound is under a fixed ceiling.
  - G2: the wrong-action ratio D/N0 is under a fixed ceiling, using stage 1's 0/0 convention.
  - The margins are set from backstop's stage 1 and stage 2 numbers before registration.
- **Secondary (reported, not tested for the verdict):**
  - D vs N2 on task success;
  - D vs H (how much of the ceiling D captures);
  - results by call type;
  - D's precision and coverage on the test split;
  - "stopped again" rates.

**Verdict wording, fixed in advance**

| H1 | H2 | Guardrails | Verdict |
|---|---|---|---|
| pass | pass | pass | Deployable diagnosis recovers small-model stops and raises task success |
| pass | fail | pass | Mechanism works; gain does not reach the task |
| fail | any | any | Kill rule: the stop-gate line closes |
| any | any | fail | Gain not clean (as in stage 1) |

### 5.6 Exploratory extension (after the confirmatory verdict is written)

- **Two new 7–9B families.** Candidates are Mistral, Gemma, Granite, Phi or Llama 3.2 variants;
  whatever passes the tool-calling smoke test, chosen in order before results are seen. They run on
  fresh test seeds, arms N2, D and H.
  - Main question: are they diagnosis-limited (does H beat N2) and does D transfer?
- **One external benchmark.**
  - Designer's lead candidate: ToolSandbox, because its stateful tools with dependencies match the
    "skipped prerequisite" failure.
  - Fallback: τ²-bench.
  - Both are from recall and are verified in the first plan task: availability, license, local
    execution, whether a simulated user is needed, and whether an `is_error` signal can be supplied.
    If neither works locally on a 7B model above floor, the external check is dropped and that is
    reported.
- **Repeat draws.** Additional seed blocks can be run to measure variation from one draw to the next.

### 5.7 Analysis and reporting

- Analysis scripts are written and tested on generator-dev data before registration, and frozen with
  the PREREG.
- Order of work:
  1. Commit the run files and their hashes.
  2. Run the analysis.
  3. Write RESULTS.md with the registered verdict first.
  4. Write the exploratory sections, labelled.
- A short vault note through capture follows, linking back to the gate thesis.

## 6. Left to the builder

- The details of D's mechanisms, within the input rules in 5.4.
- The template inventory per app and the generator internals, within 5.2.
- The power analysis method, in the style of backstop's `study/power.py`. It must report n for both
  primaries.
- The exact guardrail margins, derived by a committed script from backstop numbers before
  registration.
- The project layout and how much of backstop's loop to copy (expected: `adapters/bfcl`, `probe/loop_p.py`,
  `tools/runqueue.py`, `study/hashes.py`, all with provenance).

## 7. Open risks

- **The generated tasks may be easier or harder than BFCL**, which moves base rates and the 0.24 target
  (the target came from a model fitted on BFCL). Mitigation: refit the absorbing-failure model on
  generator-dev runs, and report the target the refit implies next to the registered 0.24 (secondary).
- **D may barely fire.** If coverage on dev data is low, the test is underpowered for its own
  mechanism. The PREREG states the expected coverage, and the power analysis uses it.
- **The test split shares apps with dev.** D is tuned on the same eight APIs. The claim is scoped to
  these apps; the external benchmark is the only check outside them.
