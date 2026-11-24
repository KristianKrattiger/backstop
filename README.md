# backstop-diagnosis

Preregistered test of whether a deployable diagnosis (built from tool errors and schemas only, never ground truth)
lifts small-model recovery after a refused stop. Follow-on to `C:\Users\krist\Projects\backstop`.

## Status & Verdict

- **Confirmatory verdict (N = 843, `qwen2.5:7b`, registered code `57c1c4a`):** **`Gain not clean (as in stage 1)`**
  ([study/RESULTS.md](study/RESULTS.md), [study/analysis/report.txt](study/analysis/report.txt)).
  - **H1 HOLDS:** recovery `r_D = 126/299 = 0.421` vs. `r_N2 = 44/275 = 0.160` (`lb_D = 0.375`, Holm `p = 0.0001`).
  - **H2 HOLDS:** task success `D = 327/843 = 0.388` vs. `N0 = 279/843 = 0.331` (`b = 58, c = 10`, Holm `p = 0.0000`).
  - **G1 HOLDS:** pushed stop-correct turns `18/454 = 0.040` (Wilson upper `0.0576` vs. `0.1390`).
  - **G2 FAILS:** post-fork wrong actions `503` vs. `195` (ratio `2.579`, p95 `3.524` vs. `1.744`).
- **Labelled secondary (N = 1,000, Deviation 1–2):** matches confirmatory across every metric
  ([study/analysis/report_1000_secondary.txt](study/analysis/report_1000_secondary.txt),
  [study/DEVIATIONS.md](study/DEVIATIONS.md)).
- **Exploratory extension (Task 12, NOT registered):**
  - Two additional 7–9B families on fresh seeds (`N = 250` each, [extension/analysis/report.txt](extension/analysis/report.txt)):
    H1 (`D > N2`) did not generalize (`ministral-3:8b`: `0.185` vs `0.218`, H2 fail; `gemma4:e4b`: `0.467` vs `0.447`,
    though plain refusal alone gave `+5.6 to +6.0 pp` task pass `b = 15, c = 0`). G1 held 3/3, G2 failed 3/3, and
    no-hint N2 fallback turns drove `~17–18%` wrong calls/call on all three models.
  - External benchmark (`tau2-bench` retail, 20-task smoke gate,
    [external/runs/tau2_retail_qwen2.5-7b_report.txt](external/runs/tau2_retail_qwen2.5-7b_report.txt)): **dropped**
    (`N0 = 1/20 = 0.050` did not beat zero-tool `floor = 2/20 = 0.100`).

## Key files

- Design spec: `docs/superpowers/specs/2026-11-21-diagnosis-test-design.md`
- Preregistration (frozen at `57c1c4a`): `study/PREREG.md` and `study/REGISTRATION.md`
- Post-registration deviations & hashes: `study/DEVIATIONS.md` (`python -X utf8 study/hashes.py --check`)
- Full results & interpretation: `study/RESULTS.md`
- Planning & decision log: `docs/PLANNING.md`
