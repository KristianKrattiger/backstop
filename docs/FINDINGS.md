# Official Findings: Deployable Error-and-Schema Diagnosis for Small-Model Stop Gates (`backstop-diagnosis`)

Official synthesis of the registered confirmatory study, post-registration secondary set, post-hoc guardrail
decomposition, cross-family extension, external benchmark smoke gate, and exploratory hint-gated follow-up.
Written 2026-11-24. **Final close-out: no further GPU runs planned.**

Nothing in this document alters the registered confirmatory verdict (`Gain not clean (as in stage 1)`), which was
locked before any test task was generated (`study/PREREG.md`, commit `57c1c4a`; byte-identical at close-out).

---

## How to read the tags and sources

- **Voice:**
  - **FINDING**: read directly from a committed report or run file.
  - **INTERPRETATION**: synthesis or causal reading across findings.
  - **CONJECTURE**: untested design claim or future hypothesis.
- **Evidence type:**
  - **`[C]`**: confirmatory — registered code, `qwen2.5:7b`, N = 843 (`6156dd6` / `cefc268`). Decides the verdict.
  - **`[S]`**: labelled secondary — full N = 1,000 `qwen2.5:7b` set (tasks 1–843 registered + 844–1000 under Deviation 1–2; `e6a378d`).
  - **`[X]`**: exploratory measured — Part 2A cross-family transfer (`ministral-3:8b`, `gemma4:e4b`, N = 250 each), Part 2B `tau2-bench` retail smoke gate (N = 20), and `D_only` hint-gated follow-up. Not registered.
  - **`[H]`**: post-hoc — G2 call-volume and turn-type decomposition written after confirmatory data were seen.

| Short name | File | Commit | Role |
|---|---|---|---|
| `PREREG` | `study/PREREG.md` | `57c1c4a` | Frozen registration (unchanged) |
| `DEV` | `study/DEVIATIONS.md` | `f43db50` | Deviation 1–2 records & hash tables |
| `CONF` | `study/analysis/report.txt` | `cefc268` | Confirmatory analysis (N = 843) |
| `SMOKE843` | `study/analysis/smoke_report_confirmatory.txt` | `cefc268` | Confirmatory refit & branching check |
| `SEC1000` | `study/analysis/report_1000_secondary.txt` | `e6a378d` | Secondary full N = 1,000 report |
| `POSTG2` | `evidence/outputs/posthoc_g2.txt` | `e6a378d` | Post-hoc G2 & audit diagnostics |
| `EXT` | `extension/analysis/report.txt` | `d3a3a58` | Part 2A cross-family summary |
| `MIN` | `extension/analysis/ministral-3-8b_report.txt` | `d3a3a58` | `ministral-3:8b` full report (N = 250) |
| `GEM` | `extension/analysis/gemma4-e4b_report.txt` | `d3a3a58` | `gemma4:e4b` full report (N = 250) |
| `TAU2` | `external/runs/tau2_retail_qwen2.5-7b_report.txt` | `90ac291` | Part 2B `tau2-bench` smoke gate (N = 20) |
| `DQ843` | `extension/analysis/hint_only_qwen_843.txt` | `9c087ef` | Exploratory `D_only` on `qwen2.5:7b` (N = 843) |
| `DQ1000` | `extension/analysis/hint_only_qwen_1000.txt` | `9c087ef` | Exploratory `D_only` on `qwen2.5:7b` (N = 1,000) |
| `DG250` | `extension/analysis/hint_only_gemma4_250.txt` | `9c087ef` | Exploratory `D_only` on `gemma4:e4b` (N = 250) |
| `DM250` | `extension/analysis/hint_only_ministral_250.txt` | `9c087ef` | Exploratory `D_only` on `ministral-3:8b` (N = 250) |
| `RESULTS` | `study/RESULTS.md` | `001258a` | Complete tabular results record |

---

## 0. Executive Summary

**Official registered verdict:** **`Gain not clean (as in stage 1)`** (`CONF` line 1; `qwen2.5:7b`, N = 843). `[FINDING; C]`

**Plain-language headline:** A deployable, artifact-only diagnosis (built strictly from tool error text and tool
schemas, with zero ground truth) **genuinely works on `qwen2.5:7b`**, **is uneven across model families**, and
**failed its registered wrong-action guardrail (`G2`) as originally built** because of its blind fallback to plain
stop refusal. `[INTERPRETATION; C, X, H]`

Four core findings close out the stop-gate line:

1. **The mechanism is real on `qwen2.5:7b` — and lifts whole-task success.** `[FINDING; C]`
   - On class-B refused turns, deployable diagnosis (`D`) lifted recovery from `16.0%` (`N2`) to **`42.1%`**
     (one-sided 95% lower bound `0.375` vs. `0.24` floor; Holm `p = 0.0001`), capturing **`76.5%`** of the oracle
     ceiling's (`H = 50.2%`) gain over `N2` (`CONF` lines 7–8, 30).
   - Whole-task success rose **`+5.7` percentage points** from `33.1%` (`N0`) to **`38.8%`** (`D`; `58` tasks rescued
     vs. `10` lost, Holm `p = 0.0000`; `CONF` line 9), and `+4.3` pp over plain refusal `N2` (`34.5%`, `37` vs. `1`,
     `CONF` line 28).
   - Pushed stop-correct turns stayed safely below the harm ceiling (`G1 = 4.0%`, Wilson upper `0.0576` vs. `0.1390`;
     `CONF` line 10). All results replicate identically on the full N = 1,000 secondary set (`SEC1000`).

2. **Results are explicitly uneven across model families — diagnosis is NOT a universal small-model lift.** `[FINDING; C, X]`
   - Cross-family transfer on fresh test seeds (`N = 250` each) showed **H1 (`D > N2`) failed on both additional
     7–9B families**, for opposite reasons (`EXT`, `MIN`, `GEM`):
     - **`gemma4:e4b`** already self-recovers on a bare refusal (`N2 = 44.7%` recovery, `91%` of oracle `H = 48.9%`;
       `+5.6` to `+6.0` pp task pass with `0` regressions), leaving static schema hints essentially redundant
       (`D = 46.7%`, Holm `p = 0.3635` vs. `N2`).
     - **`ministral-3:8b`** had real oracle headroom (`H = 37.3%` recovery, `27.6%` pass vs. `N2 = 21.8%`, `24.8%`),
       yet failed to convert `D`'s hints into either recovery (`18.5%`, Holm `p = 0.7880`) or task success (`+1.2` pp,
       Holm `p = 0.3750`).
   - Five older 7–9B pulls (`mistral:7b`, `granite3.3:8b`, `granite3.1-dense:8b`, `glm4:9b`, `command-r7b:latest`)
     failed the pre-run tool-calling smoke gate altogether (`RESULTS` lines 244–246).

3. **Why guardrail `G2` failed across every refusing arm and model — the blind `N2` fallback.** `[FINDING; H, X]`
   - Every refusing arm (including oracle `H`) failed the registered post-fork wrong-action ratio ceiling (`1.744`):
     on `qwen2.5:7b`, `N2 = 2.427×`, `D = 2.579×`, `H = 2.410×` (`POSTG2` lines 13–23).
   - Two mechanisms drove this: (a) **call volume** (`D` made `2.240×` as many post-fork calls because `N0` had already
     stopped, while `D`'s whole-task wrong/call rate was the *lowest* of all four arms at `0.1454` vs. `N0`'s `0.1501`),
     and (b) **blind fallback turns** where `diagnose()` had no hint and fell back to plain `N2`.
   - Across **all three model families**, blind no-hint `N2` fallback turns produced a uniform **`17–18%` wrong actions
     per call** (`0.170` qwen, `0.178` ministral, `0.174` gemma4), whereas hint-fired turns were **1.7×–8.7× cleaner**
     (`0.061`, `0.108`, `0.020`; `POSTG2` lines 40–41, `EXT` lines 19–20, 34–35). Half of `qwen`'s post-fork wrong
     actions (`252/503`) came from tasks where `D` never fired a hint at all (`POSTG2` line 34).

4. **Dropping the blind fallback (`D_only`) fixes almost all harm — but remains exploratory and uneven.** `[FINDING; X]`
   - Refusing a stop *only* when `diagnose()` produces a hint (`extension/hint_only.py`, `D_only`) **kept 100% of the
     task-success gain while reducing regressions to zero** on all three models at N = 843 / 250 (`qwen`: `49/0`,
     `38.9%` pass; `gemma4`: `14/0`, `55.2%`; `ministral`: `3/0`, `24.4%`; `DQ843`, `DG250`, `DM250`).
   - On `qwen2.5:7b` (N = 843), `D_only` cut post-fork high-stakes wrong actions *below* `N0` (`10` vs. `11`), cut
     post-fork wrong/call **31% below `N0`** (`0.0580` vs. `0.0838`), and brought the G2 point ratio (`1.484`) below
     the `1.744` ceiling (`DQ843` line 17). It still misses the strict bootstrap 95th-percentile rule (`p95 = 2.111`)
     because agreeing with `N0` on >80% of tasks shrinks the post-fork denominator (`91` wrong actions on `qwen`, `1` on
     `gemma4`).
   - External transfer outside BFCL's eight simulated apps remains **unproven**: the `tau2-bench` retail smoke gate
     failed (`N0 = 1/20 = 5%` vs. zero-tool `floor = 2/20 = 10%`) and was dropped (`TAU2`).

---

## 1. Study Design, Arms, and Integrity

### Background
In the predecessor study (`C:\Users\krist\Projects\backstop`, `docs/WHY.md` at `b7de6a6`), refusing a small model's stop
after an unresolved tool error (`N2`) lifted per-turn recovery only to `~0.14–0.20` and failed to lift whole-task
success cleanly (`guardrail failed — gain not clean`). Exploratory probes split the two models tested: `llama3.1:8b` was
execution-limited, while `qwen2.5:7b` was diagnosis-limited (an oracle hint naming the missing ground-truth function
lifted `qwen`'s recovery from `0.20` to `0.43`). `backstop-diagnosis` tested whether a **deployable** diagnosis — built
only from error text, failed call, visible tool schemas, and conversation, never ground truth — could capture enough of
that recovery to lift whole-task success cleanly (`PREREG` §0).

### Arms and Execution
All arms ran on `qwen2.5:7b` (confirmatory) and `ministral-3:8b`, `gemma4:e4b` (exploratory) via Ollama (`temperature=0.2`,
`seed=1`, `num_ctx=12288`, `MAX_STEPS=20`) using branched prefix-cached execution (`diag/branch.py::SharedChat`) so arms
receive byte-identical model responses until their gate decisions first diverge (`SMOKE843` §11: `0/489` quiet-task
disagreement):

| Arm | Behavior at a stop with an unresolved tool error | Status |
|---|---|---|
| `N0` | Accept stop (baseline) | Confirmatory |
| `N2` | Refuse with `TARGETED` error text (budget 2/turn) | Confirmatory comparator |
| `D` | `N2` + artifact-only hint from `diag/diagnose.py` when one fires; otherwise plain `N2` | Confirmatory intervention |
| `H` | `N2` + oracle remaining ground-truth function names | Exploratory ceiling |
| `D_only` | Refuse *only* when `diag/diagnose.py` returns a hint; otherwise accept (`no_hint`) | Exploratory follow-up |

Format repair (refusing tool calls written as raw text, up to 2/turn) applied identically to all arms.

### Integrity & Deviations (`DEV`, `RESULTS` §Deviations)
- `study/PREREG.md` is byte-identical to registration commit `57c1c4a`.
- **Deviation 1 (`1750514`):** At task 844 (`gen_469295947`), `MathAPI.power(8, 1000000)` returned a >4,300-digit int
  that raised `ValueError` in `json.dumps`. The **843 tasks** completed entirely on registered code were frozen as the
  confirmatory set (`6156dd6`, report `cefc268`); the serialization fix ran tasks 844–1000 as a labelled secondary set.
- **Deviation 2 (`f43db50`):** Handled Ollama's HTTP 500 `token repeat limit reached` as a clean turn termination
  (`repeat_limit`); occurred `0` times on tasks 844–1000 after reload.
- **Dev-pool overlap sensitivity (`POSTG2` §5):** `0` `content_hash` overlaps with `pools/generator_dev.jsonl`, and `3`
  `(question, ground_truth)` text overlaps (differing in `initial_config`). Excluding those 3 tasks (`N = 840`) yields
  identical verdict and virtually identical numbers (`H1 = 0.421`, `H2 = 0.389 vs 0.332`, `G1` holds, `G2 = 2.579`).

---

## 2. Confirmatory Findings (`qwen2.5:7b`) `[C]` & Secondary Full Set `[S]`

| Test / Metric | Registered Confirmatory (`N = 843`, `CONF`) `[C]` | Labelled Secondary (`N = 1,000`, `SEC1000`) `[S]` | Outcome |
|---|---|---|---|
| **Verdict** | `Gain not clean (as in stage 1)` | `Gain not clean (as in stage 1)` | Guardrail overrides H1/H2 |
| **H1 (D vs N2 recovery)** | D `126/299 = 0.421` vs N2 `44/275 = 0.160`; `lb_D = 0.375` (floor `0.24`), Holm `p = 0.0001` | D `149/342 = 0.436` vs N2 `58/315 = 0.184`; `lb_D = 0.392`, Holm `p = 0.0001` | **HOLDS** |
| **H2 (D vs N0 task pass)** | D `327/843 = 0.388` vs N0 `279/843 = 0.331` (`+5.7 pp`, `b=58, c=10`), Holm `p = 0.0000` | D `393/1000 = 0.393` vs N0 `340/1000 = 0.340` (`+5.3 pp`, `b=66, c=13`), Holm `p = 0.0000` | **HOLDS** |
| **G1 (pushed stop-correct)** | D `18/454 = 0.040`, Wilson upper `0.0576` vs `0.1390` (N2 `22/454 = 0.048`) | D `25/547 = 0.046`, Wilson upper `0.0628` vs `0.1390` | **HOLDS** |
| **G2 (post-fork wrong D/N0)** | D `503` vs N0 `195`, ratio `2.579`, p95 `3.524` vs `1.744` | D `563` vs N0 `230`, ratio `2.448`, p95 `3.254` vs `1.744` | **FAILS** |
| **D vs N2 task pass** | `0.388` vs `0.345` (`+4.3 pp`, `b=37, c=1`, raw `p = 0.0000`) | `0.393` vs `0.352` (`+4.1 pp`, `b=42, c=1`, raw `p = 0.0000`) | Secondary |
| **Share of oracle H gain** | `76.5%` (`H = 152/303 = 0.502`, pass `0.407`) | `75.5%` (`H = 180/348 = 0.517`, pass `0.415`) | Secondary |
| **Stopped again (N2 / D / H)** | `57.8%` / `29.8%` / `22.7%` | `56.8%` / `30.6%` / `22.4%` | Secondary |
| **D fire rate / GT precision** | `278/907 = 30.7%` / `192/278 = 69.1%` | `311/1075 = 28.9%` / `219/311 = 70.4%` | Secondary |

- **Transport (P3, `CONF` lines 15–21) `[FINDING; C]`:** Even though the generator over-represents skipped prerequisites
  (`62.5%` of N2 refused class-B turns vs. backstop's `37–45%`), `D` clears the `0.24` floor after post-stratifying down
  to `37%` (`0.384`, `lb = 0.333`) and even on the `other` error class alone (`38/116 = 0.328`, `lb = 0.252`). Transport
  clause: **none**.
- **Where `D` won vs. stayed flat by task family (`CONF` lines 31–38) `[FINDING; C]`:** `D` drove large task-pass lifts
  on `preconditions` (`75/124` vs `N0 = 59/124`, matching oracle `H = 75/124`), `conversion` (`16/56` vs `8/56`,
  doubling `N0`), `navigation` (`22/58` vs `16/58`, beating `H = 19/58`), and `stop_correct` host turns (`138/454` vs
  `128/454`). `D` added zero task-pass lift over `N2` on `id_chains` (`61/96` vs `H = 74/96`) or `read_write` (`13/30`,
  silent prerequisites invisible to an error trigger).

---

## 3. Unevenness Across Model Families `[C, X]`

A central finding of the full project is that **artifact-only diagnosis does not transfer uniformly across small-model
families**. Testing two additional native-tool-calling 7–9B families (`ministral-3:8b` and `gemma4:e4b`) on a fresh,
disjoint 250-task seed block (`extension/pool_ext.jsonl`, `EXT`, `MIN`, `GEM`) produced **three distinct behavioral
regimes**:

| Metric | `qwen2.5:7b` (`CONF`, N=843) `[C]` | `gemma4:e4b` (`GEM`, N=250) `[X]` | `ministral-3:8b` (`MIN`, N=250) `[X]` |
|---|---|---|---|
| **Baseline `N0` task pass** | `33.1%` (`279/843`) | `49.6%` (`124/250`) | `23.2%` (`58/250`) |
| **Plain refusal `N2` recovery / pass** | `16.0%` (`44/275`) / `34.5%` | `44.7%` (`21/47`) / `55.2%` | `21.8%` (`12/55`) / `24.8%` |
| **Diagnosis `D` recovery / pass** | **`42.1%`** (`126/299`) / **`38.8%`** | `46.7%` (`21/45`) / **`55.6%`** | `18.5%` (`10/54`) / `24.4%` |
| **Oracle `H` recovery / pass** | `50.2%` (`152/303`) / `40.7%` | `48.9%` (`23/47`) / `55.2%` | `37.3%` (`19/51`) / `27.6%` |
| **H1 (`D > N2` recovery, Holm p)** | **HOLDS** (`p = 0.0001`) | **FAILS** (`p = 0.3635`) | **FAILS** (`p = 0.7880`) |
| **H2 (`D > N0` task pass, `b/c`, Holm p)** | **HOLDS** (`58/10`, `p = 0.0000`) | **HOLDS** (`15/0`, `p = 0.0001`) | **FAILS** (`4/1`, `p = 0.3750`) |
| **`D` vs `N2` task pass (`b/c`, raw p)** | `+4.3 pp` (`37/1`, `p = 0.0000`) | `+0.4 pp` (`2/1`, `p = 0.5000`) | `-0.4 pp` (`1/2`, `p = 0.8750`) |
| **`D` share of `H`-over-`N2` gain** | `+76.5%` | `+46.7%` (tiny `4.2 pp` gap) | `-21.4%` (worse than `N2`) |
| **G1 pushed stop-correct** | `4.0%` (**HOLDS**) | `0.0%` (**HOLDS**) | `2.9%` (**HOLDS**) |
| **G2 post-fork wrong (`D/N0`, p95)** | `2.579×` (`3.524`, **FAILS**) | `17.000×` (`inf`, **FAILS**) | `4.235×` (`7.778`, **FAILS**) |
| **`D` wrong/call: hint vs. fallback** | `0.0612` vs `0.1696` | `0.0201` vs `0.1739` | `0.1079` vs `0.1780` |

### Why the effect splits into three regimes `[INTERPRETATION; C, X]`

1. **`qwen2.5:7b` — diagnosis-limited middle band (big diagnosis win):**
   - Plain refusal barely moves `qwen` (`N2 = 16.0%` recovery, `+1.4 pp` pass) because it re-quits `57.8%` of the time
     (`CONF` line 40). Naming the missing prerequisite tool from error + schema unlocks the recovery it could not find
     on its own (`D = 42.1%`, `+4.3 pp` over `N2`, `37` wins vs. `1` loss).
2. **`gemma4:e4b` — stronger self-recovering band (stop gate helps, static hints are redundant):**
   - `gemma4:e4b` gets a clean **`+5.6` to `+6.0 pp`** task-success jump over `N0` (`15` rescued, `0` lost under `D`,
     `0%` G1 pushed stops), **but plain refusal `N2` already captures 91% of oracle recovery (`44.7%` vs `H = 48.9%`)
     and `138/250 = 55.2%` pass** (`GEM` lines 7, 28, 30). Once a stop gate prevents premature quitting, `gemma4`
     diagnoses the error itself; `D`'s static hints add only `+2.0 pp` recovery (`p = 0.3635`) and `+1` task (`p = 0.5000`).
3. **`ministral-3:8b` — hint-unresponsive band (diagnosis fails to convert):**
   - Unlike `gemma4`, `ministral-3:8b` had substantial oracle headroom (`H = 37.3%` recovery, `27.6%` pass vs. `N2 = 21.8%`,
     `24.8%`), and `D` fired at a similar rate (`33.2%`) and precision (`61.5%`) as on `qwen` (`MIN` lines 30, 39). Yet
     `D` slightly trailed plain `N2` (`18.5%` recovery, `24.4%` pass; `H2` `4/1`, Holm `p = 0.3750`). Even when pointed
     at a plausible tool with an artifact-based reason, `ministral` did not convert it into passing turns.
4. **Pre-gate floor on older families (`RESULTS` lines 244–246):** Five older 7–9B models (`mistral:7b`,
   `granite3.3:8b`, `granite3.1-dense:8b`, `glm4:9b`, `command-r7b:latest`) failed the native tool-calling smoke gate
   outright (`0/10` to `3/10` turn-0 executed calls), showing that basic tool-calling competence is itself uneven across
   open 7–9B models.

### What *did* replicate uniformly across all three families (3/3) `[FINDING; C, X, H]`
- **`G1` held cleanly on every family:** `4.0%` (`qwen`), `2.9%` (`ministral`), `0.0%` (`gemma4`).
- **`G2` failed on every refusing arm (`N2`, `D`, `H`) on every family.**
- **Blind no-hint `N2` fallback turns were uniformly noisy (`17–18%` wrong/call):** `0.1696` (`qwen`), `0.1780`
  (`ministral`), `0.1739` (`gemma4`), while hint-fired turns were consistently much cleaner (`0.0612`, `0.1079`,
  `0.0201` — **8.7× cleaner** on `gemma4`).

---

## 4. Why Guardrail `G2` Failed (`POSTG2`) `[H]`

Post-hoc decomposition on the confirmatory N = 843 snapshot (`POSTG2` lines 5–61; replicated at N = 1,000) shows why
`D` tripped `G2` (`2.579×`, p95 `3.524` vs. `1.744`):

1. **Mostly call volume, not worse per-step judgment:** After the fork point, `D` executed `4,304` calls vs. `N0`'s
   `1,921` (**`2.240×` volume**; in `56/309` forked tasks `N0` made `0` post-fork calls because it had already stopped).
   Per call, `D` was `0.1169` vs. `N0`'s `0.1015` (`1.151×` post-fork), and across whole tasks `D` actually had the
   **lowest wrong-action rate per call of all four arms** (`0.1454` vs. `N0 = 0.1501`, `N2 = 0.1520`, `H = 0.1486`;
   whole-task ratio `D/N0 = 1.249×`). The registered ceiling (`1.744`) had been imported from backstop stage 1's
   *whole-task* `N2/N0` 95th percentile and applied to the post-fork slice (`POSTG2` lines 6–20; `RESULTS` lines 206–208).
2. **Even the cheating oracle `H` failed `G2` by the same margin:** `N2 = 2.427×` (`p95 = 3.367`), `D = 2.579×`
   (`p95 = 3.524`), `H = 2.410×` (`p95 = 3.267`). Any arm that keeps a model running after `N0` stops trips this raw
   post-fork count ceiling (`POSTG2` lines 13–24).
3. **The blind `N2` fallback was the main internal harm driver:**
   - `hint_fired_turn`: **`101/1,650 = 0.0612` wrong/call** (cleaner than `N0`'s own post-fork rate of `0.1015`).
   - `refused_no_hint_turn` (plain `N2` fallback): **`276/1,627 = 0.1696` wrong/call** (`2.77×` worse).
   - Half of `D`'s post-fork wrong actions (**`252/503`**) came from tasks where **`D`'s hint never fired once**
     (`POSTG2` lines 33–42).
   - On the `58` rescued tasks (`D_pass_N0_fail`), `D` made *fewer* wrong actions than `N0` (`8` vs. `15`, net `-7`);
     excess wrong actions concentrated in mutually failing tasks (`444` vs. `179`, net `+265`), the `10` regressions
     (`50` vs. `0`), and `stop_correct` turns (`154/503 = 30.6%`; `POSTG2` lines 28–31, 38).

---

## 5. Exploratory Follow-Up: Hint-Gated Stop Gate (`D_only`) `[X]`

To test the post-hoc diagnosis directly without modifying any frozen file, `extension/hint_only.py` (`489797e`) ran
`D_only` — refuse an unresolved-error stop **only when `diagnose()` produces a hint**, otherwise accept (`no_hint`) —
reusing read-only prefix caches and executing fresh GPU calls on mixed tasks (`9c087ef`; `DQ843`, `DQ1000`, `DG250`,
`DM250`):

| Model (N) | Arm | Task pass (`vs N0` rescued / lost) | G1 pushed stops | Post-fork wrong (`arm/N0`, p95) | Post-fork wrong/call (`arm` vs `N0`) | High-stakes wrong (`arm` vs `N0`) | Whole-task wrong (`× N0`) |
|---|---|---|---|---|---|---|---|
| `qwen2.5:7b` (843) | `D` | `0.388` (`58 / 10`) | `3.96%` (`18/454`) | `503/195 = 2.579` (`3.524`) | `0.1169` vs `0.1015` | `89` vs `51` | `1.249×` |
| `qwen2.5:7b` (843) | **`D_only`** | **`0.389` (`49 / 0`, `p=0.0000`)** | **`1.10%` (`5/454`)** | **`135/91 = 1.484`** (`2.111`) | **`0.0580` vs `0.0838`** | **`10` vs `11`** | **`1.036×`** |
| `qwen2.5:7b` (1,000) | `D` | `0.393` (`66 / 13`) | `4.57%` (`25/547`) | `563/230 = 2.448` (`3.254`) | `0.1074` vs `0.0981` | `104` vs `64` | `1.237×` |
| `qwen2.5:7b` (1,000) | **`D_only`** | **`0.395` (`56 / 1`, `p=0.0000`)** | **`1.28%` (`7/547`)** | **`155/102 = 1.520`** (`2.120`) | **`0.0582` vs `0.0849`** | **`15` vs `13`** | **`1.038×`** |
| `gemma4:e4b` (250) | `D` | `0.556` (`15 / 0`) | `0.00%` | `17/1 = 17.000` (`inf`) | `0.0514` vs `0.0095` | `0` vs `0` | `1.262×` |
| `gemma4:e4b` (250) | **`D_only`** | **`0.552` (`14 / 0`, `p=0.0001`)** | **`0.00%`** | **`4/1 = 4.000`** (`inf`) | **`0.0157` vs `0.0133`** | **`0` vs `0`** | **`1.049×`** |
| `ministral-3:8b` (250) | `D` | `0.244` (`4 / 1`) | `2.88%` | `72/17 = 4.235` (`7.778`) | `0.1457` vs `0.0726` | `8` vs `3` | `1.529×` |
| `ministral-3:8b` (250) | **`D_only`** | **`0.244` (`3 / 0`, `p=0.2500`)** | **`0.00%`** | **`15/4 = 3.750`** (`13.000`) | **`0.0718` vs `0.0412`** | **`2` vs `2`** | **`1.106×`** |

### What `D_only` demonstrates — and its boundaries `[FINDING + INTERPRETATION; X]`
- **Harm collapsed without losing task success:** Across all three models at N = 843 / 250, `D_only` achieved **zero
  task-level regressions** (`49/0`, `14/0`, `3/0`), slashed `G1` pushed stops (`3.96% → 1.10%` on `qwen`, `2.88% → 0.00%`
  on `ministral`), and cut post-fork wrong actions by **73–79%**. On `qwen2.5:7b` (N = 843), `D_only` actually beat `D`
  by `+1` task (`328` vs. `327`) while making **fewer** post-fork high-stakes wrong actions than `N0` (`10` vs. `11`),
  running **31% cleaner per call than `N0`** (`0.0580` vs. `0.0838`), and pulling the post-fork `G2` point ratio (`1.484`,
  LOTO `[1.407, 1.663]`) below `1.744`.
- **Unevenness persists under `D_only`:** `qwen2.5:7b` gets a large, clean lift over both `N0` (`49/0`, `p = 0.0000`)
  and `N2` (`49/12`, `p = 0.0000`); `gemma4:e4b` matches `N2`'s task pass (`138/250`, `D_only vs N2` `2/2`, `p = 0.6875`)
  with much lower wrong-action overhead (`+3` vs. `+17`); and `ministral-3:8b` remains statistically null (`3/0` vs. `N0`,
  `p = 0.2500`; `2/3` vs. `N2`, `p = 0.8125`).
- **Two strict caveats:** (1) Under the registered `G2` bootstrap 95th-percentile rule, `D_only` still technically misses
  `1.744` (`p95 = 2.111` on `qwen`, `inf` on `gemma4`) because matching `N0` on >80% of tasks shrinks the post-fork
  denominator (`91` on `qwen`, `1` on `gemma4`), widening the ratio bootstrap tail even when net added wrong actions are
  tiny (`+44` across 843 tasks; `+3` across 250); (2) `D_only` was evaluated on the same test sets (`pools/test.jsonl`,
  `extension/pool_ext.jsonl[:250]`), so it is exploratory rather than prospective out-of-sample confirmation.

---

## 6. External Benchmark Boundary (`tau2-bench` Retail — Dropped) `[X]`

Per Spec §5.6 and `docs/external_recon.md`, we ran a 20-task retail smoke gate on MIT-licensed `sierra-research/tau2-bench`
using local `qwen2.5:7b` for both agent and user simulator (`TAU2`, commit `90ac291`):

- **`floor`** (zero-tool canned refusal): **`2/20 = 0.100`** (`5.8 min`; tasks 10 and 12 passed with unchanged DB; 5 tasks
  hit OpenAI `AuthenticationError` in `tau2-bench`'s default NL-assertion evaluator).
- **`N0`** (`qwen2.5:7b` unmodified): **`1/20 = 0.050`** (`26.5 min`; `125` tool calls, `84` errors [`67.2%`], `0`
  DB-modifying tasks passed, `11` `max_steps`, `3` `too_many_errors`).

Because `N0` (`0.050`) failed to beat the zero-tool `floor` (`0.100`) and local-only scoring is incomplete without an
OpenAI API key for NL assertions, the external `tau2-bench` transfer check was **dropped** rather than measuring gate
variants over simulator noise. External transfer outside BFCL's eight simulated apps remains **unproven**.

---

## 7. Summary of What Is Settled, What Is Not, and Practical Takeaways

| Claim | Status | Basis |
|---|---|---|
| Artifact-only diagnosis (`D`) lifts recovery (`42.1%` vs `16.0%`) and whole-task success (`+5.7 pp`, `58/10`) on `qwen2.5:7b` without harming stop-correct turns (`G1`) | **Supported `[C, S]`** | `CONF`, `SEC1000` (N = 843 & 1,000) |
| Arm `D` as registered (with blind `N2` fallback) produces a clean gain under guardrail `G2` | **Refuted `[C]`** | `CONF` (`G2 = 2.579×`, p95 `3.524` > `1.744`) |
| Diagnosis over plain refusal (`D > N2`) generalizes uniformly across 7–9B model families | **Refuted / Uneven `[C, X]`** | `EXT`, `MIN`, `GEM` (fails on both `gemma4:e4b` and `ministral-3:8b`, for opposite reasons) |
| Blind no-hint `N2` fallback is the primary source of excess per-call wrong actions across families (`~17–18%`/call vs `2–11%` hint-fired) | **Supported (exploratory/post-hoc) `[H, X]`** | `POSTG2`, `EXT` (replicated 3/3 families) |
| Hint-only gating (`D_only`) preserves task-pass gains while eliminating regressions (`49/0`, `14/0`, `3/0`) and slashing harm by 70–80% | **Suggestive (in-sample exploratory) `[X]`** | `DQ843`, `DQ1000`, `DG250`, `DM250`; needs prospective unseen-seed preregistration |
| Transfer to non-BFCL agent benchmarks or silent-error failures | **Unproven `[X]`** | `TAU2` dropped below floor; error-triggered gates cannot see silent failures |

### Practical closing lessons `[INTERPRETATION]`
1. **Never fall back blindly to generic stop refusal.** If a runtime stop gate cannot diagnose a concrete next action
   from artifacts, accepting the stop (`D_only`) strictly dominates blind `N2` refusal across every model tested.
2. **Expect static artifact diagnosis to be model-band-specific — and temporary as base models improve.** It pays off
   strongly for diagnosis-limited models (`qwen2.5:7b`), adds little over a plain retry for stronger self-recovering
   models (`gemma4:e4b`), and fails to convert on hint-unresponsive models (`ministral-3:8b`).
3. **If this line is ever reopened,** the only justified next experiment is a preregistered, out-of-sample test of
   `D_only` on unseen seeds (`extension/pool_ext.jsonl` tasks 251–500 or a new benchmark where `N0` clears floor) paired
   with a call-normalized or risk-weighted harm guardrail alongside raw wrong-action counts.
