# backstop: why small tool-using models quit early, and whether a stop gate recovers them (design)

Status: approved by the owner, 2026-11-17, including the section 5.6 thresholds (+8 points powered
effect, 5-point G1 margin, 10% G2 margin). GPU budget: full scope (about 42 hours) taken as approved;
miss sets are sampled to 100 each only if runtime forces it. Running record of decisions: `docs/PLANNING.md`.
Evidence behind every number here: `evidence/outputs/` (scripts in `evidence/scripts/`).

## 1. Intent and why

Latch Study 3 gated tool calls whose argument values had no visible source. It cut wrong actions by
39 to 49% but cost task success, and its registered verdict was null. A post-hoc look at the
no-check runs (qwen2.5 7b and 14b, 150 BFCL multi-turn tasks each; exploratory, in-sample) found
the gate was aimed at the small problem:

- In 58 to 67% of failed tasks, the first failing turn only missed required calls. A wrong action
  with nothing missing explained 6 to 7%.
- A turn that ends with an unresolved tool error fails 95% of the time (138/145 at 7b, 110/116 at
  14b), and that signal fires on only 2 to 3% of passing turns.
- In those turns the model used a median of 1 step out of a 20-step budget.
- If every flagged turn recovered, task success could rise from 22% to 40% (7b) and 24% to 44% (14b).

**The question (owner's framing: findings about how small models behave as agents):** when a small
model gives up after a tool error, is it because it cannot do the next step, or because it does not
try? The use case gets named after the results (owner, 2026-11-17).

The study is built so every outcome is a finding:

| Result | Reading |
|---|---|
| Generic "keep going" recovers turns | the limit is persistence; cheap to fix |
| Only targeted feedback recovers turns | the model can recover but cannot tell it is stuck |
| Neither recovers turns | the limit is capability |

## 2. Goals, non-goals, anti-goals

**Goals**
1. Measure, across 2 to 3 model families at 7 to 8B, whether refusing a stop after an unresolved tool
   error makes the model recover, and whether the content of the refusal matters.
2. Measure what it costs: stops refused when stopping was right, and wrong actions added by pushing.
3. Ship the stop gate as a small framework-free core, so it can later slot into other systems
   through adapters.
4. Meet the Latch standard: preregistered before any confirmatory call, frozen files with hashes,
   run files created exclusively and never edited, every number traceable to a file.

**Non-goals (stage 1)**
- No 14B models. They are a later stage, run only if stage 1 goes well, aimed at the use case named
  then, with a fresh benchmark (τ-bench style) as the replication (owner).
- No frontier or API models, no fine-tuning.
- No credential and ID gate in the tested arms. It stays a candidate plug-in, not part of the claim
  (designer's call, to keep the claim to one mechanism).
- No edits to the Latch repo or to Study 3 files.

**Anti-goals**
- **Winning by never stopping.** Higher completion that comes from refusing legitimate stops, or from
  pushing the model into actions the request did not support, is a failure even if the score rises.
- **A paper that only works if the intervention wins.** Section 1's table is the guard.
- **Tuning on the test set.** Nudge wording and the refusal budget are fixed on the spike tasks
  (section 7), never on confirmatory tasks.

## 3. Constraints

- Hardware: one RTX 4070, 12 GB. Ollama, local, as in Study 3. A 7 to 8B model at Q4 fits easily.
- BFCL has no fresh multi-turn scenarios: `long_context`, `miss_func` and `miss_param` rewrite the
  same 200 base scenarios (first user turn identical to a base task in 197, 190 and 121 of 200).
  The overlap with the scenarios the trigger was designed on is disclosed, not avoided.
- The trigger was designed on qwen runs, so qwen arms are exploratory. Only the other families are
  confirmatory (owner).

## 4. Approaches

| | Chosen: new repo, pure core plus adapters | Rejected: middleware inside an agent framework |
|---|---|---|
| Shape | `backstop/core` takes the turn so far and returns accept, or refuse with feedback. No I/O, no framework. A BFCL adapter reuses copies of Study 3's environment and scoring code | the gate is a hook in someone else's loop (smolagents, LangGraph) |
| Why | freezable and hashable; full control of prompts and seeds; slotting in elsewhere means writing an adapter | inherits the framework's prompts, retries and version churn; muddies the findings |

Also ruled out: extending Study 3's harness in place. Its files are frozen for a registered study.
The owner picked the first approach on 2026-11-17.

## 5. Design

### 5.1 Core
`backstop.core.decide(turn) -> Accept | Refuse(feedback)`, called only when the model replies
without a tool call. `turn` holds the calls executed so far in this user turn, each with name,
arguments, result text and an error flag supplied by the adapter, plus how many times this turn's
stop was already refused.

- **Trigger:** an unresolved tool error. A call errored, and no later call in the turn to the same
  function succeeded. This is the definition measured at 95% precision.
- **Not a trigger: "no call made".** It was 100% precise on base tasks only because every checked
  base turn expects a call. In `miss_func` and `miss_param`, making no call is often the right answer
  (designer's call).
- **Refusal budget:** at most 2 refused stops per user turn. After that the stop is accepted. The
  spike may change the number before registration. The 20-step cap per turn still applies, with
  nudges counting toward it.

### 5.2 Arms (all with Study 3's neutral system prompt)
| Arm | When it fires | What the model is told |
|---|---|---|
| N0 none | never | nothing |
| N1 generic | trigger fires | a fixed "check whether the request is done; if not, continue" message, with no mention of the error |
| N2 targeted | trigger fires | names the failed call and its error text, and says to fix it and continue *or tell the user why it cannot be done* |
| N3 blanket | every stop, trigger or not | the N1 message |

N1 and N2 fire at the same moments and differ only in content, so their contrast isolates content.
N3 against N1 tests whether the trigger's timing matters, and it also stresses the
wrongly-refused-stop guardrail. N2's exit clause matters: the gate may force another look, never a
particular answer. Exact wording is fixed after the spike and frozen in the registration.

### 5.3 Models
- Confirmatory: two families at 7 to 8B besides qwen. Candidates in order: `llama3.1:8b`,
  `mistral` (7B v0.3), `granite3.x` 8B. A candidate counts only if it passes a tool-calling smoke
  test on spike tasks (threshold set by the builder and written into the registration). Otherwise the
  next candidate is taken.
- Exploratory: `qwen2.5:7b`. Existing Study 3 qwen 3b and 14b no-check data may be cited for a size
  trend, labelled exploratory.
- Inference frozen as in Study 3: temperature 0.2, `num_ctx` 12288, `num_predict` 1024, at most 20
  model steps per user turn, 300 s timeout, seed 1.

### 5.4 Tasks
- **Base:** the 150 Study 3 confirmatory base tasks (`bfcl_env.confirmatory_ids()`), for task
  success, recovery and the mechanism readout.
- **Stopping-is-right turns:** the `miss_func` and `miss_param` tasks whose scenarios come from those
  same 150 base tasks, matched by first user turn or index and verified by the builder. Spike
  scenarios are excluded. In `miss_func`, one turn's needed function is withheld (that turn's ground
  truth is empty) and supplied in the next. In `miss_param`, one turn omits a needed value (empty
  ground truth) and the next turn supplies it. Across all 200 scenarios each set has 203 such turns,
  so expect about 150 per set from the 150 confirmatory scenarios.
- If runtime forces it, sample the miss sets down (100 each, seeded) rather than cutting arms or
  families.
- **Runtime estimate** (from Study 3 qwen 7b, about 28 s per task with no nudges): full sets are
  about 450 tasks (150 base + about 150 per miss set) × 4 arms × 3 models ≈ 5,400 task runs ≈ 42 GPU
  hours before nudge overhead. With miss sets sampled to 100 each: about 4,200 runs ≈ 33 hours.

### 5.5 Outcomes (owner: all three registered, plus guardrails)
- **A. Task success** on base tasks: BFCL's per-turn check, as in Study 3.
- **B. Recovery:** among turns where the trigger fires, the share that pass BFCL's turn check.
  Compared unpaired at turn level, clustered by task, because arms diverge after the first nudge.
  A turn counts once, at the first stop attempt where the trigger fires. In N0 the trigger is
  evaluated the same way but nothing is sent (designer's call).
- **C. Diagnosis contrast:** task success, N2 against N1.
- **Guardrail G1, wrongly refused stops:** on stopping-is-right turns, the share where the gate
  refused a stop and the model then executed a state-changing call. BFCL never scores these turns
  (the harness skips empty ground truth), so this metric is new and needs its own code and tests.
- **Guardrail G2, wrong actions** per base task, using Study 3's canonical-form definition.
- **Mechanism readout** for every nudged turn, every arm: recovered, same error repeated, a different
  wrong action, or stopped again. Reported whatever the headline result.
- Descriptive: model calls per task, refusals per turn, steps used, call failures, near-context steps.

### 5.6 Hypotheses and decision rule (designer's proposal; thresholds are the owner's to approve)
- H1: N2 > N0 on A. H2: N1 > N0 on A. H3: N2 > N0 on B. H4: N2 > N1 on A (outcome C).
- Primary analysis pooled over the confirmatory families, stratified by family. Per-family results
  are secondary. Holm across H1 to H4.
- G1 holds if an arm's wrongly-refused-stop rate is at most 5 points above N0's (one-sided 95%
  bound). G2 holds if its wrong actions per task are at most 10% above N0's. Both are checked for
  every arm a claim is made about, N1 as well as N2 (designer's call).
- N3 enters no hypothesis. It is descriptive: trigger timing against blanket nudging, and a stress
  test of G1 (designer's call).
- Reading the results:
  - H1 and the guardrails hold, H4 holds: **diagnosis**. Models recover when told what is wrong.
  - H2 holds, H4 does not: **persistence**. Any push works.
  - Neither H1 nor H2 holds: **capability**. Pushing does not help at this size.
  - Any guardrail fails: the gain is not clean, and it is reported as such.
- Sample size: the builder runs a power simulation from the qwen 7b no-check data before
  registration. If pooled power at +8 points is under 80%, it is reported in the registration and
  the miss-set sampling is revisited, not the hypotheses.

### 5.7 Repo layout (builder may adjust)
- `backstop/core/`: decide, trigger, feedback templates. Pure, fully unit-tested.
- `adapters/bfcl/`: copies of Study 3's `bfcl_env.py` and `canonical.py` with source commit and
  sha256 recorded, plus `miss_func` support and the stopping-is-right metric.
- `study/`: runner, arms, analysis, registration, hash check, run files.
- `evidence/`: as now.

## 6. What the owner decided (2026-11-16 to 17)
Both a paper and a pluggable component; findings first, use case named afterwards; 2 to 3 families
at 7 to 8B, 14B as a conditional later stage; BFCL multi-turn now with qwen exploratory and a fresh
benchmark in the 14B stage; all three outcomes registered with guardrails and the mechanism readout;
new repo with pure core plus adapters.

## 7. Sequence
0. **Spike (throwaway, exploratory):** the 50 Study 3 pilot tasks, `qwen2.5:7b`, N1 and N2. Purpose:
   does anyone recover at all; fix wording and the refusal budget. Runs after the Study 3 queue frees
   the GPU. If N2 recovers fewer than 10% of triggered turns (no-check turns with the trigger pass
   about 5% of the time), stop and report before building the rest (designer's call).
1. Build the core and adapter with tests. Smoke-test the candidate models.
2. Power simulation, then registration committed before any confirmatory call.
3. Confirmatory runs, committed before analysis.
4. Analysis and write-up, nulls reported as prominently as positives.

## 8. Left to the builder
Code structure inside the layout, test design, the smoke-test threshold, the power simulation
method, the cluster method for B, run order and resumption, and exact report formats. Each lands in
the registration before any confirmatory call.
