# Exploratory Extension (PREREG §12 / Task 12)

Everything in `extension/` and `external/` is **EXPLORATORY** (not registered, never alters the confirmatory
verdict in `study/RESULTS.md`).

## Part 2A: Two new 7–9B model families on fresh test seeds

- **Model selection (`extension/smoke/model_smoke_report.txt`):**
  - Candidates tested in pre-specified order on the first 10 tasks of `pools/generator_dev.jsonl` (arm N0, seed 1)
    under `backstop/study/smoke.py` rules (`>= 8/10` turn-0 executed calls, `<= 10%` text lookalike stops, retries
    matching `study/runlib.py`):
    - Failed (older pulls, reproducing backstop 2026-11-17): `mistral:7b` (0/10), `granite3.3:8b` (3/10, 78.7%
      lookalikes), `granite3.1-dense:8b` (0/10, 84.9% lookalikes), `glm4:9b` (0/10), `command-r7b:latest` (0/10).
    - **Selected (first 2 distinct passing families, Spec §5.6 order):**
      1. **`ministral-3:8b`** (Mistral family): 9/10 turn-0 executed calls, 0/28 lookalikes (0.000), N0 pass 2/10.
      2. **`gemma4:e4b`** (Gemma family): 8/10 turn-0 executed calls, 0/28 lookalikes (0.000), N0 pass 5/10.
- **Pool:** `extension/pool_ext.jsonl` — fresh test seed block drawn from the `"extension: seed block"` commit sha
  (distinct from both `pools/generator_dev.jsonl` and `pools/test.jsonl`).
- **Run:** `python -X utf8 extension/run_ext.py run --pool extension/pool_ext.jsonl --models ministral-3:8b,gemma4:e4b --arms N0,N2,D,H --seeds 1 --limit 250`
  (includes `N0` beside `N2, D, H` so `study/analyze.py` can evaluate H1, H2, G1, G2, transport, and D vs. H directly;
  under branched execution `N0` adds minimal overhead because it shares prefix cache and stops at the first refusal).

## Part 2B: External benchmark (`tau2-bench`, owner decision 2026-11-21)

- Installed in isolated workspace venv `../.t2` from a fresh `-c core.autocrlf=false` clone (`external/tau2-bench`,
  gitignored). Runs sequentially after Part 2A finishes on the GPU.
