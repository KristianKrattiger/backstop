# External benchmark recon (exploratory transfer check)

Date: 2026-11-21. Task 1 of the plan. This is a decision record, no code was run. The external benchmark
is an exploratory transfer check only (spec section 5.6); it is not part of any registered test.

**The choice at the bottom is the designer's call, not the owner's.**

Method: pages were read with WebFetch on 2026-11-21. Every fact below carries a URL that was fetched.
WebFetch answers come from a small summarising model, so where a fact rests on a summary of a file rather
than the file text, the table says so. Anything not confirmed from a fetched page is written
"unconfirmed". Nothing was run locally: no install, no model call. Answers to questions 2 and 3 are
therefore about what the code and docs show, not about what happened on this machine.

## The five questions

| # | Question | ToolSandbox (Apple) | tau2-bench (Sierra) |
|---|---|---|---|
| 1 | Public code, which license? | Public: https://github.com/apple/ToolSandbox. License is Apple's own text, not a standard one: it grants use, reproduction, modification and redistribution (source or binary); redistributing it unmodified and entire requires keeping the notice; no use of Apple names to endorse derived products; subcomponents have separate licenses in `ACKNOWLEDGEMENTS` (not read). The grant is called "personal" and the page does not define that, so research use is not explicitly restricted but not explicitly granted either. Source: https://raw.githubusercontent.com/apple/ToolSandbox/main/LICENSE | Public: https://github.com/sierra-research/tau2-bench. MIT, "Copyright (c) 2025 Sierra Research". Source: https://raw.githubusercontent.com/sierra-research/tau2-bench/main/LICENSE |
| 2 | Runs locally on Windows or WSL without a paid API? | **Local model path: needs a code change. Windows: unconfirmed.** The OpenAI agent hardcodes `OpenAI(base_url="https://api.openai.com/v1")` and deliberately ignores `OPENAI_BASE_URL`, so a local model needs a new agent class or an edited line (https://raw.githubusercontent.com/apple/ToolSandbox/main/tool_sandbox/roles/openai_api_agent.py). The Hermes agent does read `OPENAI_BASE_URL` but uses raw `completions.create` with a Hermes prompt format, not chat/tool calls (https://raw.githubusercontent.com/apple/ToolSandbox/main/tool_sandbox/roles/hermes_api_agent.py). README setup is conda, Python 3.9, Apple Silicon Miniforge only; Windows and Linux not mentioned (https://raw.githubusercontent.com/apple/ToolSandbox/main/README.md). `pyproject.toml` says Python >=3.9, classifier "Operating System :: OS Independent", with heavily pinned deps (numpy 1.26.4, polars, langchain 0.1.3, vertexai, etc.) (https://raw.githubusercontent.com/apple/ToolSandbox/main/pyproject.toml). A win_amd64 wheel exists for cp39 to cp312 of `tree-sitter-languages==1.10.2` (https://pypi.org/pypi/tree-sitter-languages/1.10.2/json); the other pins were not checked. Some tools need a RapidAPI key (search tools) and the code runs on the host with no sandbox (README). The repo issue list returned empty (https://api.github.com/repos/apple/ToolSandbox/issues?state=all&per_page=30), so there is no community evidence either way. | **Local model path: plausible via LiteLLM. Windows: known break, workaround exists, unmerged.** Model access goes through LiteLLM (https://github.com/sierra-research/tau2-bench). `generate()` forwards extra kwargs to `litellm.completion` and passes `tool_choice` ("auto" default), but sets `litellm.drop_params = True`, so unsupported params can be dropped silently (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/src/tau2/utils/llm_utils.py). LiteLLM supports Ollama via the `ollama_chat/` prefix and `tools=`, with a note that not all Ollama models support function calling (https://docs.litellm.ai/docs/providers/ollama). Python `>=3.12,<3.14`; no OS classifiers (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/pyproject.toml). Windows: open PR #671 says that on a default Windows checkout (`core.autocrlf=true`) the frozen-subset hashes fail ("Frozen subset digest changed for airline_50") and even `--dry-run` fails before any model call; the fix is a `.gitattributes` forcing LF, so a fresh clone with LF endings is the workaround (https://github.com/sierra-research/tau2-bench/pull/671). The README documents only a macOS install for voice extras and does not mention Windows, WSL or Ollama (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/README.md). |
| 3 | Needs a model to play the user? Scriptable, or qwen2.5:14b? | **Yes, LLM user by default; scripting is possible with code.** The simulator is an OpenAI chat model (gpt-3.5-0125, gpt-4-0125, gpt-4o) with the same hardcoded OpenAI base URL (https://raw.githubusercontent.com/apple/ToolSandbox/main/tool_sandbox/roles/openai_api_user.py). A human `Cli` user reads stdin via `input()`; a scripted user is possible by piping stdin or subclassing and overriding `user_input()` (https://raw.githubusercontent.com/apple/ToolSandbox/main/tool_sandbox/roles/cli_role.py; summary of the file). So qwen2.5:14b as user means a small subclass of `OpenAIAPIUser` pointing at Ollama; a scripted user means a `CliUser` subclass. Neither exists in the repo. The paper used GPT-4o as user (https://arxiv.org/html/2408.04682). | **Yes, LLM user, always.** `UserSimulator` calls `generate(model=self.llm, ...)`, chosen with `--user-llm`; `DummyUser` is a stub for solo runs that raises `NotImplementedError` and cannot answer (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/src/tau2/user/user_simulator.py). A solo mode exists in the environment (user tool calls rejected) (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/src/tau2/environment/environment.py) but a scripted user would need a new `HalfDuplexUser` subclass (base class not read). qwen2.5:14b as user should work through LiteLLM and Ollama, unconfirmed in practice (one third-party run used a hosted llama-3.3-70b user and a separate pipeline a self-hosted 7B user: https://friendli.ai/models/yuyu0529nya/qwen2.5-7b-tau2-airline-sft-lora). |
| 4 | Can every tool call return an `is_error` equivalent? | **Yes, derivable, not a boolean.** In `execution_environment.py` exceptions land in `Message.tool_call_exception`; there is no separate flag, failure is `tool_call_exception is not None`, and the exception text is the last stderr line (https://raw.githubusercontent.com/apple/ToolSandbox/main/tool_sandbox/roles/execution_environment.py; summary of the file). That maps to `is_error` and gives the error text D needs. The README example shows a tool error ("Cellular service is not enabled") fed back to the agent for a retry (https://github.com/apple/ToolSandbox). Caveat: tools are run as generated Python code, so a malformed call can also raise a Python error that is not a tool error; the harness must separate them. | **Yes, native.** `ToolMessage` has `error: bool` ("Whether the tool call failed."), and `get_response` catches any exception, sets `error=True` and content `Error: {e}` (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/src/tau2/data_model/message.py, https://raw.githubusercontent.com/sierra-research/tau2-bench/main/src/tau2/environment/environment.py). |
| 5 | Evidence a 7B model scores above floor? | **Partial: other 7B models, not qwen, and no published floor.** Paper Table 5 average similarity: Hermes-2-Pro-Mistral-7B 31.4 (State Dependency 27.1), Mistral-7B-Instruct-v0.3 29.8 (SD 19.5); GPT-4o 73.0, Claude-3-Haiku 54.9; 1032 test cases. The paper says Gorilla and Command-R "are not capable of consuming tool responses" (https://arxiv.org/html/2408.04682). No unhelpful-agent floor score was found on the page read, so "above floor" is unconfirmed. No published qwen2.5:7b score found (search: no result). | **Thin and unofficial.** A third-party model card reports a Qwen2.5-7B-Instruct base success of "~20%" on tau2 airline, over 20 held-out tasks ("One task is worth 5 percentage points") with a hosted llama-3.3-70b user; also not reproducible by its own account (https://friendli.ai/models/yuyu0529nya/qwen2.5-7b-tau2-airline-sft-lora). No official small-model result found: the leaderboard page (https://taubench.com, fetched) shows only the top three entries per benchmark, none a 7B/8B model, and hides the rest, so whether a small model is listed further down is unconfirmed. The paper abstract does not mention small models (https://arxiv.org/abs/2506.07982). |

### Fit to the failure being studied (not one of the five questions)

- ToolSandbox: "State Dependency" is a named task category with "implicit state dependencies between
  tools" (https://arxiv.org/abs/2408.04682). The README example is a prerequisite failure (messaging
  needs cellular on).
- tau2-bench retail: authentication must come first ("you have to authenticate the user identity by
  locating their user id via email") and cancel and modify need status "pending"
  (https://raw.githubusercontent.com/sierra-research/tau2-bench/main/data/tau2/domains/retail/policy.md).
  Prerequisites exist but live in a long policy document the agent must read, which is a different
  stressor for a 7B model than the BFCL-style schema-only setting.

### Considered and not added

ToolFailBench (https://benchmarklist.com/benchmarks/toolfailbench/) came up in search. It measures tool
skipping and ignoring tool results, not recovery after an error; the page does not state a license, nor
whether tools are stateful, multi-turn, or return error flags. Not a clearly better fit, so no third
candidate is added.

## Choice (designer's call)

- **Lead: ToolSandbox.**
- **Fallback: tau2-bench.**
- Dropped: none yet. The external check is dropped (and that is reported) only if both fail the Task 12
  smoke gate below.

**Reason.** ToolSandbox is the closer match to the thing under test: a named state-dependency category
and tool exceptions that map directly to `is_error` and give D real error text, with no policy document
to read. It also has published scores for two other 7B models that are non-zero on state dependency, so
it is not an obviously dead end for a 7B model. It is the weaker option on engineering: the local-model
path, the user simulator and Windows all need work or confirmation, and its license text is non-standard
and calls the grant "personal". tau2-bench is cleaner on license (MIT), native `error` flag and
Ollama-through-LiteLLM, but it always needs an LLM user, requires Python 3.12, has a documented Windows
checkout failure (workaround: LF clone), and its only 7B evidence is one unofficial ~20% figure on 20
tasks. Neither candidate has been run, so this ordering is about fit and cost, not demonstrated
feasibility.

**Smoke gate for Task 12 (proposed, designer's).** Before building the adapter, on this machine:
(1) install the lead candidate on Windows (or WSL) and run one scenario end to end with a stub agent;
(2) run about 20 scenarios with qwen2.5:7b through a local agent class and a local user (qwen2.5:14b or
scripted) and confirm the pass rate is above that of an agent that never calls tools, and that tool
errors occur at a useful rate; (3) confirm the license is acceptable for the owner's use. If any fails,
repeat with the fallback. If both fail, drop the external check and report that.

## Not confirmed (carried to Task 12)

- Whether ToolSandbox installs and runs on Windows 11 or WSL (README is macOS-only; one dependency has
  Windows wheels, others unchecked).
- ToolSandbox's floor score (an agent that does nothing) and any qwen2.5:7b result.
- Whether a scripted user can drive ToolSandbox scenarios that need multi-turn user input.
- Whether tau2-bench runs with Ollama models in practice, and with `tool_choice` possibly dropped.
- Whether the tau2-bench leaderboard lists any small model (https://taubench.com shows only the top three
  entries per benchmark).
- Whether qwen2.5:14b is an adequate user simulator in either benchmark.
- The `ACKNOWLEDGEMENTS` licenses of ToolSandbox subcomponents.
