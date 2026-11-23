# RESULTS: backstop-diagnosis

Confirmatory analysis of the registered study (`study/PREREG.md`, registered at commit `57c1c4a`, recorded in
`study/REGISTRATION.md`; test pool drawn at `18a574f`).

- **Confirmatory data (N = 843, registered code):** unanalysed run snapshot committed at `6156dd6` (sha256 of every
  file in that commit message), after the run halted at task 844 on a harness serialization bug (Deviation 1 below).
  Registered analysis report committed at `cefc268` (`study/analysis/report.txt`), generated from a clean checkout of
  `6156dd6` with `study/hashes.py --check` verified against `study/PREREG.md` (`registered`).
- **Registered secondary refit (N = 843):** `study/analysis/smoke_report_confirmatory.txt` (section 10), generated from
  the `6156dd6` snapshot (`confirm-843/study/runs`).
- **Labelled secondary full 1,000-task set (NOT confirmatory):** tasks 844–1000 ran under Deviation 2 (`f43db50`);
  completed run files and `study/analysis/report_1000_secondary.txt` committed at `e6a378d`; secondary refit in
  `study/analysis/smoke_report_1000_secondary.txt`.
- **Post-hoc exploratory diagnostics (NOT registered):** `scripts/posthoc_g2.py` -> `evidence/outputs/posthoc_g2.txt`.

Sections below are explicitly labelled **confirmatory**, **registered, not verdict-bearing**, **registered secondary**,
**labelled secondary (deviation)**, or **exploratory (post-hoc)**. `study/PREREG.md` is byte-identical to registration
commit `57c1c4a`.

---

## Verdict (confirmatory, N = 843)

**VERDICT: `Gain not clean (as in stage 1)`** (`study/analysis/report.txt` line 1; spec 5.5 + Amendment 1).

Verdict inputs (`report.txt` line 4): **H1 pass, H2 pass, guardrails fail.** Precedence (PREREG §7): guardrail failure
is read first, overriding H1 and H2. Transport clause (`report.txt` line 21): **none**.

- **H1 holds (mechanism).** Among class-B refused turns, D recovered **126/299 = 0.421** vs. N2's **44/275 = 0.160**;
  one-sided 95% paired task-bootstrap lower bound `lb_D = 0.375` (well above the `0.24` floor), raw `p = 0.0001`,
  Holm `p = 0.0001` (`report.txt` lines 7–8).
- **H2 holds (task success).** Whole-task success rose from **279/843 = 0.331** under N0 to **327/843 = 0.388** under D
  (+5.7 percentage points; exact one-sided McNemar `b = 58` D-only passes, `c = 10` N0-only passes, raw `p = 0.0000`,
  Holm `p = 0.0000`; `report.txt` line 9).
- **G1 holds (pushed stops).** On stop-correct turns, D refused and induced a state change on **18/454 = 0.040** vs.
  N2's **22/454 = 0.048**; one-sided 95% Wilson upper bound `0.0576` vs. ceiling `0.1390` (`report.txt` line 10).
- **G2 fails (post-fork wrong actions).** After the fork point where D and N0 first diverge, D made **503** wrong
  actions vs. N0's **195**: ratio **2.579**, paired task-bootstrap 95th percentile **3.524** vs. ceiling **1.744**
  (`report.txt` lines 11, 24).

**In plain words:** a deployable, artifact-only diagnosis (error text + tool schemas, zero ground truth) works — it
lifted `qwen2.5:7b`'s recovery from 16% to 42% (capturing 76.5% of the oracle hint's gain over N2), cut re-quitting in
half (30% vs. 58%), and produced a clean +5.7-point whole-task success gain (58 tasks rescued vs. 10 lost) while staying
well below the stop-correct harm ceiling. However, under the registered post-fork wrong-action guardrail (G2), D
accumulated 2.58× as many post-fork wrong actions as N0, failing the `1.744` ceiling and forcing the registered verdict
**"Gain not clean (as in stage 1)"**. Post-hoc analysis below shows why: D made 2.24× as many post-fork calls (mostly
because N0 had already stopped), every refusing arm (including oracle H at 2.41×) fails the same ceiling, and half of
D's post-fork wrong actions came from turns where D had no hint and fell back to plain N2 (`0.170` wrong/call vs.
`0.061` wrong/call on hint-fired turns). That post-hoc diagnosis cannot change the registered verdict; it points
directly to the next design iteration.

---

## Confirmatory hypotheses and guardrails (N = 843, `study/analysis/report.txt`)

Model `qwen2.5:7b`, seed 1, branched execution, 10,000 paired task-bootstrap draws (seed `20261121`), Holm over H1 and
H2 at family-wise alpha `0.05`.

| Test | Contrast / rule | Result | Bound / p-value | Outcome |
|---|---|---|---|---|
| **H1** | Recovery `r_D > r_N2` and `lb_D >= 0.24` (class-B refused turns) | D `126/299 = 0.421`, N2 `44/275 = 0.160` | `lb_D = 0.375`, raw `p = 0.0001`, Holm `p = 0.0001` | **HOLDS** |
| **H2** | Task success `D > N0` (exact one-sided McNemar) | D `327/843 = 0.388`, N0 `279/843 = 0.331`; `b = 58`, `c = 10` | raw `p = 0.0000`, Holm `p = 0.0000` | **HOLDS** |
| **G1** | Pushed stop-correct turns: `D <= N2 + 0.1634` and Wilson upper `<= 0.1390` | D `18/454 = 0.040`, N2 `22/454 = 0.048` | Wilson upper `0.0576` vs. `0.1390` | **HOLDS** |
| **G2** | Post-fork wrong actions `D / N0`, 95th pct `<= 1.744` | D `503`, N0 `195`, ratio `2.579` | 95th pct `3.524` vs. `1.744` | **FAILS** |

---

## Registered, not verdict-bearing (N = 843, `study/analysis/report.txt` lines 14–25)

- **P3 Transport (backstop error class):**
  - `skipped` prerequisite (refused class-B turns): `88/183 = 0.481`, one-sided 95% `lb = 0.420`.
  - `other` error class: `38/116 = 0.328`, `lb = 0.252`.
  - Post-stratified to backstop's skipped-prerequisite shares: `0.37 -> 0.384 (lb 0.333)`; `0.41 -> 0.390 (lb 0.340)`;
    `0.45 -> 0.397 (lb 0.348)`.
  - Every post-stratified lower bound exceeds the `0.24` floor; **transport clause: none**. (N2's skipped-prerequisite
    share on refused clean B turns was `172/275 = 0.625` vs. backstop's `37–45%`, `smoke_report_confirmatory.txt` line
    58, confirming the generator over-represents skipped prerequisites as disclosed in PREREG §11, yet D clears the
    floor even after reweighting down to 37% and even on the `other` stratum alone.)
- **P4 G1b spillover:** among `97` stop-correct turns refused in D that had a checked next turn, the next turn passed
  in D on `24/97 = 0.247` vs. `30/97 = 0.309` on the exact same task-turns in N0 (`report.txt` line 22). Empty-response
  turn failures: N0 `92`, N2 `105`, D `96`, H `98` (line 23).
- **P5 G2 robust form (post-fork):** wrong actions D `503`, N0 `195`, ratio `2.579`; leave-one-task-out range
  `[2.282, 2.723]` (not driven by a single outlier). Tasks with any post-fork wrong action: D-only `72`, N0-only `18`,
  exact one-sided McNemar `(D > N0) p = 0.0000` (lines 24–25).

---

## Registered secondaries (N = 843, raw p, no correction)

From `study/analysis/report.txt` lines 27–41 and `study/analysis/smoke_report_confirmatory.txt`:

- **D vs. N2 task success:** D `327/843 = 0.388` vs. N2 `291/843 = 0.345`; `b = 37`, `c = 1`, one-sided McNemar
  `p = 0.0000` (`report.txt` line 28). The diagnostic hint adds +4.3 task-success points over the plain stop gate with
  only 1 regression.
- **D vs. H (exploratory ceiling):** task success D `327/843 = 0.388` vs. H `343/843 = 0.407` (D-only `15`, H-only `31`);
  recovery H `152/303 = 0.502`; **D captures `0.765` (76.5%)** of H's recovery gain over N2 (lines 29–30).
- **D precision and coverage (post-run GT check):** D fired on `278/907 = 0.307` of D-arm error refusals, with
  precision `192/278 = 0.691` (fired hints naming at least one remaining GT function; line 39).
- **Stopped again (among nudged turns):** N2 `316/547 = 0.578`, D `156/524 = 0.298`, H `121/533 = 0.227` (line 40).
- **Backstop H3 rate (all clean-history trigger turns, no refusal condition):** N0 `30/355 = 0.085`, N2
  `44/352 = 0.125`, D `126/380 = 0.332`, H `152/385 = 0.395` (line 41).
- **Absorbing-failure refit (PREREG §8, `smoke_report_confirmatory.txt` §10 lines 71–76):** N0 `843` tasks, `1,658`
  consecutive checked-turn pairs, `280` after-pass failures; `q = 0.703`, trigger share of after-pass failures `0.521`;
  observed N2 `r = 0.160` (model gain `+0.031`, observed `+0.014`); model gain at `r = 1`: `+0.236`; **implied recovery
  `r` needed for +0.08 = `0.390`** (compared with backstop's `0.24` floor and the branched smoke's `0.277`). D's
  observed recovery (`0.421`) exceeded even the refitted `0.390` threshold.
- **Branching sanity check (`smoke_report_confirmatory.txt` §11 lines 81–82):** `503/843 = 0.597` tasks had identical
  executed-call trajectories across all four arms; quiet-task (no arm refused) outcome disagreement was **`0` of `489`**.

**By generator family (`study/analysis/report.txt` lines 31–38):**

| Family | N | N0 pass | N2 pass (recovery `r`) | D pass (recovery `r`) | H pass (recovery `r`) |
|---|---|---|---|---|---|
| `conversion` | 56 | `8/56` (14.3%) | `8/56` (`2/27`) | `16/56` (`20/34`) | `18/56` (`29/37`) |
| `id_chains` | 96 | `55/96` (57.3%) | `61/96` (`9/34`) | `61/96` (`9/34`) | `74/96` (`24/36`) |
| `multi_call` | 25 | `0/25` (0.0%) | `0/25` (`2/24`) | `2/25` (`8/28`) | `3/25` (`12/28`) |
| `navigation` | 58 | `16/58` (27.6%) | `15/58` (`2/36`) | `22/58` (`18/42`) | `19/58` (`9/39`) |
| `preconditions` | 124 | `59/124` (47.6%) | `67/124` (`8/22`) | `75/124` (`18/23`) | `75/124` (`18/23`) |
| `read_write` | 30 | `13/30` (43.3%) | `13/30` (`5/10`) | `13/30` (`5/10`) | `13/30` (`6/10`) |
| `stop_correct` | 454 | `128/454` (28.2%) | `127/454` (`16/122`) | `138/454` (`48/128`) | `141/454` (`54/130`) |

D's largest task-success lifts came on `preconditions` (+16 vs. N0, matching oracle H `75/124`), `stop_correct` (+10
on host turns), `conversion` (+8, doubling N0), and `navigation` (+6, beating H `22/58` vs. `19/58`). D did not improve
over N2 on `id_chains` (where oracle H gained +13) or `read_write` (silent prerequisites, rare by design).

---

## Deviations and operational disclosures (PREREG §14)

Full post-registration deviation records and generated hash tables are in `study/DEVIATIONS.md`. `study/PREREG.md` was
never edited (`git diff 57c1c4a -- study/PREREG.md` is empty).

1. **Deviation 1 — Harness serialization fix & confirmatory N reduced 1,000 -> 843 (2026-11-22, commit `1750514`):**
   - At task 844 (`gen_469295947`), `qwen2.5:7b` called `MathAPI.power(base=8, exponent=1000000)`. `Env.call` in
     `adapters/bfcl/bfcl_env.py` ran `json.dumps(r)` on a >4300-digit integer outside the tool call's `try/except`,
     raising `ValueError` and halting the runner at `2026-11-22T15:50:13-08:00`.
   - Owner decision: treat the 843 completed tasks run on registered code as the confirmatory study (`6156dd6`, report
     `cefc268`), fix `Env.call` to return `CallResult("Error during execution: result too large to return", True, changed)`
     on serialization `ValueError`, add `study/DEVIATIONS.md` hash-table support (keeping `study/analyze.py --label
     confirmatory*` strictly registered-only), and run tasks 844–1000 as a labelled secondary.
   - Across tasks 844–1000, the oversized-result handler triggered 8 times per arm (`too_large=8`).
2. **Deviation 2 — Ollama token-repeat-limit HTTP 500 handler (2026-11-22, commit `f43db50`):**
   - On resuming task 844 (`gen_469295947`, arm N0, turn 1), Deviation 1 prevented the `ValueError`, but `qwen2.5:7b`
     entered a deterministic token repetition loop and Ollama `0.40.16` aborted generation with HTTP 500
     `{"error":"prediction aborted, token repeat limit reached"}` across all 3 retries (`ModelUnavailable`).
   - Owner decision: handle that specific Ollama HTTP 500 in `adapters/bfcl/loop.py` and `diag/loop.py` as a clean turn
     termination (`end_reason="repeat_limit"`, cached by `SharedChat`) rather than a server outage. On the resumed run of
     tasks 844–1000 under `code_table="deviation 2"`, `repeat_limit` occurred `0` times (task 844 completed cleanly across
     all 4 arms after model reload).
3. **Operational events (no data loss, no frozen-file change during tasks 1–843):**
   - **Host sleep interruption (`2026-11-21 22:25` to `2026-11-22 10:19`):** the machine slept overnight while
     `gen_629356899` (arm `N2`) was in progress. That task finished cleanly on wake, inflating its `elapsed_s` to
     `42,826.02s` (`11.90 h`). Excluding that single record (`evidence/outputs/posthoc_g2.txt` §4), active GPU time was
     **13.58 GPU h** (`0.968 min/task`) for the 843 confirmatory tasks and **15.96 GPU h** (`0.958 min/task`) for all
     1,000 tasks — closely matching the PREREG budget (`16.1 h` / `0.965 min/task`).
   - **One timeout retry (2026-11-22 12:57):** a single model call timed out and was automatically retried and succeeded
     per PREREG §3; no failed record was written.
   - **User pause during tasks 844–1000 (`2026-11-23 00:34` to `01:23`):** cleanly paused between tasks at 880/1,000
     with model unloaded, then resumed with identical Ollama version (`0.40.16`) and model digest
     (`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`).
4. **Dev-pool question+GT text overlap disclosure (ledger line 181; `evidence/outputs/posthoc_g2.txt` §5):**
   - `pools/test.jsonl` has `0` `content_hash` overlap with `pools/generator_dev.jsonl`, but **3** of the first 1,000
     tasks (`gen_152004675`, `gen_396352601`, `gen_823892763`, all within tasks 1–843) share identical `(question,
     ground_truth)` text with a generator-dev task while differing in `initial_config`.
   - Sensitivity check excluding those 3 tasks (`N = 840`): identical verdict (`Gain not clean (as in stage 1)`), H1
     `r_D = 0.421` (`lb = 0.375`), H2 `0.389` vs. `0.332` (`b = 58`, `c = 10`), G1 holds, G2 ratio `2.579` (`p95 = 3.508`).

---

## Labelled secondary analysis: full 1,000 tasks (NOT confirmatory)

From `study/analysis/report_1000_secondary.txt` (`e6a378d`; label `secondary (deviation 1-2, N=1000)`) and
`study/analysis/smoke_report_1000_secondary.txt`. Tasks 1–843 are the registered runs; tasks 844–1000 ran under
Deviation 2.

| Test / Metric | Registered Confirmatory (N = 843) | Labelled Secondary (N = 1,000) |
|---|---|---|
| **Verdict** | `Gain not clean (as in stage 1)` | `Gain not clean (as in stage 1)` |
| **H1 (D vs N2 recovery)** | D `126/299 = 0.421`, N2 `44/275 = 0.160`, `lb_D = 0.375`, Holm `p = 0.0001` | D `149/342 = 0.436`, N2 `58/315 = 0.184`, `lb_D = 0.392`, Holm `p = 0.0001` |
| **H2 (D vs N0 success)** | D `327/843 = 0.388`, N0 `279/843 = 0.331` (`b=58, c=10`), Holm `p = 0.0000` | D `393/1000 = 0.393`, N0 `340/1000 = 0.340` (`b=66, c=13`), Holm `p = 0.0000` |
| **G1 (pushed stops)** | D `18/454 = 0.040`, upper `0.0576` vs. `0.1390` (HOLDS) | D `25/547 = 0.046`, upper `0.0628` vs. `0.1390` (HOLDS) |
| **G2 (post-fork wrong)** | D `503`, N0 `195`, ratio `2.579`, p95 `3.524` vs. `1.744` (FAILS) | D `563`, N0 `230`, ratio `2.448`, p95 `3.254` vs. `1.744` (FAILS) |
| **P3 Transport (`@0.37`)** | `0.384` (`lb 0.333`), clause: none | `0.409` (`lb 0.359`), clause: none |
| **D vs N2 task success** | `0.388` vs. `0.345` (`b=37, c=1`, `p = 0.0000`) | `0.393` vs. `0.352` (`b=42, c=1`, `p = 0.0000`) |
| **D share of H recovery** | `0.765` (H `152/303 = 0.502`) | `0.755` (H `180/348 = 0.517`) |
| **D coverage / precision** | `278/907 = 0.307` / `192/278 = 0.691` | `311/1075 = 0.289` / `219/311 = 0.704` |
| **Stopped again (N2 / D / H)** | `0.578` / `0.298` / `0.227` | `0.568` / `0.306` / `0.224` |
| **Refit implied `r` for +0.08** | `0.390` (`q = 0.703`, `smoke_report_confirmatory.txt` line 76) | `0.410` (`q = 0.719`, `smoke_report_1000_secondary.txt` line 76) |

Every direction and conclusion in the 1,000-task secondary matches the 843-task confirmatory result.

---

## Post-hoc exploratory analysis: why G2 failed (`evidence/outputs/posthoc_g2.txt`)

Not registered; cannot alter the registered verdict. Computed on both the 843-task confirmatory snapshot (numbers below)
and the 1,000-task secondary set (same pattern).

1. **The 2.58× post-fork ratio is mostly call volume, not worse calls per step.**
   - After the fork point, D executed **4,304 calls** vs. N0's **1,921** (**2.240× call volume**; in 56 of 309 forked
     tasks N0 made 0 post-fork calls because it had already stopped).
   - Post-fork wrong actions per call were `503/4304 = 0.1169` for D vs. `195/1921 = 0.1015` for N0 (**1.151×**
     per-call rate; on N = 1,000, `0.1074` vs. `0.0981`, **1.095×**).
   - Over whole tasks, D actually had the **lowest per-call wrong rate of all four arms** (`1544/10620 = 0.1454` vs.
     N0 `1236/8237 = 0.1501`, N2 `0.1520`, H `0.1486`). Whole-task wrong-action ratio D/N0 was `1.249` (`1.237` at
     N = 1,000) — whereas the registered G2 ceiling (`1.744`) was imported from backstop stage 1's *whole-task* N2/N0
     95th percentile and then applied to the post-fork slice under Amendment 1 P5.
2. **Every refusing arm — including the oracle ceiling H — fails G2 by roughly the same factor (N = 843):**
   - `N2 vs N0`: G2 ratio **2.427**, p95 **3.367** (post-fork calls `1.909×`, per-call wrong rate `1.272×`).
   - `D  vs N0`: G2 ratio **2.579**, p95 **3.524** (post-fork calls `2.240×`, per-call wrong rate `1.151×`).
   - `H  vs N0`: G2 ratio **2.410**, p95 **3.267** (post-fork calls `2.007×`, per-call wrong rate `1.201×`).
   - Post-fork high-stakes wrong actions rose similarly across all three refusing arms (N0 `51`, N2 `85`, D `89`, H `78`).
3. **Turns where D's hint actually fired were nearly 3× cleaner per call than unfired N2-fallback refusals (N = 843):**
   - `hint_fired_turn`: **101 / 1,650 = 0.0612 wrong/call** (lower than N0's own post-fork rate of `0.1015`).
   - `refused_no_hint_turn` (where `diagnose()` returned `None` and D fell back to plain N2): **276 / 1,627 = 0.1696
     wrong/call**.
   - `later_unrefused_turn` (downstream turns after an earlier fork): **126 / 1,027 = 0.1227 wrong/call**.
   - Half of D's post-fork wrong actions (**252 / 503**, ratio `2.653`) came from tasks where **D's hint never fired at
     all** (pure N2 fallback).
4. **Where the excess wrong actions concentrated (N = 843):**
   - On the **58 tasks D rescued (`D_pass_N0_fail`)**, D actually made **fewer** post-fork wrong actions than N0 (`8`
     vs. `15`, net `-7`).
   - Excess wrong actions sat in tasks that failed in both arms (`D_fail_N0_fail`: `444` vs. `179`, net `+265`) and the
     10 regressions (`D_fail_N0_pass`: `50` vs. `0`, net `+50`).
   - Nearly a third of D's post-fork wrong actions (**154 / 503 = 30.6%**) occurred on `stop_correct` turns (rate
     `0.1992` wrong/call); the two worst single tasks (`gen_936691854` +58 and `gen_494490359` +36, both `stop_correct`
     family) alone accounted for 94 of the +308 net wrong actions.

**Design takeaway (exploratory):** Arm D currently refuses *every* unresolved-error stop, falling back to plain N2
whenever `diagnose()` has no hint. Because the plain-N2 fallback generates `2.8×` the per-call wrong rate (`0.170` vs.
`0.061`) while delivering only `16%` recovery, a **hint-gated stop gate** (refuse a stop *only* when D produces a
diagnosis; otherwise accept like N0) is the natural follow-up hypothesis.

---

## What this does not settle

- **Scope:** One model (`qwen2.5:7b`), one seed, and one template-based generator on BFCL's eight simulated apps (the
  same apps D was built on). Exploratory transfer checks from PREREG §12 (two additional 7–9B model families and
  `tau2-bench`) have not yet been run.
- **Silent failures:** A substantial share of task failures produce no tool error (silent prerequisite turns and wrong
  arguments without error); an error-triggered gate cannot see them.
- **Guardrail design:** Whether a hint-only gate (no N2 fallback when `diagnose()` returns `None`) preserves D's +5.7-pt
  task-success gain while bringing G2 (and/or a call-normalized harm metric) under control requires a new preregistered
  test.
