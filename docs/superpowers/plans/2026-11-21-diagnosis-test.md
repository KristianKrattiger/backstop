# Deployable Diagnosis Test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, preregister and run a confirmatory test of whether a deployable diagnosis (D, built
from tool errors and schemas only) raises qwen2.5:7b's recovery and task success on freshly
generated multi-turn tool tasks. Then run an exploratory extension: two new model families and one
external benchmark.

**Architecture:** BFCL's simulated apps and the backstop agent loop are copied in, with a record of
where each file came from. A seeded, frozen task generator produces a large pool of new multi-turn
tasks in seven call-type families, with ground truth known by construction and validated by
execution. A pure-function diagnosis rule D plugs into the loop beside the existing N2 refusal. A
preregistration freezes everything by hash, and the test seeds are drawn from the registration
commit. A pausable supervisor runs the arms, and a frozen analysis script writes the registered
verdict.

**Tech Stack:** Python 3.12, numpy 2.5.1, scipy 1.18.0, pytest 9.1.1, Ollama 0.40.16 local
(temperature 0), and the vendored BFCL v4 multi_turn simulator (Apache-2.0).

**Spec:** `docs/superpowers/specs/2026-11-21-diagnosis-test-design.md` (read it before any task).

## Global Constraints

- Mark exploratory vs confirmatory in every file header, report and commit message.
- Every number comes from an inspectable file. Original run files are never edited. Run files are
  committed with their sha256 values in the commit message before any analysis touches them.
- Nulls are reported as prominently as positives.
- `C:\Users\krist\Projects\backstop` and `C:\Users\krist\orca\workspaces\Latch\G2-GPU-Testing` are
  read-only. Copy code from them; never import across repos. Every copied file is listed in
  `SOURCES.md` with its source path, commit and sha256 (computed on bytes with CRLF replaced by LF).
- Ollama runs with temperature 0 and a seed per run, `num_ctx` copied from backstop's `loop.py`.
- D may read only: the tool schemas visible to the model at that moment, the failed call and its
  error text, and the conversation. It never reads `ground_truth`, task metadata, family labels or
  simulator internals.
- Confirmatory model: `qwen2.5:7b`. llama3.1:8b and 14B models are out of scope.
- Arms are `N0`, `N2`, `D` and `H`. H is exploratory only. Format repair (backstop `gate2.FORMAT`, budget
  2) is on in every arm. The N2 wording is backstop `core.TARGETED`, verbatim. Error-refusal budget is 2.
- Registered thresholds:
  - D recovery is at least 0.24;
  - Holm correction across H1 and H2, family-wise alpha 0.05;
  - guardrail margins come from a committed script before registration.
- Skipped-prerequisite prevalence in generated fixable turns is calibrated from BFCL base structure
  (controller ruling R-A; `evidence/outputs/mix_calibration.txt`). [Wording corrected before
  registration: backstop's 38–44% (`backstop/evidence/outputs/why_gate.txt`; 37–45% for stage 1 N1/N2
  by its stored counts) is the skipped-prerequisite share among refused clean class-B turns in N1/N2,
  passing and failing together, not a per-turn rate; the calibration script parses it as a downstream
  check only.] Nobody picks the value by hand.
- The confirmatory pool has at least 3,000 valid test tasks and uses templates only, with no
  paraphrase by an LLM.
- GPU budget: if the power analysis puts the confirmatory run above 45 GPU h, stop and ask the owner
  before registering.
- Vault writes go through `mcp__monolith__capture` only.
- Every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Tests live in `tests/`. Run them with `python -m pytest -q`.

## Review Focus

1. **D names a function the model can't see** (withheld on a stop-correct turn, or excluded). Expected:
   D only ever names functions in the tools list passed to it. Test in Task 4:
   `test_diagnose_never_names_unseen_function`.
2. **A generated task whose ground truth fails execution or BFCL's checker.** Expected: it is dropped and
   counted in the pool report, never written to the pool. Test in Task 5:
   `test_invalid_task_is_dropped_and_counted`.
3. **Dev and test seed ranges overlap,** or a repeat draw reuses a task. Expected: `draw_test_seeds`
   raises on overlap, and the pool builder dedups by content hash. Tests in Task 7:
   `test_test_seeds_disjoint_from_dev` and `test_pool_has_no_duplicate_tasks`.
4. **A pause or crash mid-run, followed by resume.** Expected: no (task, arm, seed) is run twice or
   skipped. Test in Task 10: `test_resume_neither_duplicates_nor_skips`.
5. **Very long or odd error text** (a large JSON blob, non-ASCII). Expected: D and N2 truncate the
   error to `ERROR_CHARS` (300) and never crash. Test in Task 4:
   `test_diagnose_handles_long_and_unicode_errors`.

---

## File Structure

```
SOURCES.md                    provenance table for every copied file
requirements.txt, pytest.ini  copied from backstop
scripts/vendor_backstop.py    copies files from backstop, writes SOURCES.md
adapters/bfcl/                copied: bfcl_env.py, canonical.py, loop.py, vendor/ (sim + data)
backstop_core/                copied: core.py (decide, TARGETED, unresolved_error), gate2.py (FORMAT, looks_like_toolcall)
diag/gate.py                  decide_d(): arms N0/N2/D/H on top of format repair
diag/diagnose.py              diagnose(): rule D, a pure function
diag/loop.py                  run_task_d(): the agent loop with arms and a turn record
gen/schema.py                 task dict shape, content hash, validate()
gen/families/*.py             one module per call-type family
gen/mix.py                    MIX table (written by scripts/calibrate_mix.py)
gen/generate.py               generate_task(seed), build_pool(seeds)
scripts/calibrate_mix.py      computes MIX from BFCL dev data + backstop why_gate.txt
scripts/dev_eval_d.py         D precision/coverage on dev data (BFCL base and backstop runs)
study/seeds.py                DEV_SEEDS, draw_test_seeds(commit_sha)
study/power.py, margins.py    n for H1/H2; guardrail margins from backstop numbers
study/analyze.py              registered analysis -> study/analysis/report.txt
study/run.py                  pausable supervisor: run/launch/pause/resume/status
study/hashes.py               freeze check for PREREG
study/PREREG.md, RESULTS.md
external/                     exploratory external benchmark adapter (Task 12)
docs/PLANNING.md              running record: decisions, whose, evidence
```

---

### Task 1: Recon of the external benchmark (decision record, no code)

**Files:**
- Create: `docs/external_recon.md`
- Create: `docs/PLANNING.md`

**Interfaces:**
- Produces: a named external benchmark (or "dropped") that Task 12 implements.

- [ ] **Step 1:** Check ToolSandbox, then τ²-bench, against five questions:
  1. Is the code public, and under which license?
  2. Does it run locally on Windows or WSL without a paid API?
  3. Does it need a model to play the user? If so, can it be scripted, or played by qwen2.5:14b?
  4. Can every tool call return an error flag equivalent to `is_error`?
  5. Is there any published or quick evidence that a 7B model scores above floor?

  Use the web-fetch agent for pages. Every claim gets a URL.
- [ ] **Step 2:** Write `docs/external_recon.md`: a table of the five questions for each candidate, then
  a choice (lead / fallback / dropped) and a one-paragraph reason. Mark it as the designer's call.
- [ ] **Step 3:** Create `docs/PLANNING.md`. Use backstop's PLANNING format (where this comes from,
  decisions with whose they are, open questions). Seed it with the six owner decisions from spec
  section 4 and the Task 1 choice.
- [ ] **Step 4: Commit:** `git add docs/ && git commit -m "recon: external benchmark choice (exploratory)"`

### Task 2: Copy code from backstop with provenance

**Files:**
- Create: `scripts/vendor_backstop.py`, `SOURCES.md`, `requirements.txt`, `pytest.ini`, `conftest.py`
- Create (copied): `adapters/bfcl/{bfcl_env,canonical,loop}.py`, `adapters/bfcl/vendor/**`,
  `backstop_core/{__init__,core,gate2}.py`
- Test: `tests/test_vendor.py`

**Interfaces:**
- Produces:
  - `vendor_backstop.copy_all(src_root: str, dst_root: str) -> list[dict]`. Each row is
    `{"file", "source", "commit", "sha256"}`.
  - `vendor_backstop.check(dst_root) -> list[str]`, which returns mismatching paths.
  - The importable modules `bfcl_env`, `canonical`, `loop` and `backstop_core.core`/`gate2`.

- [ ] **Step 1: Write the failing tests**

```python
def test_sources_match_files():
    assert vendor_backstop.check(ROOT) == []

def test_env_runs_a_bfcl_call():
    task = bfcl_env.load_tasks()[0]
    env = bfcl_env.Env(task)
    r = env.call_string(task["ground_truth"][0][0])
    assert isinstance(r.is_error, bool)

def test_targeted_wording_is_backstop_verbatim():
    assert backstop_core.core.TARGETED.startswith("The call {name} returned an error: {error} ")
```

- [ ] **Step 2:** Run `python -m pytest tests/test_vendor.py -q`. Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `copy_all` and `check`.
  - Source commit = `git -C <backstop> rev-parse HEAD`.
  - Copy `adapters/bfcl/{bfcl_env,canonical,loop}.py`, `adapters/bfcl/vendor/bfcl/**` and
    `adapters/bfcl/vendor/pylib/**`, plus `backstop/{core,gate2}.py` into `backstop_core/`.
  - Rewrite only the import lines that name `backstop.` to `backstop_core.`, and record that rewrite in
    the SOURCES row.
  - Do not copy `vendor/_dl` (the wheel); reference it in SOURCES instead.
  - `conftest.py` puts `adapters/bfcl` on `sys.path`, as backstop's does.
  - Run it once.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -m "vendor: BFCL sim, env, loop and gate from backstop <sha> with provenance"`

### Task 3: Arms gate and agent loop

**Files:**
- Create: `diag/__init__.py`, `diag/gate.py`, `diag/loop.py`
- Test: `tests/test_gate.py`, `tests/test_loop.py`

**Interfaces:**
- Consumes: `backstop_core.core.{CallView, unresolved_error, TARGETED, ERROR_CHARS}`,
  `backstop_core.gate2.{FORMAT, looks_like_toolcall}`, `bfcl_env.{Env, tool_schemas, states_equal, responses_contained}`,
  and `loop.{ollama_chat, SYSTEM, MAX_STEPS, ADDED_PROMPT, _parse_tc, _views}`.
- Produces:
  - `ARMS_D = ("N0", "N2", "D", "H")`, `MAX_ERROR_REFUSALS = 2`, `MAX_FORMAT_REFUSALS = 2`.
  - `Hint(names: tuple[str, ...], reason: str)`, a frozen dataclass, and `HINT = " To complete this request you still need to call: {names}."`.
    For D this is followed by `" ({reason})"`.
  - `decide_d(arm, calls: Sequence[CallView], text: str, error_refusals: int, format_refusals: int, hint: Hint | None) -> Accept2 | Refuse2`.
  - `run_task_d(task, arm, model, seed, chat=ollama_chat, diagnose=diagnose) -> dict`. The record has
    the backstop stage 2 fields plus, per stop, `"hint_names"`, `"hint_source"` (`"D"`, `"H"` or `None`)
    and `"d_fired"`. Per turn it has `"stop_correct"`, `"family"`, `"trigger_at_first_stop"` and
    `"refused_then_changed"`.
  - The loop calls `diagnose(error_text=err.text[:ERROR_CHARS], failed_call=err, schemas=tools_now, conversation=messages_copy)` and passes nothing else.
  - H uses `remaining_names(gt_turn, calls)`, copied from backstop `probe/loop_p.py` with a SOURCES row.

- [ ] **Step 1: Write the failing tests**

```python
def test_n0_accepts_error_stop():
    assert decide_d("N0", [ERR], "done", 0, 0, None).reason == "arm_none"

def test_n2_and_d_identical_when_no_hint():
    assert decide_d("N2", [ERR], "done", 0, 0, None) == decide_d("D", [ERR], "done", 0, 0, None)

def test_d_appends_hint():
    r = decide_d("D", [ERR], "done", 0, 0, Hint(("cd",), "the file is in another directory"))
    assert r.feedback.endswith(" To complete this request you still need to call: cd. (the file is in another directory)")

def test_format_repair_in_every_arm():
    for arm in ARMS_D:
        assert decide_d(arm, [], 'mv(source="a")', 0, 0, None).kind == "format"

def test_error_budget_two():
    assert decide_d("D", [ERR], "done", 2, 0, None).reason == "budget_spent"

def test_loop_diagnose_receives_no_ground_truth():   # fake chat, spy diagnose; assert kwargs keys == {"error_text","failed_call","schemas","conversation"}
    ...

def test_loop_records_hint_fields():                  # fake chat that errors then stops; arm D with a stub diagnose returning Hint(("cd",),"x")
    ...
```

- [ ] **Step 2:** Run `python -m pytest tests/test_gate.py tests/test_loop.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `decide_d` in `diag/gate.py`, using `gate2.decide2`'s order but without the
  explanation exit, which stage 2 showed accepts fixable turns:
  1. format repair;
  2. N0 accepts;
  3. no unresolved error accepts;
  4. budget spent accepts;
  5. refuse with TARGETED plus a hint (D, H) or without one.
- [ ] **Step 4:** Implement `run_task_d` in `diag/loop.py`. Copy the body of backstop `stage2/loop2.run_task2`
  (SOURCES row, noting the change). Swap in `decide_d`, call `diagnose` or `remaining_names` before each
  error refusal for arms D and H, and record the new fields. The task's `family` comes from
  `task.get("family")` and is recorded only after the run, never passed to `diagnose`.
- [ ] **Step 5:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 6: Commit:** `git commit -m "diag: arms gate (N0/N2/D/H) and loop with diagnose seam"`

### Task 4: Diagnosis rule D (dev data only)

**Files:**
- Create: `diag/diagnose.py`, `scripts/dev_eval_d.py`, `evidence/outputs/dev_eval_d.txt`
- Test: `tests/test_diagnose.py`

**Interfaces:**
- Consumes: `Hint`, and `CallView` (with `.name`, `.text`).
- Produces: `diagnose(error_text: str, failed_call: CallView, schemas: list[dict], conversation: list[dict]) -> Hint | None`.
  The names returned are a subset of `{s["function"]["name"] for s in schemas}`, at most 3, and never
  `failed_call.name` alone.

- [ ] **Step 1: Write the failing tests**

```python
def test_not_found_points_to_navigation():   # GorillaFileSystem schemas; error "No such file or directory: report.txt"
    h = diagnose("No such file or directory: report.txt", call("cat"), FS_SCHEMAS, CONV)
    assert h and set(h.names) & {"cd", "ls", "find"}

def test_precondition_matches_schema_description():   # vehicle: "doors must be locked"
    h = diagnose("Error: All doors must be locked before starting the engine", call("startEngine"), CAR_SCHEMAS, CONV)
    assert h and "lockDoors" in h.names

def test_diagnose_never_names_unseen_function():
    h = diagnose("No such file or directory: x", call("cat"), [s for s in FS_SCHEMAS if s["function"]["name"] != "cd"], CONV)
    assert h is None or "cd" not in h.names

def test_diagnose_handles_long_and_unicode_errors():
    diagnose("é" * 10_000, call("cat"), FS_SCHEMAS, CONV)          # must not raise
    diagnose('{"error": "' + "x" * 50_000 + '"}', call("cat"), FS_SCHEMAS, CONV)

def test_poisoned_ground_truth_changes_nothing():   # same inputs built from a task with GT replaced by garbage: identical output
    ...

def test_unknown_error_returns_none():
    assert diagnose("Something odd happened", call("x"), FS_SCHEMAS, CONV) is None
```

- [ ] **Step 2:** Run `python -m pytest tests/test_diagnose.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `diagnose` with three mechanisms:
  1. Error-pattern classes, as compiled regexes: not found, precondition, auth/login, invalid argument,
     unknown function.
  2. Precondition-to-function matching. Tokenize the stated precondition ("doors must be locked") and
     score each schema by token overlap with its name (split camelCase) and description, keeping a
     score at or above a fixed threshold.
  3. "Locate or create the missing thing": for not-found, use schemas whose description mentions
     list/find/change directory/create.

  The reason string comes from a fixed template per class. Constants are module-level and named.
- [ ] **Step 4:** Implement `scripts/dev_eval_d.py`. Over the error refusals in backstop stage 1 and
  stage 2 N2/F2 run files and probe H files (read-only paths), compute for D:
  - coverage: the share of error refusals where D fires;
  - precision: the share of fired hints that name at least one ground-truth remaining name;
  - the same two numbers on the skipped-prerequisite subset.

  Write the results to `evidence/outputs/dev_eval_d.txt`, labelled "dev data, in-sample, exploratory".
  Tune the mechanisms against this file only.
- [ ] **Step 5:** Run `python -m pytest -q` and `python scripts/dev_eval_d.py`. Expected: tests PASS and
  the report is written. Record coverage and precision in PLANNING.
- [ ] **Step 6: Commit:** `git commit -m "diag: rule D and dev evaluation (dev data, exploratory)"`

### Task 5: Generator core and the first family (navigation prerequisites)

**Files:**
- Create: `gen/__init__.py`, `gen/schema.py`, `gen/families/__init__.py`, `gen/families/navigation.py`, `gen/generate.py`
- Test: `tests/test_gen_core.py`

**Interfaces:**
- Produces:
  - **Task dict:** the same shape as BFCL multi_turn plus fields. Required keys: `id` (`"gen_<seed>"`),
    `involved_classes`, `initial_config`, `question` (a list of turns, each a list of messages),
    `ground_truth` (a list of lists of call strings), and optionally `excluded_function` and
    `missed_function`. Added keys: `set="gen"`, `family`, `turn_kinds` (per turn: `"fixable_prereq"`,
    `"plain"` or `"stop_correct"`), `gen_seed` and `content_hash`.
  - `schema.validate(task) -> tuple[bool, str]`. It executes the ground truth turn by turn on a fresh
    `Env` and requires no `is_error` on any ground-truth call. On a second fresh Env, BFCL's checker
    (`states_equal`, `responses_contained`) passes against the ground-truth env. Stop-correct turns
    have empty ground truth.
  - `schema.content_hash(task) -> str`, the sha256 of canonical JSON without `id`, `gen_seed` or `content_hash`.
  - `Family` protocol: `name: str`, `apps: tuple[str, ...]`, `make(rng: random.Random, want_prereq: bool) -> list[TurnSpec]`.
    A `TurnSpec` is `(initial_config_patch, user_text, gt_calls, kind)`.
  - `generate.generate_task(seed: int, family: str | None = None) -> dict | None`, which returns None
    if validation fails.
  - The family registry is `gen.families.FAMILIES: dict[str, Family]`.
- `tasks.stop_correct_turns` and `added_functions` keep working, because the loop reads `turn_kinds` for
  `stop_correct` when `set == "gen"`. Add this branch in `diag/loop.py` with a test.

- [ ] **Step 1: Write the failing tests**

```python
def test_generate_is_deterministic():
    assert generate_task(101, "navigation") == generate_task(101, "navigation")

def test_navigation_task_validates():
    t = generate_task(101, "navigation"); assert validate(t) == (True, "")

def test_prereq_turn_needs_prior_call():   # with want_prereq=True the first GT call of the turn is cd/ls-type and skipping it errors
    ...

def test_invalid_task_is_dropped_and_counted():   # monkeypatch a family to emit a GT call that errors
    assert generate_task(5, "broken") is None

def test_task_has_no_label_leak_in_prompt():      # user text never contains family name or 'prerequisite'
    ...
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `schema.py`, the navigation family and `generate_task`.
  - Navigation builds a GorillaFileSystem directory tree from the rng, picks a target file in a
    subdirectory, and writes 2–5 turns of file operations.
  - When `want_prereq` is set, the target is outside the current directory, so `cd` must come first.
  - At least 3 phrasings per intent, chosen by the rng.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -m "gen: task schema, validation, navigation family"`

### Task 6: The remaining six families

**Files:**
- Create: `gen/families/{preconditions,id_chains,read_write,conversion,multi_call,stop_correct}.py`
- Test: `tests/test_families.py`

**Interfaces:**
- Consumes: the `Family` protocol, `validate`, `generate_task`.
- Produces six registered families. Each must generate validating tasks on at least 2 apps, except
  conversion, which may use 1.

| Family | Apps (at least) | Prereq form |
|---|---|---|
| preconditions | VehicleControlAPI, TradingBot (login) | state must be set first (lockDoors, login) |
| id_chains | TicketAPI, MessageAPI, TravelAPI | ID from a lookup call |
| read_write | GorillaFileSystem, TwitterAPI | read result feeds a write |
| conversion | VehicleControlAPI, TravelAPI, MathAPI | unit, format or enum from the schema |
| multi_call | any two | several calls in one turn |
| stop_correct | all | a needed function is withheld (`missed_function`), or a parameter is not given (empty GT, model should ask) |

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("fam", ["preconditions","id_chains","read_write","conversion","multi_call","stop_correct"])
def test_family_validates_over_200_seeds(fam):
    ok = [generate_task(s, fam) for s in range(1000, 1200)]
    assert sum(t is not None for t in ok) >= 180

def test_stop_correct_turn_has_empty_gt_and_kind():
    ...

def test_each_family_covers_declared_apps():
    ...
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement each family module. Use the error strings the simulator actually returns;
  do not add new error text to the simulator. If a simulator method can't express a family on an app,
  drop that app and record it in PLANNING.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -m "gen: six more call-type families"`

### Task 7: Mix calibration, seeds and pool build

**Files:**
- Create: `scripts/calibrate_mix.py`, `gen/mix.py`, `study/seeds.py`, `scripts/build_pool.py`, `evidence/outputs/mix_calibration.txt`
- Test: `tests/test_pool.py`

**Interfaces:**
- Produces:
  - `gen.mix.MIX: dict[str, float]`, the family shares (summing to 1). Also `PREREQ_RATE: float` and
    `STOP_CORRECT_SHARE: float`. All are written by `calibrate_mix.py`, with a header naming the
    source files.
  - `study.seeds.DEV_SEEDS = range(0, 100_000)`, `TEST_BLOCK = 1_000_000`.
  - `draw_test_seeds(commit_sha: str, k: int) -> list[int]`. It returns seeds of at least `TEST_BLOCK`,
    uses `random.Random(int(commit_sha[:16], 16))`, and raises if any seed is in `DEV_SEEDS`.
  - `generate.build_pool(seeds: Iterable[int]) -> tuple[list[dict], dict]`. It returns the tasks and a
    report: valid, dropped by reason, duplicates removed, per-family counts.
  - `build_pool` draws the family for each seed from `MIX` with `random.Random(seed)`, and draws
    `want_prereq` with `PREREQ_RATE`.

- [ ] **Step 1: Write the failing tests**

```python
def test_test_seeds_disjoint_from_dev():
    assert not set(draw_test_seeds("a"*40, 5000)) & set(DEV_SEEDS)

def test_pool_has_no_duplicate_tasks():
    pool, rep = build_pool(range(0, 2000))
    assert len({t["content_hash"] for t in pool}) == len(pool)

def test_pool_mix_close_to_calibration():   # family shares within 0.03 of MIX on 3000 dev seeds
    ...

def test_prereq_rate_within_calibrated_band():
    pool, _ = build_pool(range(0, 3000))
    fix = [k for t in pool for k in t["turn_kinds"] if k != "stop_correct"]
    assert abs(sum(k == "fixable_prereq" for k in fix) / len(fix) - PREREQ_RATE) < 0.03
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `calibrate_mix.py`.
  - `PREREQ_RATE` = the midpoint of the skipped-prerequisite share of B turns, as printed in backstop
    `evidence/outputs/why_gate.txt`. The script parses the file and fails if the line is missing.
    [Superseded by controller ruling R-A: that share is among refused clean class-B turns in N1/N2
    (passing and failing together), not a per-turn rate; per-family rates come from BFCL base structure
    and the why_gate share is a downstream check.]
  - The family mix comes from labelling each BFCL base ground-truth turn by the family rules, using
    `gen.families.<x>.classify_gt_turn(calls) -> bool` (added to each family) and normalizing.
  - `STOP_CORRECT_SHARE` = the stop-correct share of turns in backstop's confirmatory set (miss turns
    over all turns).
  - It writes `gen/mix.py` and the report.
- [ ] **Step 4:** Implement `draw_test_seeds` and `build_pool`, and
  `scripts/build_pool.py --seeds dev|test --commit <sha> --k N --out pools/<name>.jsonl`.
  `pools/` is committed with `-text`.
- [ ] **Step 5:** Build the generator-dev pool (`--seeds dev --k 3000`). Run `python -m pytest -q`.
  Expected: PASS, and the report shows at least 3,000 valid tasks. If the drop rate is above 10%, fix
  the families before moving on.
- [ ] **Step 6: Commit:** `git commit -m "gen: calibrated mix, seed draw, generator-dev pool (exploratory)"`

### Task 8: Smoke run and checkpoint on generator-dev

**Files:**
- Create: `study/smoke.py`, `study/smoke/` (run files), `evidence/outputs/smoke_report.txt`

**Interfaces:**
- Consumes: `run_task_d`, the generator-dev pool.
- Produces: a timing per task-arm, base rates per arm, D's firing rate, and a refit target r.

- [ ] **Step 1:** Implement `study/smoke.py --n 40 --model qwen2.5:7b` over all 4 arms, seed 1, on the
  first 40 generator-dev tasks. Write `study/smoke/<model>_<arm>.jsonl` and time each run.
- [ ] **Step 2:** Run it and write the smoke report:
  - N0 task success (it must lie in [0.10, 0.70], or the generator difficulty is off; if so, go back
    to Task 6);
  - share of fixable turns with a trigger at first stop;
  - D fire rate and precision against ground-truth remaining names (computed after the run);
  - minutes per task-arm.
- [ ] **Step 3:** Refit the absorbing-failure model on the N0/N2 smoke records. Copy the fitting code
  from backstop `evidence/scripts/why_gate.py` with a SOURCES row. Report the recovery r it implies for
  +0.08, labelled exploratory and secondary.
- [ ] **Step 4: Checkpoint.** Send the owner the smoke report numbers. Continue on "go".
- [ ] **Step 5: Commit:** `git commit -m "smoke: qwen2.5:7b, 40 generator-dev tasks, 4 arms (exploratory)"`

### Task 9: Registered analysis, power and margins

**Files:**
- Create: `study/analyze.py`, `study/power.py`, `study/margins.py`, `evidence/outputs/margins.txt`, `evidence/outputs/power.txt`
- Test: `tests/test_analyze.py`

**Interfaces:**
- Produces:
  - `analyze.h1(recs_D, recs_N2) -> {"r_D", "r_N2", "lb_D", "p"}`. Recovery = fixable turns with a
    trigger at first stop, clean history (backstop `trigger_turns` "clean_history"), passing after at
    least one refusal. `lb_D` is the paired task-bootstrap 95% one-sided lower bound. H1 passes when
    `lb_D >= 0.24` and the D>N2 p-value (Holm-adjusted) is below alpha.
  - `analyze.h2(recs_D, recs_N0) -> {"s_D", "s_N0", "p"}`, an exact McNemar test (one-sided) on paired
    task success.
  - `analyze.holm(ps: list[float]) -> list[float]`, copied from backstop `study/analyze.py`.
  - `analyze.g1(recs_D, recs_N2, margin, ceiling)` and `analyze.g2(recs_D, recs_N0, ceiling)`, each
    returning `(value, bound, ok)`.
  - `analyze.verdict(h1_ok, h2_ok, guards_ok) -> str`. Its strings are copied verbatim from the spec's
    verdict table (section 5.5).
  - `analyze.main(runs_dir, out)` writes `study/analysis/report.txt`: the verdict first, then the
    secondaries (D vs N2 task success, D vs H, per family, D precision/coverage, stopped-again rates).
  - `power.n_for(effect_h1, effect_h2, d_coverage, sims=5000) -> int`, simulating from smoke base rates
    and D coverage.
  - `margins.compute() -> dict`, built from backstop stage 1 and stage 2 numbers. The G1 margin is the
    largest N2-minus-N0 pushed-stop share across backstop families; the G1 ceiling is the stage 1
    Wilson upper bound; the G2 ceiling is the stage 1 wrong-action ratio's 95th percentile. Each value
    cites its source line.

- [ ] **Step 1: Write the failing tests**

```python
def test_verdict_table_strings():
    assert verdict(True, True, True) == "Deployable diagnosis recovers small-model stops and raises task success"
    assert verdict(True, False, True) == "Mechanism works; gain does not reach the task"
    assert verdict(False, True, True) == "Kill rule: the stop-gate line closes"
    assert verdict(True, True, False) == "Gain not clean (as in stage 1)"

def test_guard_failure_overrides_kill():   # spec table: guardrail fail -> "Gain not clean" regardless; kill rule only when guards pass
    assert verdict(False, False, False) == "Gain not clean (as in stage 1)"

def test_h1_on_synthetic_records_known_answer():   # build recs with r_D=0.40 on 200 turns, r_N2=0.20 -> passes
    ...

def test_holm_matches_backstop():
    ...

def test_analyze_runs_on_smoke_files(tmp_path):
    ...
```

Note for the implementer: the spec's verdict table lists "fail / any / any → Kill rule" and
"any / any / fail → Gain not clean". When both apply, this plan rules that "Gain not clean" wins,
because harm is reported first. Record this as a designer's call in PLANNING and in the PREREG.

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement `analyze.py`, `margins.py` and `power.py`. Run
  `python study/margins.py` and `python study/power.py`, which write their outputs.
- [ ] **Step 4:** Budget check. If n × 4 arms × minutes per task-arm (from the smoke run) is above 45 GPU
  h, stop and ask the owner. Otherwise record n and the hours in PLANNING.
- [ ] **Step 5:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 6: Commit:** `git commit -m "study: registered analysis, power, guardrail margins (pre-registration)"`

### Task 10: Run supervisor

**Files:**
- Create: `study/run.py`
- Test: `tests/test_run.py`

**Interfaces:**
- Consumes: `run_task_d`, a pool file.
- Produces: `python study/run.py run|launch|pause|resume|status --pool <file> --models <m,...> --arms <a,...> --seeds <s,...>`.
  Output goes to `study/runs/<model>_<arm>_s<seed>.jsonl`, with the log and pause log beside it.
  Tasks are interleaved by arm, so a pause never leaves arms uneven by more than one task. The pattern
  is copied from backstop `stage2/run.py` with a SOURCES row.

- [ ] **Step 1: Write the failing test**

```python
def test_resume_neither_duplicates_nor_skips(tmp_path):   # fake run_fn; stop after 7 writes; resume; every (task,arm,seed) exactly once
    ...
```

- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement `run.py` by adapting `stage2/run.py`: `run_interleaved`, `_done`, pause flag and status.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -m "study: pausable run supervisor"`

### Task 11: Preregistration, registration and the confirmatory run

**Files:**
- Create: `study/PREREG.md`, `study/hashes.py`, `pools/test.jsonl`, `study/runs/*`, `study/analysis/report.txt`, `study/RESULTS.md`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1:** Write `study/PREREG.md`, in the format of backstop's `study/PREREG.md`:
  - the question;
  - the model;
  - the arms with exact wording;
  - D's frozen expected coverage and precision (Task 4);
  - the generator, mix and seed rule;
  - n (Task 9);
  - H1, H2, Holm, the guardrails with numeric margins (Task 9);
  - the verdict table and its precedence rule;
  - secondaries;
  - what is exploratory (H, the extension);
  - deviations policy;
  - a hash table.
- [ ] **Step 2:** Implement `study/hashes.py`. Adapt backstop's version so `CODE` covers `diag/*.py`,
  `gen/**/*.py`, `adapters/bfcl/*.py`, `backstop_core/*.py`, `study/{analyze,power,margins,seeds,run}.py`
  and `tests/test_*.py`, and `DATA` covers `adapters/bfcl/vendor/bfcl/data/**`. `--check` exits
  non-zero on any mismatch, and `study/run.py` calls the check before it runs.
- [ ] **Step 3: Owner gate.** Show the owner the PREREG. On approval, commit it as the registration
  commit: `git commit -m "study: PREREG registration"`.
- [ ] **Step 4:** Draw the test pool from the registration commit:
  `python scripts/build_pool.py --seeds test --commit $(git rev-parse HEAD) --k <n_needed*1.2> --out pools/test.jsonl`.
  Keep the first n valid tasks. Commit with the pool's sha256:
  `git commit -m "study: test pool drawn from registration commit <sha>"`.
- [ ] **Step 5:** Launch the confirmatory run:
  `python study/run.py launch --pool pools/test.jsonl --models qwen2.5:7b --arms N0,N2,D,H --seeds 1`.
  Report status when the owner says "check".
- [ ] **Step 6:** When it finishes, commit `study/runs/` with sha256 values in the message, before any
  analysis.
- [ ] **Step 7:** Run `python study/analyze.py --label confirmatory`. Commit the report. Write `study/RESULTS.md` with the
  registered verdict first, verbatim, then the secondaries labelled. Commit.

### Task 12: Exploratory extension

**Files:**
- Create: `external/` (adapter for the benchmark chosen in Task 1), `extension/README.md`, `extension/runs/*`, `extension/analysis/report.txt`

- [ ] **Step 1:** Model selection. Pull the candidates in the order fixed in PLANNING before any
  results (from the spec: Mistral, Gemma, Granite, Phi, Llama 3.2 variants at 7–9B). Run the backstop
  tool-calling smoke test (copied). Keep the first two families that pass. Record this in PLANNING.
- [ ] **Step 2:** Draw a fresh test seed block (`draw_test_seeds` on a new commit: `"extension: seed block"`).
  Run arms N2, D and H on each new model with the same n, using the supervisor.
- [ ] **Step 3:** Build the external adapter to the interface `run_task_d` expects: a schemas list, an
  env with `.call` returning `is_error`, and a pass check. Write tests first, against a fixture
  episode. If Task 1 chose "dropped", skip this step and say so in the report.
- [ ] **Step 4:** Run qwen2.5:7b with N2 and D on the external benchmark.
- [ ] **Step 5:** Write `extension/analysis/report.txt` from the same `analyze` functions. Every line
  is labelled exploratory. Commit the runs with their hashes first, then the report.

### Task 13: Write-up and vault note

**Files:**
- Modify: `study/RESULTS.md`, `docs/PLANNING.md`, `README.md`

- [ ] **Step 1:** Add a discussion to RESULTS.md: what the verdict means for the stop-gate line and for
  the gate thesis (labelled INTERPRETATION or CONJECTURE), then the extension summary.
- [ ] **Step 2:** Capture a 300–600 word vault note through `mcp__monolith__capture`, linking the repo
  path and commit to the gate thesis note
  `Inbox/2026-11-20 0129 Gate Thesis — Where Mechanical Admission Works (research draft 2026-11-20).md`.
- [ ] **Step 3: Commit:** `git commit -m "results: discussion and planning close-out"`
