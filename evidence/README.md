# Evidence

Exploratory analysis behind this project, run 2026-11-16. No model calls; these scripts only read
saved Latch Study 3 run files.

- `scripts/`: the analysis scripts, unchanged from the session they were written in.
- `outputs/`: what each script printed, under the same name.

## To rerun

The scripts use paths relative to the Latch worktree. Run them from there:

    cd C:\Users\krist\orca\workspaces\Latch\G2-GPU-Testing
    python -X utf8 C:\Users\krist\Projects\backstop\evidence\scripts\fail_tax.py

## Inputs

Latch worktree at commit `558f2e0` (branch `study3-agent-gate`). sha256 of the run files used:

- `study3/runs/qwen2.5-7b_A0.jsonl` 603fb84cef0f4e06cd8c1b85e09c1501bff0939f43c0fbc5be7de33432d84ec0
- `study3/runs/qwen2.5-14b_A0.jsonl` faba03e1861c829b8dfe8cd0870c7bf3bcf0bff40cc28b2c741ecf4ff656474d
- `study3/runs/qwen2.5-7b_A2.jsonl` 910066ff24f90db3fe19df03bba20fb842d642565a8a5bb37aae5a435435cc32
- `study3/runs/qwen2.5-14b_A2.jsonl` 0d0ccabc6c57d715069aa6e74332fa0b32b746b0079b6772f3ded3fb75651900

## Caveats

- `fail_tax*.py`, `gate_improve1.py` and `gate_improve5.py` read only the 7b and 14b A0 files.
- `gate_improve2.py`, `gate_improve3.py` and `gate_improve4.py` build a read-only function list from
  every run file present, so their output shifts as more Study 3 runs land. The saved outputs were
  produced with the 3b runs partly complete.
- That read-only list is built from observed behaviour and wrongly includes `trading_login`. Do not
  use it as a rule.
- These tasks were the Study 3 confirmatory set. Anything designed from this analysis cannot be
  tested on them.
