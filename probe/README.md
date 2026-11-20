# Probes P1 and P2 (exploratory)

Built 2026-11-20 at the owner's request, after `evidence/outputs/why_gate.txt` (commit 5d8576a). Nothing
here is registered or confirmatory. The runs use stage 1's confirmatory tasks (450) and the pilot scenarios
(150), which are already spent for confirmatory use. No frozen file changes.

**P2, latent discrimination (arm Q, every task).**
- The loop is the stage 1 N2 loop, using `backstop.core.decide` unchanged.
- At the first stop of a turn with an unresolved error, `PROBE` is asked on a copy of the conversation.
  P(YES) is read from Ollama's token log-probabilities (temperature 0, top 10 alternatives).
- The answer never enters the conversation, so Q is the N2 trajectory plus a measurement.
- Question: does the model know a fixable turn (B) from a stop-correct turn (I)?
- Simulation: a two-step gate that pushes only when P(YES) is above a threshold. Its recovery and its
  wrongly refused stops are read off the same runs.

**P1, diagnosis ceiling (arm H, base tasks).**
- The N2 refusal, plus the names of the turn's ground-truth functions that haven't yet run without error.
- Names only, no arguments.
- H runs right after Q on the same task, so the H vs Q comparison is paired and shares session conditions.
- Question: with the diagnosis given, does recovery jump (the limit is diagnosis), or stay near 0.2–0.3 (the
  limit is execution)?

**Early end.** A run stops once a checked turn fails. No later turn can then be a clean trigger turn, which is
the only kind measured. A miss-set run also stops after its stop-correct turn. So `task_pass` is None on runs
that end early.

**Scope as run.** `--limit 300` means the first 100 tasks of each confirmatory set (base, miss_func,
miss_param). That's 400 runs per model at seed 1.
- The full 600-task scope timed at 26–35 seconds per run in a 9-task smoke test, about 13 GPU hours.
- The cut keeps P1 at 100 base tasks and P2 at 200 miss tasks.
- Designer's call, 2026-11-20.

```
python probe/run.py launch | pause | resume | status
python -m pytest probe -q
```

Code: `probe/loop_p.py`, `probe/run.py`. Runs go to `probe/runs/` (one file per model × arm, seed 1).
