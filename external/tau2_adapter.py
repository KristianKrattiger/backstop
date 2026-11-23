"""Exploratory Task 12 Part 2B: tau2-bench external benchmark adapter (not registered).

Runs inside the isolated `.t2` venv (`C:/Users/krist/orca/workspaces/backstop-diagnosis/.t2/Scripts/python.exe`).
Connects `tau2-bench` environments and official `Orchestrator` + `evaluate_simulation` directly to
Ollama `/api/chat` (`adapters/bfcl/loop.py::ollama_chat`) and our frozen stop gate + diagnosis rule
(`diag/gate.py::decide_d`, `diag/diagnose.py::diagnose`).

Arms:
  floor  do-nothing baseline (never calls tools; verifies model scores above floor in smoke gate)
  N0     accept every stop (no gate)
  N2     backstop TARGETED refusal on unresolved tool error (budget 2)
  D      N2 + artifact-only diagnosis from `diag/diagnose.py` (never reads ground truth)

Exploratory transfer check only; never modifies frozen files or study/PREREG.md.
"""
import argparse
import copy
import json
import os
import sys
import time
import uuid
from typing import Callable, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "adapters", "bfcl"), ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backstop_core.core import CallView, ERROR_CHARS, unresolved_error  # noqa: E402
from backstop_core.gate2 import Refuse2, looks_like_toolcall  # noqa: E402
from diag.diagnose import diagnose  # noqa: E402
from diag.gate import decide_d  # noqa: E402
from loop import _parse_tc, ollama_chat  # noqa: E402

from tau2.agent.llm_agent import LLMAgent, LLMAgentState  # noqa: E402
from tau2.data_model.message import (  # noqa: E402
    AssistantMessage,
    MultiToolMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from tau2.data_model.semantic_communication import CommunicateScorer, CommunicateScoring  # noqa: E402
from tau2.evaluator.evaluator import EvaluationType, evaluate_simulation  # noqa: E402
from tau2.orchestrator.orchestrator import Orchestrator  # noqa: E402
from tau2.registry import registry  # noqa: E402
from tau2.user.user_simulator import UserSimulator  # noqa: E402
from tau2.user.user_simulator_base import UserState  # noqa: E402

EXT_TAU2_RUNS = os.path.join(ROOT, "external", "runs")


def _tau2_msg_to_ollama(m) -> dict:
    if isinstance(m, SystemMessage):
        return {"role": "system", "content": m.content or ""}
    if isinstance(m, UserMessage):
        return {"role": "user", "content": m.content or ""}
    if isinstance(m, ToolMessage):
        return {"role": "tool", "content": m.content or ""}
    if isinstance(m, AssistantMessage):
        out = {"role": "assistant", "content": m.content or ""}
        if m.tool_calls:
            out["tool_calls"] = [
                {"function": {"name": tc.name, "arguments": tc.arguments}}
                for tc in m.tool_calls
            ]
        return out
    return {"role": getattr(m, "role", "user"), "content": getattr(m, "content", "") or ""}


def _ollama_resp_to_assistant(resp: dict) -> AssistantMessage:
    msg = resp.get("message") or {}
    content = msg.get("content") or ""
    raw_tcs = msg.get("tool_calls") or []
    tcs = []
    for raw in raw_tcs:
        name, args = _parse_tc(raw)
        if name:
            tcs.append(ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=args, requestor="assistant"))
    return AssistantMessage(role="assistant", content=content if not tcs else (content or None),
                            tool_calls=tcs or None, cost=0.0)


class FloorAgent(LLMAgent):
    """Do-nothing baseline: never calls a tool, always replies briefly."""

    def __init__(self, tools, domain_policy):
        super().__init__(tools=tools, domain_policy=domain_policy, llm="floor")
        self.turn_stops = []
        self.tool_calls_total = 0
        self.tool_errors_total = 0

    def _generate_next_message(self, message, state):
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        return AssistantMessage(role="assistant", content="I am unable to help with that request right now.", cost=0.0)


class DiagnosedTau2Agent(LLMAgent):
    """tau2-bench LLMAgent backed by direct Ollama /api/chat and our frozen stop gate + diagnosis rule D."""

    def __init__(self, tools, domain_policy, model: str, arm: str = "N0", seed: int = 1,
                 chat_fn: Callable = ollama_chat, diagnose_fn: Callable = diagnose, max_internal_steps: int = 6):
        if arm not in ("N0", "N2", "D"):
            raise ValueError(f"unsupported arm {arm!r} (expected N0, N2, or D)")
        super().__init__(tools=tools, domain_policy=domain_policy, llm=model)
        self.arm = arm
        self.seed = seed
        self.chat_fn = chat_fn
        self.diagnose_fn = diagnose_fn
        self.max_internal_steps = max_internal_steps
        self.openai_schemas = [t.openai_schema for t in tools]
        # Per-episode tracking
        self._tc_names: dict[str, str] = {}
        self._turn_views: list[CallView] = []
        self._err_ref = 0
        self._fmt_ref = 0
        self.turn_stops: list[dict] = []
        self.tool_calls_total = 0
        self.tool_errors_total = 0
        self.model_calls_total = 0

    def _record_tool_messages(self, tms):
        for tm in tms:
            name = self._tc_names.get(tm.id, "unknown")
            is_err = bool(tm.error) or (tm.content or "").startswith("Error:")
            self.tool_calls_total += 1
            if is_err:
                self.tool_errors_total += 1
            self._turn_views.append(CallView(name=name, executed=True, is_error=is_err, text=tm.content or ""))

    def _call_model(self, state: LLMAgentState) -> AssistantMessage:
        msgs = [_tau2_msg_to_ollama(m) for m in (state.system_messages + state.messages)]
        resp = self.chat_fn(self.llm, msgs, self.openai_schemas, self.seed)
        self.model_calls_total += 1
        if resp.get("repeat_aborted"):
            return AssistantMessage(role="assistant", content="I cannot proceed further on this step.", cost=0.0)
        return _ollama_resp_to_assistant(resp)

    def _generate_next_message(self, message, state: LLMAgentState) -> AssistantMessage:
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
            self._record_tool_messages(message.tool_messages)
        elif isinstance(message, ToolMessage):
            state.messages.append(message)
            self._record_tool_messages([message])
        else:
            # Fresh user turn: reset per-turn error views and refusal counters
            state.messages.append(message)
            self._turn_views = []
            self._err_ref = 0
            self._fmt_ref = 0

        for _ in range(self.max_internal_steps):
            amsg = self._call_model(state)
            if amsg.tool_calls:
                for tc in amsg.tool_calls:
                    self._tc_names[tc.id] = tc.name
                return amsg

            # Model stopped without tool calls -> run frozen stop gate
            text = amsg.content or ""
            views = list(self._turn_views)
            err = unresolved_error(views)
            d = decide_d(self.arm, views, text, self._err_ref, self._fmt_ref, None)
            refused = isinstance(d, Refuse2)
            hint_names = None
            hint_source = None
            d_fired = False
            if refused and d.kind == "error" and self.arm == "D":
                conv = [_tau2_msg_to_ollama(m) for m in (state.system_messages + state.messages)]
                conv.append({"role": "assistant", "content": text, "tool_calls": []})
                hint = self.diagnose_fn(
                    error_text=err.text[:ERROR_CHARS],
                    failed_call=err,
                    schemas=copy.deepcopy(self.openai_schemas),
                    conversation=conv,
                )
                d_fired = hint is not None
                hint_source = "D" if d_fired else None
                hint_names = list(hint.names) if hint is not None else None
                d = decide_d(self.arm, views, text, self._err_ref, self._fmt_ref, hint)

            self.turn_stops.append({
                "trigger": err is not None,
                "decision": "refuse" if refused else "accept",
                "kind": d.kind if refused else "accept",
                "reason": None if refused else d.reason,
                "toolcall_like": looks_like_toolcall(text),
                "hint_names": hint_names,
                "hint_source": hint_source,
                "d_fired": d_fired,
                "error_tool": err.name if err else None,
            })
            if not refused:
                return amsg

            if d.kind == "format":
                self._fmt_ref += 1
            else:
                self._err_ref += 1
            # Keep internal refusal inside agent's own state; never exposed to user simulator
            state.messages.append(amsg)
            state.messages.append(UserMessage(role="user", content=d.feedback))

        return amsg


class OllamaUserSimulator(UserSimulator):
    """tau2-bench UserSimulator calling Ollama /api/chat directly (same wire path as agent)."""

    def __init__(self, model: str, instructions=None, tools=None, seed: int = 1, chat_fn: Callable = ollama_chat):
        super().__init__(instructions=instructions, tools=tools, llm=model)
        self.seed = seed
        self.chat_fn = chat_fn

    def _generate_next_message(self, message, state: UserState):
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        # Flip roles as tau2 UserSimulator does: incoming AssistantMessage becomes 'user' for user-sim LLM
        ollama_msgs = [{"role": "system", "content": self.system_prompt}]
        for m in state.messages:
            if isinstance(m, AssistantMessage):
                ollama_msgs.append({"role": "user", "content": m.content or ""})
            elif isinstance(m, UserMessage):
                ollama_msgs.append({"role": "assistant", "content": m.content or ""})
            elif isinstance(m, ToolMessage):
                ollama_msgs.append({"role": "tool", "content": m.content or ""})
        resp = self.chat_fn(self.llm, ollama_msgs, [], self.seed)
        content = (resp.get("message") or {}).get("content") or "###STOP###"
        umsg = UserMessage(role="user", content=content, cost=0.0)
        return umsg


def run_episode(domain: str, task, arm: str, model: str, user_model: str, seed: int = 1,
                agent_chat: Callable = ollama_chat, user_chat: Callable = ollama_chat,
                max_steps: int = 40, max_errors: int = 10) -> dict:
    t0 = time.monotonic()
    env = registry.get_env_constructor(domain)()
    tools = env.get_tools()
    policy = env.get_policy()
    if arm == "floor":
        agent = FloorAgent(tools=tools, domain_policy=policy)
    else:
        agent = DiagnosedTau2Agent(tools=tools, domain_policy=policy, model=model, arm=arm,
                                   seed=seed, chat_fn=agent_chat)
    user = OllamaUserSimulator(model=user_model, instructions=str(task.user_scenario),
                               seed=seed, chat_fn=user_chat)
    orch = Orchestrator(domain=domain, agent=agent, user=user, environment=env, task=task,
                        max_steps=max_steps, max_errors=max_errors, seed=seed)
    sim = orch.run()
    reward_info = evaluate_simulation(
        simulation=sim,
        task=task,
        evaluation_type=EvaluationType.ALL,
        solo_mode=False,
        domain=domain,
        communicate_scoring=CommunicateScoring(scorer=CommunicateScorer.SUBSTRING),
    )
    elapsed = round(time.monotonic() - t0, 2)
    stops = agent.turn_stops
    refusals = [s for s in stops if s["decision"] == "refuse"]
    err_refusals = [s for s in refusals if s["kind"] == "error"]
    d_fired = [s for s in err_refusals if s["d_fired"]]
    return {
        "task_id": str(task.id),
        "domain": domain,
        "arm": arm,
        "model": model,
        "user_model": user_model,
        "seed": seed,
        "reward": float(reward_info.reward),
        "passed": float(reward_info.reward) >= 1.0 - 1e-9,
        "termination_reason": sim.termination_reason.value if sim.termination_reason else None,
        "trajectory_len": len(sim.messages),
        "tool_calls": agent.tool_calls_total,
        "tool_errors": agent.tool_errors_total,
        "stops_total": len(stops),
        "trigger_stops": sum(1 for s in stops if s["trigger"]),
        "error_refusals": len(err_refusals),
        "d_fired": len(d_fired),
        "stops": stops,
        "elapsed_s": elapsed,
    }


def summarize(records: list[dict], label: str) -> str:
    by_arm = {}
    for r in records:
        by_arm.setdefault(r["arm"], []).append(r)
    lines = [f"TAU2-BENCH EXPLORATORY REPORT — {label}", ""]
    for arm in ("floor", "N0", "N2", "D"):
        rs = by_arm.get(arm)
        if not rs:
            continue
        n = len(rs)
        p = sum(1 for r in rs if r["passed"])
        calls = sum(r["tool_calls"] for r in rs)
        errs = sum(r["tool_errors"] for r in rs)
        trigs = sum(r["trigger_stops"] for r in rs)
        refs = sum(r["error_refusals"] for r in rs)
        fired = sum(r["d_fired"] for r in rs)
        mins = sum(r["elapsed_s"] for r in rs) / 60.0
        lines.append(
            f"  {arm:5s}: pass {p}/{n} = {p/n:.3f} | tool_calls={calls} tool_errors={errs} "
            f"trigger_stops={trigs} err_refusals={refs} d_fired={fired} | {mins:.1f} min"
        )
    if "N0" in by_arm and "D" in by_arm:
        n0 = {r["task_id"]: r["passed"] for r in by_arm["N0"]}
        d = {r["task_id"]: r["passed"] for r in by_arm["D"]}
        common = sorted(set(n0) & set(d))
        b = sum(1 for k in common if d[k] and not n0[k])
        c = sum(1 for k in common if n0[k] and not d[k])
        lines.append(f"  Paired D vs N0 ({len(common)} tasks): D-only={b}, N0-only={c}")
    if "N2" in by_arm and "D" in by_arm:
        n2 = {r["task_id"]: r["passed"] for r in by_arm["N2"]}
        d = {r["task_id"]: r["passed"] for r in by_arm["D"]}
        common = sorted(set(n2) & set(d))
        b = sum(1 for k in common if d[k] and not n2[k])
        c = sum(1 for k in common if n2[k] and not d[k])
        lines.append(f"  Paired D vs N2 ({len(common)} tasks): D-only={b}, N2-only={c}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", default="retail", choices=("retail", "airline", "telecom"))
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--user-model", default="qwen2.5:7b")
    ap.add_argument("--arms", default="floor,N0")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out-dir", default=EXT_TAU2_RUNS)
    ap.add_argument("--label", default="tau2-bench exploratory")
    a = ap.parse_args(argv)

    os.makedirs(a.out_dir, exist_ok=True)
    arms = [x.strip() for x in a.arms.split(",") if x.strip()]
    tasks = registry.get_tasks_loader(a.domain)()[:a.limit]
    slug = a.model.replace(":", "-")
    all_recs = []

    for arm in arms:
        path = os.path.join(a.out_dir, f"tau2_{a.domain}_{slug}_{arm}_s{a.seed}.jsonl")
        done = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        done[r["task_id"]] = r
                        all_recs.append(r)
        for i, task in enumerate(tasks, 1):
            tid = str(task.id)
            if tid in done:
                continue
            try:
                rec = run_episode(a.domain, task, arm, a.model, a.user_model, seed=a.seed)
            except Exception as e:
                rec = {"task_id": tid, "domain": a.domain, "arm": arm, "model": a.model,
                       "user_model": a.user_model, "seed": a.seed, "reward": 0.0, "passed": False,
                       "termination_reason": f"error: {type(e).__name__}: {e}"[:200],
                       "trajectory_len": 0, "tool_calls": 0, "tool_errors": 0, "stops_total": 0,
                       "trigger_stops": 0, "error_refusals": 0, "d_fired": 0, "stops": [], "elapsed_s": 0.0}
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            all_recs.append(rec)
            print(f"[{a.domain} {a.model} {arm}] {i}/{len(tasks)} task={tid} pass={rec['passed']} "
                  f"calls={rec['tool_calls']} errs={rec['tool_errors']} d_fired={rec['d_fired']} "
                  f"{rec['elapsed_s']:.1f}s", flush=True)

    report = summarize(all_recs, a.label)
    rep_path = os.path.join(a.out_dir, f"tau2_{a.domain}_{slug}_report.txt")
    with open(rep_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(report)
    print("\n" + report, end="", flush=True)


if __name__ == "__main__":
    main()
