"""Run one model x arm over a task set. A new file is created exclusively; an existing file is resumed by task id
(records are only ever appended, never edited, and only records of the same model/arm/seed are appended).
  python study/run.py --model qwen2.5:7b --arm N2 --set confirmatory --out runs/qwen2.5-7b_N2.jsonl"""
import argparse, json, os, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "adapters", "bfcl"), ROOT):  # pytest's conftest does not apply to scripts
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backstop.core import ARMS
from loop import ollama_chat, run_task
from tasks import confirmatory_tasks, spike_tasks

PREREG = os.path.join(ROOT, "study", "PREREG.md")


def _print(msg):
    print(msg, flush=True)


def run(model, arm, tasks, out, seed=1, chat=ollama_chat, log=_print, meta=None):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    done, mode = set(), "x"
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            existing = [json.loads(l) for l in f if l.strip()]
        for r in existing:
            if (r["model"], r["arm"], r["seed"]) != (model, arm, seed):
                raise ValueError(f"{out} holds records for {r['model']}/{r['arm']}/seed {r['seed']}, not {model}/{arm}/seed {seed}")
        done, mode = {r["id"] for r in existing}, "a"
    todo = [t for t in tasks if t["id"] not in done]
    t0, written = time.time(), 0
    with open(out, mode, encoding="utf-8") as f:
        for t in todo:
            rec = run_task(t, arm, model, seed, chat=chat)
            if meta is not None:
                rec["meta"] = meta
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
            written += 1
            log(f"[{model} {arm}] {len(done) + written}/{len(tasks)} {t['id']} pass={rec['task_pass']} "
                f"calls={rec['model_calls']} prompt={rec['max_prompt_tokens']} {time.time() - t0:.0f}s")
    log(f"DONE {out} n={len(done) + written}")
    return written


def guard_confirmatory(check=None):
    """refuse confirmatory runs unless PREREG.md exists and every frozen file matches its registered hash"""
    if not os.path.exists(PREREG):
        sys.exit("confirmatory run refused: study not registered (study/PREREG.md missing)")
    if check is None:
        from study import hashes
        check = hashes.check
    if not check():
        sys.exit("frozen files differ from PREREG; confirmatory run refused")


def ollama_meta(model):
    def get(path):
        with urllib.request.urlopen("http://localhost:11434" + path, timeout=30) as r:
            return json.loads(r.read())
    digest = next((m.get("digest") for m in get("/api/tags").get("models", []) if m.get("name") == model), None)
    return {"ollama_version": get("/api/version").get("version"), "model_digest": digest}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--arm", required=True, choices=ARMS)
    ap.add_argument("--set", required=True, choices=["spike", "smoke", "confirmatory"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.set == "confirmatory":
        guard_confirmatory()
        tasks = confirmatory_tasks()
    elif a.set == "smoke":
        tasks = spike_tasks()[:10]
    else:
        tasks = spike_tasks()
    run(a.model, a.arm, tasks, a.out, seed=a.seed, meta=ollama_meta(a.model))


if __name__ == "__main__":
    main()
