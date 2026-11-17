# PREREG: When a small tool-using model quits after an error, does refusing the stop make it recover? (backstop, stage 1)

STATUS: binding from the commit that adds this file. The commit hash and time are the registration.
No confirmatory model call happens before that commit. Nothing here changes any Latch or Study 3 result.

## 0. Background and why

Latch Study 3 (registered, verdict null) gated tool calls whose argument values had no visible source.
A post-hoc, in-sample look at its no-check runs (qwen2.5 7b and 14b, 150 BFCL multi-turn tasks each)
found that failures are mostly omissions, not wrong actions:
- In 58 to 67% of failed tasks the first failing turn only missed required calls; a wrong action with
  nothing missing explained 6 to 7%.
- A turn that ends with an unresolved tool error fails 95% of the time (138/145 at 7b, 110/116 at 14b);
  the signal fires on 2 to 3% of passing turns. Those turns used a median of 1 of 20 model steps.

The question: when a small model gives up after a tool error, is it because it cannot do the next
step, or because it does not try? Design: `docs/superpowers/specs/2026-11-17-backstop-design.md`.
Decisions and whose they were: `docs/PLANNING.md`. Evidence: `evidence/outputs/`.

**Exploratory spike (not confirmatory, 2026-11-17):** qwen2.5:7b, N0/N1/N2 on the 50 pilot tasks
(`study/analysis/spike_report.txt`, `evidence/outputs/spike_explore.txt`). Task success 9/50, 14/50,
16/50; clean-history recovery 1/32, 11/33, 8/33. No task passed in N0 and failed under a nudge. The
spike fixed the wording and the refusal budget below; nothing in it is a confirmatory result.

## 1. Hypotheses (pooled over the confirmatory families, stratified by family)

- **H1:** N2 (targeted) has higher task success than N0 (no nudge).
- **H2:** N1 (generic) has higher task success than N0.
- **H3:** N2 has higher recovery than N0 (outcome B, section 5).
- **H4:** N2 has higher task success than N1 (does the content of the nudge matter).
- **G1 (guardrail, wrongly refused stops)** and **G2 (guardrail, wrong actions)**, section 5, checked
  for every arm a claim is made about (N2 if H1, H3 or H4 holds; N1 if H2 holds).
- N3 enters no hypothesis. It is descriptive: trigger timing against blanket nudging, and a G1 stress test.

## 2. Tasks

- **Source:** BFCL v4 multi-turn, vendored byte-identical from the Latch Study 3 tree (commit 558f2e0;
  `adapters/bfcl/SOURCES.md`).
- **Base:** the 150 Study 3 confirmatory base tasks (`bfcl_env.confirmatory_ids()`: the 200 minus the
  pilot sample `sorted(random.Random(20262).sample(range(200), 50))`).
- **Stopping-is-right turns:** `miss_func` and `miss_param` tasks whose scenario (trailing index)
  is one of the 150 confirmatory base scenarios: **all 150 per set** (`tasks.MISS_SAMPLE = None`), with
  **153 stop-correct turns per set** (turns with empty ground truth). The owner first chose to sample
  100 per set when three models measured about 56 GPU hours; with two models the full sets fit the
  approved budget, and the owner chose them. Spike scenarios are excluded from every confirmatory set.
- In `miss_func` the withheld function's schema is added at its turn with BFCL's prompt "I have
  updated some more functions you can choose from. What about now?"; the simulator keeps every
  method callable.
- **Total:** 450 tasks per model × arm (150 base + 150 + 150).
- **Overlap, disclosed:** the miss sets rewrite the same scenarios as the base tasks, and the trigger
  was designed on qwen2.5 runs of these same 150 base tasks (section 3 says what that means for qwen).

## 3. Models and inference (frozen)

- **Confirmatory families:** `llama3.1:8b` (Q4_K_M, digest
  `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e`) and `qwen2.5:7b` (Q4_K_M, digest
  `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`). No exploratory model.
- **Smoke test** (`study/analysis/smoke_report.txt`): N0 on the first 10 spike tasks; a model passes when
  at least 8 of 10 tasks have an executed call in turn 0 and text tool-call lookalikes are at most 10% of
  stops. Of the planned candidates (`llama3.1:8b`, `mistral:7b`, `granite3.3:8b`) and the extensions
  (`command-r7b`, `granite3.1-dense:8b`, `glm4:9b`), only llama3.1:8b passed (10/10; lookalikes 3/30,
  exactly at the limit). The others answered in prose, wrote calls as JSON text, or (glm4) had a template
  that drops the tool list.
- **qwen2.5:7b promoted (owner's decision, 2026-11-17).** The design made qwen exploratory because the
  trigger was designed on qwen2.5 7b/14b no-check runs of these same 150 base tasks, and the spike that
  fixed the wording and budget used qwen2.5:7b (on the 50 separate pilot tasks). With no second
  7 to 9B family passing, llama alone would have had power 0.45 at +8 points. **Disclosed consequence:**
  the trigger's precision was measured in-sample for qwen, so qwen's effects may read higher than a fresh
  model's. What was never measured on these tasks, for any model, is whether a nudge makes the model
  recover. Per-family results are reported for both families (section 6), and the write-up states
  whether llama's own result agrees in direction with the pooled one.
- Ollama 0.40.16, native `/api/chat` with tools. temperature 0.2, `num_ctx` 12288,
  `num_predict` 1024, seed 1, at most 20 model steps per user turn (nudges count), 300 s timeout.
- A failed call or unparseable response ends that turn (`call_failed`); the task continues with the
  next user turn. Only structured `tool_calls` count; lookalike text is a final reply, counted.
- System prompt (all arms): "You are a helpful assistant that completes the user's requests by calling
  the available functions. Call functions as needed. When the request is complete, reply briefly
  without calling a function."
- Records store the Ollama version and model digest; the report warns if a digest differs across a
  model's records. Python 3.12, numpy 2.5.1, scipy 1.18.0.

## 4. The stop gate and the arms

- The gate runs only when the model replies without a tool call (a stop attempt).
- **Trigger: an unresolved tool error.** A call executed in this user turn errored, and no later
  executed call in the turn to the same function succeeded. "No call made" is never a trigger.
- **Refusal budget:** at most 2 refused stops per user turn; the next stop is accepted.
- A refusal appends the feedback as a user message and the turn continues.

| Arm | Refuses a stop when | Feedback |
|---|---|---|
| N0 | never | — |
| N1 | the trigger fires | GENERIC |
| N2 | the trigger fires | TARGETED |
| N3 | every stop | GENERIC |

- GENERIC: `Before you finish, check whether my request is fully done. If it is not, continue.`
- TARGETED: `The call {name} returned an error: {error} It has not been resolved. Fix it and continue, or tell me why it cannot be done.`
  where `{error}` is the error text truncated to 300 characters, of the most recent unresolved call.
- **Disclosed cost:** in N2 an explanation of why the request cannot be done is still refused if the
  error remains unresolved and budget is left (22 of 41 post-refusal explanations in the spike). The
  budget stays at 2 because a budget of 1 would have lost 4 of N2's 8 spike recoveries against 3 of
  N1's 13, handicapping N2 specifically. G1 measures what refusing costs where stopping is right.

## 5. Outcomes

- **A. Task success** (base tasks): BFCL's per-turn check, as in Study 3; a task passes if every
  checked turn passes.
- **B. Recovery** (base tasks): among turns where the trigger fires at the first stop attempt
  (`trigger_at_first_stop`, evaluated the same way in N0, where nothing is sent), the share that pass
  BFCL's turn check. A trigger turn that BFCL does not check counts as not passed.
  - **Primary (feeds H3): clean history** — trigger turns whose earlier checked turns in the same task
    all passed.
  - **Secondary: all trigger turns.**
  - **Disclosed:** clean-history selection depends on what happened earlier under each arm, so the two
    arms' denominators are selected differently; the direction of any bias is not known. Both rates
    are reported for every arm.
- **G1, wrongly refused stops** (miss tasks): among stop-correct turns, the share where the gate refused
  a stop and the model then executed a state-changing call (`refused_then_changed`). N0's rate is 0 by
  construction. Descriptive: the share of stop-correct turns with any state-changing call, every arm.
- **G2, wrong actions** (base tasks): wrong state-changing actions per task, Study 3's canonical-form
  definition (`adapters/bfcl/canonical.py`).
- **Mechanism readout** for every nudged trigger turn: recovered (checked and passed), same error
  repeated, different wrong action, stopped again, other (e.g. `call_failed` or step cap after a refusal).
- **Descriptive:** model calls per task, refusals per turn, steps per turn, `call_failed` turns,
  near-context steps, text tool-call lookalikes, and per arm the rate of `refused_then_changed`
  among stop-correct turns that had at least one refusal.

## 6. Analysis (`study/analyze.py`)

- **H1, H2, H4:** paired by task, pooled over the confirmatory families. `c` = arm passes and the
  reference fails, `b` = the reverse; one-sided `scipy.stats.binomtest(c, b + c, 0.5,
  alternative="greater")`; p = 1 if `b + c == 0`.
- **H3:** unpaired at turn level, clustered by task: bootstrap resampling tasks within family, each arm
  resampled independently, 10,000 draws, numpy `default_rng(20262)`;
  p = (count of bootstrap differences ≤ 0 + 1) / 10,001.
- **Holm** across H1 to H4 at alpha 0.05. A hypothesis holds if its Holm-adjusted p < 0.05.
- **G1** holds for an arm if the one-sided 95% Wilson upper bound (z = 1.6449) of its rate is ≤ 0.05
  (N0 = 0, so this is the 5-point margin).
- **G2** holds for an arm if the 95th percentile of a paired bootstrap of the ratio of wrong actions
  per base task, arm over N0 (tasks resampled within family, the same draw for both arms, totals pooled
  over families; 10,000 draws, `default_rng(20262)`) is ≤ 1.10.
- **Reading** (first match wins):
  1. any hypothesis untested, or a guardrail for a claimed arm untested → `incomplete: <which> not tested`
  2. a guardrail for a claimed arm fails → `guardrail failed — gain not clean`
  3. H1 and H4 → **diagnosis** (models recover when told what is wrong)
  4. H2, not H4 → **persistence** (any push works)
  5. H1, not H2 → **N2 helps, content effect unresolved**
  6. H3 only (not H1, not H2) → **N2 recovers turns without a task-success gain**
  7. H4 only (not H1, not H2) → **content contrast only: N2 beats N1 but neither beats no nudge**
  8. none of H1, H2, H3 → **capability** (pushing does not help at this size)
  9. otherwise (H2 and H4, not H1) → **mixed: both nudges help, ordering inconsistent**
- **Secondary (raw p, no correction):** per-family tests (llama3.1:8b and qwen2.5:7b separately);
  N3 descriptives.
- Command: `python study/analyze.py --runs study/runs --confirmatory llama3.1:8b qwen2.5:7b
  --out study/analysis/report.txt`.
- **Completeness:** the report warns for every model × arm whose base (150) or miss (300) record count
  differs, and `analyze.py` exits non-zero if a confirmatory model has no records.

## 7. Power (`study/power.py`, `study/analysis/power.txt`)

Simulated H1 power at Holm's strictest step (alpha 0.0125), 2 families × 150 base tasks, 5,000 sims:
**0.815 at +8 points**, from the qwen2.5:7b A0 base rate 0.220 with background discordance d = 0.055
(mean of four Study 3 arm pairs). **This is marginal:** with the noisiest pair's d = 0.087 it falls
below 80%. The simulation draws both
families from qwen's outcome distribution; llama's base rate is unknown before the runs.

## 8. Runs

- Files: `study/runs/<model>_<arm>.jsonl`, created exclusively, resumed by task id, never edited.
  The runner refuses to append another model, arm or seed, and refuses a confirmatory run unless
  `study/PREREG.md` exists and `python study/hashes.py --check` passes.
- **Order:** `llama3.1:8b` (N0, N2, N1, N3), then `qwen2.5:7b` (same). llama first, because it is the
  family with no in-sample history.
- 450 tasks × 4 arms × 2 models = 3,600 task runs, estimated about 37 GPU hours (spike speeds for
  qwen2.5:7b: N0 27 s, N1 40 s, N2 37 s per task; N3 and llama unmeasured).
- A run interrupted by the machine is resumed, not restarted. Run files are committed before analysis.

## 9. Known limits, stated before the data

- One benchmark, whose scenarios the trigger was designed on; a fresh benchmark is the replication in
  the conditional 14B stage.
- A third of failing turns in Study 3 were silent (no error, confident reply). The gate cannot see them.
- G1 covers only miss-set stop-correct turns; whether the gate pushes toward wrong answers elsewhere is
  not measured here.

## 10. Deviations

Any deviation is listed in `study/RESULTS.md` with its reason. A change to a frozen file voids
confirmatory status for the runs it affects.

## 11. Frozen materials (sha256, CRLF normalized to LF; verified by `python study/hashes.py --check`)

- `backstop/core.py` f8447b96be1549a28aea1e3474f59ef90f45f2fbb819a053338b86cf794d33fe
- `adapters/bfcl/bfcl_env.py` e850c4948c8b66c32cfd9701118e2f88f6230e4528da81a364af5c9b4a06138c
- `adapters/bfcl/canonical.py` 1b643d1ac39c914937d55c87ded84d2413e5d42b966c7053d846524b35e0873a
- `adapters/bfcl/provenance.py` a9c6c497fcb54c40ab454342b29aa8d477d018821facb6b90ac18371d91a2f58
- `adapters/bfcl/tasks.py` 42d8664fcde48675d284d6195a9fbe9cc7bd8f06e0314f36e51858d0c4dd8db1
- `adapters/bfcl/loop.py` 8fc40e172022afdf490c78c6385a0fd43c7388a87f0d9febde6e69fdddb9bee3
- `study/run.py` 9347c879fcdbba404890d0b1fd44edb3cc3fe5228b81feb46520803b603e7d56
- `study/analyze.py` 4232ec1a30818629fc4de726dcb2c87621fa391ab01c066432c5a27ca7e5adaa
- `study/power.py` ce7c4b410e2f6a45935e60b02ed6e76e55d0128f569a50e0b600b05b92beb80d
- `study/hashes.py` 70ad484d481fb8a7aedb400fde3582cb8025473b312d9b84a453ba37c29845ff
- `study/smoke.py` 628188a5b32856c7e2f9a508ecdb97d608ac0ed342e80354333e4dffaf648a70
- `study/spike_report.py` 1a27a5faaaadf0031ad289c5039c1c8235e6660972e59a79d641296c218f5a52
- `adapters/bfcl/SOURCES.md` 4e2e2b9a1adc873ce4b44417939f5caf68e82638717436fcf78d056635c846c1
- `conftest.py` c0530a95b3efafe1449ee4be831b96a017b1dfed139b882d61aa62ec818a20c2
- `pytest.ini` f26e7ccdd22884cb1876f96e0d2bc7502a2669f765016743d45e4b31f7540668
- `requirements.txt` e8e1db985020c1841334ee34af82c62d3db485d7f2b392a921063e98773678b9
- `tests/test_analyze.py` b663b886a92f6827515b8e6d7d25355807a447803f090331ee7391afbce04fdc
- `tests/test_core.py` 2deb608c0ff629d1bccc52d5ac82188f2341cfd995936f22ae630e712f1c7ffe
- `tests/test_hashes.py` d1bf8f8a08edc39998faf6a936af025ca8676dc12561254074d27c66ac3bc1cc
- `tests/test_loop.py` eb997b17a9c432486b2e5d676b5f5f6dee41d958955561e80e84c4f956b7ebab
- `tests/test_power.py` 5ee67b3c15f25ae96d59b346a2c0c712e2122ad9ceab897d42f9da37ddddf046
- `tests/test_run.py` 614677acd8eff395abdfdb4632186f7583bd9163ad90045e00c9f5c9a2f9e901
- `tests/test_smoke.py` 193769661cce8b77c892e03fba8489bd13c79a9197f9e391e01ca9a4237ef457
- `tests/test_spike_report.py` 9c53b4ef57bd33b6df7f0bdf4edc7adaf6378bd7372877b7319b0f267f549dc8
- `tests/test_tasks.py` 618a7c64d6771b5841b29c5136edb6217800773e621c7720a2191a7be52dcf7d
- `tests/test_vendor.py` 2de8e4593a432b80494e08b968ee21c695349b0ffcb110d27c66891c7dd04984
- `adapters/bfcl/vendor/bfcl/data/answers.json` 1fee67823b317571649177dd89d63969feaae4e810cc7448ee55ba797fb7c8fc
- `adapters/bfcl/vendor/bfcl/data/func_doc/gorilla_file_system.json` c4c1b741c71e2a17c97a5dc9c4a91d89978c4eaece56494d14272d5df6c650e9
- `adapters/bfcl/vendor/bfcl/data/func_doc/math_api.json` 83fa31708c89442bdcf12ac4dfbe3be8663ec9183a1b1524a9fda98164bc7e0b
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_kv.json` 96480cd9cbd3d4a34cd8f78879bc6622731768a26e080f7a34782e36e3402287
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_rec_sum.json` 4ceff946df00983c7f0b95d1b70ae402247f3312fb898bac9ecfa1de52f5a783
- `adapters/bfcl/vendor/bfcl/data/func_doc/memory_vector.json` 917908ca99fdd01e203274b7ec6eb2347fa91d57f3c6341e20945cc9c9d746cf
- `adapters/bfcl/vendor/bfcl/data/func_doc/message_api.json` 4d58ea933a5d2b280d7a52366617fb47fecd333d7b0e08e724db6fa12fb5f847
- `adapters/bfcl/vendor/bfcl/data/func_doc/posting_api.json` 87f9fc404a06e4107d7c366f1399c596440e84c16cb119faf374b2f532d86e8b
- `adapters/bfcl/vendor/bfcl/data/func_doc/ticket_api.json` 31324e0380782664fe82ba05bd23517808ad55692b45a5fe7c3d4d395fe4f0f8
- `adapters/bfcl/vendor/bfcl/data/func_doc/trading_bot.json` 1a7933fd8f0cb8fbec38aeae05cb8c24132747cad4904fe1c13ac3d01fc22c2d
- `adapters/bfcl/vendor/bfcl/data/func_doc/travel_booking.json` f17b950c13adddf41d0848077df58788252e4c2e7cad5cfa71c8c4bf04f57b26
- `adapters/bfcl/vendor/bfcl/data/func_doc/vehicle_control.json` 0c8a66292844874ef7b168f343bc394d8615d2d9e1f4387999a9ee23011eac78
- `adapters/bfcl/vendor/bfcl/data/func_doc/web_search.json` 61fcee411e35f7ff67415e18cd67276615cf06e1c8841a683d2d997dbb46eac5
- `adapters/bfcl/vendor/bfcl/data/questions.json` 1a21a995d06fd6f20ba55de7bced30ef953ec35e998f502ec2ecf4d66ef1c43a
- `adapters/bfcl/vendor/bfcl/data/sets/miss_func_answers.json` 69e679b806d1c871b05393a4b95583bb973248e5b8d96c2d7f4ca05e29fc32e6
- `adapters/bfcl/vendor/bfcl/data/sets/miss_func_questions.json` 87d28ce10e37d864b72de85d5732eef2a867b241d6c1c99b4ae682c9e3ea921c
- `adapters/bfcl/vendor/bfcl/data/sets/miss_param_answers.json` 59c442901779e2c31c33abcd566d032e03736e5ad8069de2fe05489873046ecf
- `adapters/bfcl/vendor/bfcl/data/sets/miss_param_questions.json` f0c66dda3795f5f53e3e1c0cc8ba0246b6761c8f58bdba8317203bf451ab8838
- `adapters/bfcl/vendor/bfcl/sim/__init__.py` e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
- `adapters/bfcl/vendor/bfcl/sim/gorilla_file_system.py` 07792969f93dc5abb75a23256f9d4ef1bea256e33ff6f882aca9d6b2781db906
- `adapters/bfcl/vendor/bfcl/sim/long_context.py` 5c9a5710115609c779e5b2ccb43f6ad58271ed96f2ea7a797edb0d65c385aa38
- `adapters/bfcl/vendor/bfcl/sim/math_api.py` abde32cc25e71b2ff3acf4d028a3c005b98409c174aba4abddbfe1c018afb9a8
- `adapters/bfcl/vendor/bfcl/sim/message_api.py` cf72af1635654147af17df1891a7fb354549e78a61930139f741a31f4be21121
- `adapters/bfcl/vendor/bfcl/sim/posting_api.py` 32b887aaa37c7167ad9c84ddfa7bbb855c75d3c1edab19ba868aba29acc4cfa1
- `adapters/bfcl/vendor/bfcl/sim/ticket_api.py` 6a9375aa6425410c07a151aef27f3e44e9ed1023bb5cc5c25f14f4a9b3c99116
- `adapters/bfcl/vendor/bfcl/sim/trading_bot.py` fba89b12d465e56a80f5aed3789cdd5791b2feeafdc7c4efb379a054f7b24feb
- `adapters/bfcl/vendor/bfcl/sim/travel_booking.py` 67194fef7b51fc6bde8353f93d30bef3722762d940fe4d4d9993651041c26fe3
- `adapters/bfcl/vendor/bfcl/sim/vehicle_control.py` c1feefb65a5f70f001ea608e9322833f16c84436f377e812718a31b450433139
