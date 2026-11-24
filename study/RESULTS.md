# RESULTS: backstop-diagnosis

> **Official narrative synthesis:** See [`docs/FINDINGS.md`](../docs/FINDINGS.md) for the complete tagged close-out
> report (including the cross-family unevenness analysis and `D_only` follow-up).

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

## Exploratory extension (PREREG §12 / Task 12 — NOT registered)

All runs in `extension/` and `external/` are **exploratory** (run under `code_table = deviation 2` with non-frozen
exploratory wrappers) and never alter the confirmatory verdict above.

### Part 2A: Two new 7–9B model families on fresh test seeds (`extension/analysis/report.txt`)

- **Model selection (`extension/smoke/model_smoke_report.txt`):** Five older pulled 7–9B models (`mistral:7b`,
  `granite3.3:8b`, `granite3.1-dense:8b`, `glm4:9b`, `command-r7b:latest`) failed the tool-calling smoke gate
  (reproducing backstop 2026-11-17). Next-gen native tool-calling pulls in Spec §5.6 order passed:
  **`ministral-3:8b`** (Mistral; `9/10` turn-0 executed, `0%` lookalikes) and **`gemma4:e4b`** (Gemma; `8/10` turn-0
  executed, `0%` lookalikes).
- **Pool and runs (`a3c3b5e`, analyses `d3a3a58`):** Fresh 500-task pool `extension/pool_ext.jsonl` (seed block
  `37ac9cb`, disjoint from both `pools/generator_dev.jsonl` and `pools/test.jsonl`), first `N = 250` tasks × 4 arms
  (`N0, N2, D, H`), seed 1 (`3.40 GPU h` for `ministral-3:8b`, `3.37 GPU h` for `gemma4:e4b`). Full `study/analyze.py`
  outputs: `extension/analysis/ministral-3-8b_report.txt`, `extension/analysis/gemma4-e4b_report.txt`.

| Metric | `qwen2.5:7b` (confirmatory, N=843) | `ministral-3:8b` (exploratory, N=250) | `gemma4:e4b` (exploratory, N=250) |
|---|---|---|---|
| **Verdict** | `Gain not clean (as in stage 1)` | `Gain not clean (as in stage 1)` | `Gain not clean (as in stage 1)` |
| **H1 recovery D vs N2** | `126/299 = 0.421` vs `44/275 = 0.160` (`lb 0.375`, Holm `p=0.0001`, **HOLDS**) | `10/54 = 0.185` vs `12/55 = 0.218` (`lb 0.104`, Holm `p=0.7880`, **fails**) | `21/45 = 0.467` vs `21/47 = 0.447` (`lb 0.341`, Holm `p=0.3635`, **fails**) |
| **Oracle H recovery** | `152/303 = 0.502` (D share `0.765`) | `19/51 = 0.373` (D share `-0.214`) | `23/47 = 0.489` (D share `0.467`) |
| **H2 task pass D vs N0** | `327/843 = 0.388` vs `279/843 = 0.331` (`b=58, c=10`, Holm `p=0.0000`, **HOLDS**) | `61/250 = 0.244` vs `58/250 = 0.232` (`b=4, c=1`, Holm `p=0.3750`, **fails**) | `139/250 = 0.556` vs `124/250 = 0.496` (`b=15, c=0`, Holm `p=0.0001`, **HOLDS**) |
| **N2 / H task pass** | `0.345` / `0.407` (`D vs N2 p=0.0000`) | `0.248` / `0.276` (`D vs N2 p=0.8750`) | `0.552` / `0.552` (`D vs N2 p=0.5000`) |
| **G1 pushed stops** | `18/454 = 0.040` (upper `0.0576`, **HOLDS**) | `4/139 = 0.029` (upper `0.0626`, **HOLDS**) | `0/139 = 0.000` (upper `0.0191`, **HOLDS**) |
| **G2 post-fork wrong D/N0** | `503/195 = 2.579` (p95 `3.524`, **fails**) | `72/17 = 4.235` (p95 `7.778`, **fails**) | `17/1 = 17.000` (p95 `inf`, **fails**) |
| **D fire / precision** | `278/907 = 0.307` / `192/278 = 0.691` | `65/196 = 0.332` / `40/65 = 0.615` | `50/101 = 0.495` / `22/50 = 0.440` |
| **D wrong/call: hint vs fallback** | `0.0612` vs `0.1696` | `0.1079` (`15/139`) vs `0.1780` (`42/236`) | `0.0201` (`3/149`) vs `0.1739` (`12/69`) |

- **Diagnosis over plain refusal (`D > N2`, H1) did not generalize** to either additional model family, for two
  distinct reasons:
  - `gemma4:e4b` gained **+6.0 pp** in task success over `N0` (`b = 15, c = 0`, Holm `p = 0.0001`), but plain refusal
    `N2` alone already achieved `0.447` recovery (91% of oracle `H = 0.489`) and `0.552` task pass — leaving virtually
    no headroom for `D`'s schema hint (`0.467` recovery, `0.556` pass).
  - `ministral-3:8b` had real oracle headroom (`H = 0.373` recovery, `0.276` pass vs. `N2 = 0.218`, `0.248`), yet
    `D`'s hints did not beat plain `N2` (`0.185` recovery, `0.244` pass).
- **What replicated 3/3 across all families:** G1 held cleanly on all three (`0.040`, `0.029`, `0.000`); G2 failed on
  every refusing arm (N2, D, H) on all three; and across all three families, D's **no-hint N2 fallback turns** had a
  nearly identical wrong-call rate (`0.170`, `0.178`, `0.174`), whereas **hint-fired turns** were substantially cleaner
  (`0.061`, `0.108`, `0.020` — 8.7× cleaner on `gemma4:e4b`).

### Part 2B: External benchmark smoke gate (`tau2-bench` retail — FAILED, DROPPED)

- Adapter built and unit-tested (`external/tau2_adapter.py`, `external/tests/test_tau2_adapter.py`, commit `a38b07b`)
  against MIT-licensed `sierra-research/tau2-bench` installed in an isolated venv (`../.t2`).
- **Smoke gate (`external/runs/tau2_retail_qwen2.5-7b_report.txt`, commit `90ac291`):** first 20 `retail` tasks,
  `qwen2.5:7b` agent + `qwen2.5:7b` user simulator, seed 1:
  - **`floor`** (zero-tool canned refusal): **`2/20 = 0.100`** (`5.8 min`; tasks `10` and `12` passed because expected
    DB state is unchanged; 5 tasks errored in `tau2-bench`'s default NL-assertion evaluator with OpenAI
    `AuthenticationError` because it requires an OpenAI API key).
  - **`N0`** (`qwen2.5:7b` unmodified): **`1/20 = 0.050`** (`26.5 min`; only unchanged-DB task `12` passed; `125` tool
    calls with `84` errors [67.2%], `59` trigger stops, `11` `max_steps`, `3` `too_many_errors`, `2` NL-judge auth
    errors, `1` empty-message error; **0** tasks requiring DB changes passed).
- **Decision (per Spec §5.6 & `docs/external_recon.md`):** `N0` did not beat the zero-tool `floor` (`0.050 <= 0.100`),
  and local-only evaluation is further limited by `tau2-bench`'s OpenAI-backed NL-assertion judge. The external
  `tau2-bench` run is **dropped** and reported here without running `N2`/`D`.

### Exploratory Follow-up: Hint-Gated Stop Gate (`D_only`, `extension/hint_only.py`, NOT registered)

Directly testing the post-hoc hypothesis above: refuse an unresolved-error stop **only when `diagnose()` produces a
hint**, and accept the stop (`reason="no_hint"`) otherwise — eliminating the noisy plain-N2 fallback (`extension/hint_only.py`,
`489797e`, runs & reports committed in `extension/hint_only_runs/` and `extension/analysis/hint_only_*.txt`). Reused
read-only prefix caches from `study/runs/` and `extension/runs/`; only mixed tasks (53 on `qwen2.5:7b` N=1,000, 10 on
`gemma4:e4b`, 9 on `ministral-3:8b`) executed fresh GPU calls.

| Model (N) | Arm | Task pass (`vs N0` `b/c`) | G1 pushed stops | Post-fork wrong (`D/N0`, p95) | Post-fork wrong/call (`arm` vs `N0`) | Post-fork high-stakes (`arm` vs `N0`) | Whole-task wrong (`x N0`) |
|---|---|---|---|---|---|---|---|
| `qwen2.5:7b` (843) | `D` | `0.388` (`58 / 10`) | `0.0396` (`18/454`) | `503/195 = 2.579` (p95 `3.524`) | `0.1169` vs `0.1015` | `89` vs `51` | `1,544` (`1.249×`) |
| `qwen2.5:7b` (843) | **`D_only`** | **`0.389` (`49 / 0`, `p=0.0000`)** | **`0.0110` (`5/454`)** | **`135/91 = 1.484`** (p95 `2.111`) | **`0.0580` vs `0.0838`** | **`10` vs `11`** | **`1,280` (`1.036×`)** |
| `qwen2.5:7b` (1,000) | `D` | `0.393` (`66 / 13`) | `0.0457` (`25/547`) | `563/230 = 2.448` (p95 `3.254`) | `0.1074` vs `0.0981` | `104` vs `64` | `1,740` (`1.237×`) |
| `qwen2.5:7b` (1,000) | **`D_only`** | **`0.395` (`56 / 1`, `p=0.0000`)** | **`0.0128` (`7/547`)** | **`155/102 = 1.520`** (p95 `2.120`) | **`0.0582` vs `0.0849`** | **`15` vs `13`** | **`1,460` (`1.038×`)** |
| `gemma4:e4b` (250) | `D` | `0.556` (`15 / 0`) | `0.0000` (`0/139`) | `17/1 = 17.000` (p95 `inf`) | `0.0514` vs `0.0095` | `0` vs `0` | `77` (`1.262×`) |
| `gemma4:e4b` (250) | **`D_only`** | **`0.552` (`14 / 0`, `p=0.0001`)** | **`0.0000` (`0/139`)** | **`4/1 = 4.000`** (p95 `inf`) | **`0.0157` vs `0.0133`** | **`0` vs `0`** | **`64` (`1.049×`)** |
| `ministral-3:8b` (250) | `D` | `0.244` (`4 / 1`) | `0.0288` (`4/139`) | `72/17 = 4.235` (p95 `7.778`) | `0.1457` vs `0.0726` | `8` vs `3` | `159` (`1.529×`) |
| `ministral-3:8b` (250) | **`D_only`** | **`0.244` (`3 / 0`, `p=0.2500`)** | **`0.0000` (`0/139`)** | **`15/4 = 3.750`** (p95 `13.000`) | **`0.0718` vs `0.0412`** | **`2` vs `2`** | **`115` (`1.106×`)** |

- **Eliminating the blind N2 fallback eliminated regressions and collapsed harm without losing any gain:**
  - On `qwen2.5:7b` (N=843), `D_only` **matched and slightly exceeded `D`'s task pass** (`328/843 = 0.389` vs.
    `327/843 = 0.388`) while cutting regressions from **10 down to 0** (`b = 49, c = 0`; at N=1,000, `56` rescued vs. `1`
    lost), slashing G1 pushed stops **3.6×** (`0.0396 → 0.0110`), dropping post-fork high-stakes wrong actions **below
    N0** (`10` vs. `11`, down from `89` vs. `51`), cutting post-fork wrong/call **31% below N0** (`0.0580` vs.
    `0.0838`), and pulling the post-fork G2 **point ratio** below the `1.744` ceiling (`1.484`, LOTO `[1.407, 1.663]`;
    whole-task wrong actions `1.036×` N0).
  - Under the strict registered `G2` bootstrap 95th-percentile rule, `D_only` still technically misses `1.744`
    (`p95 = 2.111` at N=843; `2.120` at N=1,000; `inf` on `gemma4:e4b` at `4/1`) solely because agreeing with `N0` on
    >80% of tasks shrinks the post-fork denominator (`N0` makes only `91` wrong actions on `qwen` and `1` on `gemma4`),
    widening the ratio bootstrap tail even when net added wrong actions are tiny (`+44` across 843 tasks on `qwen`,
    `+3` across 250 tasks on `gemma4`, McNemar any-wrong `p = 0.250` on `gemma4`).
  - Note: `D_only` is exploratory and evaluated on the same test sets (`pools/test.jsonl`, `extension/pool_ext.jsonl[:250]`);
    a prospective out-of-sample check on unseen tasks is needed before making confirmatory claims.

---

## INTERPRETATION (exploratory discussion, not registered)

1. **The confirmatory answer is genuinely mixed, not a simple pass or kill:** On the registered model (`qwen2.5:7b`),
   deployable artifact-only diagnosis unequivocally works as a mechanism (`0.421` vs. `0.160`, capturing `76.5%` of
   oracle headroom) and translates into real whole-task wins (`+5.7 pp`, `58` rescued vs. `10` lost) without harming
   stop-correct turns (`G1` holds). It fails the registered verdict *solely* on `G2` (`2.58×` post-fork wrong actions),
   which fails on every refusing arm including the oracle (`H = 2.41×`).
2. **Cross-family generalization shows the intervention splits by model capability:** A static error+schema hint only
   adds value in the middle band where a model (a) cannot self-recover from a bare refusal (`qwen2.5:7b`: `N2 = 0.160`)
   yet (b) can execute the hinted call once named (`D = 0.421`). Stronger models (`gemma4:e4b`) already self-recover
   on plain refusal (`N2 = 0.447`, `+5.6 pp` pass, `0` regressions), making the stop gate itself useful and the static
   hint redundant; weaker/less hint-responsive models (`ministral-3:8b`) fail to convert D's hints into recovery even
   when oracle `H` helps.
3. **One consistent engineering lesson across all three families:** Falling back to blind `N2` refusal when `diagnose()`
   has no hint is strictly the worst part of arm `D` (`~17–18%` wrong calls/call across all three models vs. `2–11%`
   when a hint fires). Any follow-up study should test a **hint-only gate** (refuse only when a diagnosis fires, never
   blindly) paired with a call-normalized or risk-weighted harm guardrail alongside total wrong actions.

---

## What this does not settle

- **External-benchmark transfer:** Because `qwen2.5:7b` fell below the zero-tool floor on `tau2-bench` retail
  (`0.050` vs. `0.100`), all positive evidence remains scoped to BFCL's eight simulated apps and our template
  generator (and `ToolSandbox` was not installed/tested on Windows).
- **Silent failures:** A substantial share of task failures produce no tool error (silent prerequisite turns and wrong
  arguments without error); an error-triggered gate cannot see them.
- **Hint-only gate & guardrail design:** Whether refusing *only* when `diagnose()` produces a hint (eliminating the
  `~17–18%` wrong/call plain-N2 fallback) preserves `qwen2.5:7b`'s task-success gain while clearing G2 requires a new
  preregistered study.
