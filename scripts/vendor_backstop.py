"""Copy the BFCL simulator, env, agent loop and stop gate from the sibling `backstop` repo into this
repo, and write SOURCES.md with provenance for every copied file. Exploratory infrastructure; no
confirmatory content.

The backstop repo is READ-ONLY: this script only reads it (and runs `git rev-parse` / `git status`).

Provenance convention (same as backstop's scripts/vendor_bfcl.py): sha256 is computed on bytes with
CRLF replaced by LF, so hashes survive git line-ending conversion. For files whose import lines are
rewritten (`backstop.` -> `backstop_core.`) SOURCES.md records both the sha256 of the copied
(rewritten) file and the sha256 of the source file.

Later tasks append entries to COPIES (or REFERENCED) and re-run:
  python scripts/vendor_backstop.py [path/to/backstop]
"""
import hashlib
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SRC = os.environ.get("BACKSTOP_SRC", "C:/Users/krist/Projects/backstop")

# THE list of copied files. `src` is relative to the backstop repo, `dst` relative to this repo; a
# directory `src` is copied recursively (without __pycache__). `rewrite` rewrites the import lines
# that name `backstop.` to `backstop_core.`.
COPIES = [
    {"src": "adapters/bfcl/canonical.py", "dst": "adapters/bfcl/canonical.py", "rewrite": False},
    {"src": "adapters/bfcl/provenance.py", "dst": "adapters/bfcl/provenance.py", "rewrite": False},  # canonical imports it
    {"src": "adapters/bfcl/tasks.py", "dst": "adapters/bfcl/tasks.py", "rewrite": False},  # loop imports it
    {"src": "probe/loop_p.py", "dst": "adapters/bfcl/loop_p.py", "rewrite": True},  # remaining_names, HINT_NONE
    {"src": "adapters/bfcl/vendor/bfcl", "dst": "adapters/bfcl/vendor/bfcl", "rewrite": False},
    {"src": "adapters/bfcl/vendor/pylib", "dst": "adapters/bfcl/vendor/pylib", "rewrite": False},
    {"src": "backstop/__init__.py", "dst": "backstop_core/__init__.py", "rewrite": True},
    {"src": "backstop/core.py", "dst": "backstop_core/core.py", "rewrite": True},
    {"src": "backstop/gate2.py", "dst": "backstop_core/gate2.py", "rewrite": True},
]
# Listed in SOURCES.md with the source sha but not copied (src path relative to backstop).
REFERENCED = [
    "adapters/bfcl/vendor/_dl/bfcl_eval-2026.3.23-py3-none-any.whl",
]

# Files written by hand in this repo that start from a backstop file (not copied by this script). SOURCES.md
# records the source path, backstop commit and source sha256; `check()` does not compare the derived file's
# own sha (it is edited here), it only requires the source sha to be recorded.
DERIVED = [
    {"file": "diag/loop.py", "src": "stage2/loop2.py",
     "note": "run_task2 body with decide_d (no explanation exit) replacing decide2, a diagnose/remaining_names (H only on non-empty ground-truth turns) "
             "hint before each error refusal for arms D and H, and hint_names/hint_source/d_fired/family recorded."},
    {"file": "study/smoke_report.py", "src": "evidence/scripts/why_gate.py",
     "note": "the M3 absorbing-failure model (q, tr, q_eff, pred and the bisection for +0.08) lifted into absorbing_fit over "
             "lists of records (N0 reference, N2 treated, all smoke tasks instead of the base set), empty-input guards added, "
             "arithmetic unchanged; clean_trigger_turns follows classed_turns (class B); the skipped-prerequisite "
             "classification is imported from scripts/dev_eval_d.py."},
    {"file": "scripts/dev_eval_d.py", "src": "evidence/scripts/why_gate.py",
     "note": "gt_names, error_call and error_class copied verbatim (error_class renamed backstop_error_class, GT_NAME regex "
             "included) at the top of the script, the rest of the file is new."},
    {"file": "study/run.py", "src": "stage2/run.py",
     "note": 'run_interleaved, `_done`, the pause flag and the status/launch/pause/resume commands, kept as in stage2/run.py in shape and rewritten for branched execution (one SharedChat per (model, seed), arms of a task run back to back in an order shuffled per (seed, task id), pause only between tasks, response store per (model, seed) repaired on resume); the pilot task set, the F-arms and runqueue are dropped, `_done` and the repair step live in study/runlib.py (shared with study/smoke.py), the pause wait unloads the model through Ollama directly, and lists are comma-separated; guard_confirmatory (refuse unless study/PREREG.md exists and study/hashes.py --check passes, called by run and launch) adapted from backstop study/run.py.'},
    {"file": "study/hashes.py", "src": "study/hashes.py",
     "note": "table format, CRLF->LF sha and check kept; the frozen list is this repo's (CODE fixed files plus CODE_GLOBS for diag, gen "
             "recursive, adapters/bfcl, backstop_core, the BFCL simulator, the vendored mpmath and tests; also scripts/dev_eval_d.py and pools/generator_dev.jsonl; DATA_DIR recursive; __pycache__ excluded); check "
             "also fails on a missing PREREG, a missing frozen file or an empty table; --write regenerates the table between markers "
             "in study/PREREG.md (refused after registration); --write-deviation regenerates the latest table in study/DEVIATIONS.md; --prereg/--deviations/--root options."},
    {"file": "adapters/bfcl/bfcl_env.py", "src": "adapters/bfcl/bfcl_env.py",
     "note": 'Deviation 1 (2026-11-22): catch ValueError during result serialization (json.dumps/str) in Env.call and return CallResult("Error during execution: result too large to return", True, changed); byte-identical for all results that previously serialized.'},
    {"file": "adapters/bfcl/loop.py", "src": "adapters/bfcl/loop.py",
     "note": 'backstop imports rewritten to backstop_core; Deviation 2 (2026-11-22): in ollama_chat, convert Ollama HTTP 500 "token repeat limit reached" into a repeat_aborted response dict so the loop terminates the turn with end_reason="repeat_limit" instead of aborting the whole run as ModelUnavailable.'},
]

IMPORT_RE = re.compile(rb"(?m)^([ \t]*(?:from|import)[ \t]+)backstop\.")
STATUS_COPIED = "copied"
STATUS_REWRITTEN = "copied-imports-rewritten"
STATUS_REFERENCED = "referenced-not-copied"
STATUS_DERIVED = "derived"
SOURCES = "SOURCES.md"
HEAD = ["file", "source", "commit", "sha256", "source_sha256", "status"]
BACKTICKED = ("file", "source", "status")


def sha_bytes(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def sha_file(path):
    with open(path, "rb") as f:
        return sha_bytes(f.read())


def rewrite_imports(data):
    return IMPORT_RE.sub(rb"\1backstop_core.", data)


def _git(src_root, *args):
    return subprocess.run(["git", "-C", src_root, *args], check=True, capture_output=True, text=True).stdout


def _walk(base):
    out = []
    for d, dirs, names in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        out += [os.path.join(d, n) for n in sorted(names) if not n.endswith(".pyc")]
    return out


def _expand(src_root, entry):
    """Yield (src_rel, dst_rel) file pairs for one COPIES entry."""
    src_abs = os.path.join(src_root, entry["src"])
    if not os.path.isdir(src_abs):
        yield entry["src"], entry["dst"]
        return
    for p in _walk(src_abs):
        rel = os.path.relpath(p, src_abs).replace(os.sep, "/")
        yield f"{entry['src']}/{rel}", f"{entry['dst']}/{rel}"


def copy_all(src_root, dst_root):
    """Copy every COPIES entry, write SOURCES.md, and return its rows."""
    commit = _git(src_root, "rev-parse", "HEAD").strip()
    short = commit[:7]
    paths = [e["src"] for e in COPIES] + REFERENCED + [d["src"] for d in DERIVED]
    dirty = _git(src_root, "status", "--porcelain", "--", *paths).strip()
    if dirty:
        raise RuntimeError(f"backstop working tree differs from HEAD {short} for copied paths:\n{dirty}")
    rows = []
    for entry in COPIES:
        for src_rel, dst_rel in _expand(src_root, entry):
            with open(os.path.join(src_root, src_rel), "rb") as f:
                data = f.read()
            out = rewrite_imports(data) if entry["rewrite"] else data
            dst = os.path.join(dst_root, dst_rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(out)
            rows.append({"file": dst_rel, "source": src_rel, "commit": short, "sha256": sha_bytes(out),
                         "source_sha256": sha_bytes(data),
                         "status": STATUS_REWRITTEN if out != data else STATUS_COPIED})
    for src_rel in REFERENCED:
        s = sha_file(os.path.join(src_root, src_rel))
        rows.append({"file": src_rel, "source": src_rel, "commit": short, "sha256": s,
                     "source_sha256": s, "status": STATUS_REFERENCED})
    for d in DERIVED:
        rows.append({"file": d["file"], "source": d["src"], "commit": short, "sha256": "-",
                     "source_sha256": sha_file(os.path.join(src_root, d["src"])), "status": STATUS_DERIVED,
                     "note": d["note"]})
    write_sources(dst_root, rows, commit)
    return rows


def write_sources(dst_root, rows, commit):
    lines = [
        "# Code copied from backstop",
        "",
        f"Copied from the sibling `backstop` repo at commit `{commit}` by `scripts/vendor_backstop.py`.",
        "Exploratory infrastructure; no confirmatory content. The BFCL files under `adapters/bfcl/` have",
        "their own upstream provenance (Latch `study3/` at `558f2e0`, BFCL v4 multi_turn, Apache-2.0);",
        "see backstop's `adapters/bfcl/SOURCES.md`.",
        "",
        "`sha256` is of the file as it exists in this repo, computed on bytes with CRLF replaced by LF.",
        "`source_sha256` is of the file in backstop (same normalisation). They differ only for",
        f"`{STATUS_REWRITTEN}` rows, where the import lines that name `backstop.` were rewritten to",
        "`backstop_core.` (nothing else was changed). `referenced-not-copied` rows (the BFCL wheel) are",
        "listed with their source sha for reference only; `check()` does not look for them here.",
        f"`{STATUS_DERIVED}` rows are hand-written files that start from the named backstop file: `sha256` is",
        "`-` (the file is edited here), `source_sha256` is the backstop file at `commit`, and the change is",
        "described under the table. `check()` only requires the file to exist and the source sha to be recorded.",
        "Regenerate with `python scripts/vendor_backstop.py`; verify with `vendor_backstop.check(root)`.",
        "",
        "| " + " | ".join(HEAD) + " |",
        "| " + " | ".join("---" for _ in HEAD) + " |",
    ]
    for r in rows:
        lines.append("| " + " | ".join(f"`{r[k]}`" if k in BACKTICKED else r[k] for k in HEAD) + " |")
    notes = [f"- `{r['file']}`: {r['note']}" for r in rows if r.get("note")]
    if notes:
        lines += ["", "Changes in derived files:", ""] + notes
    with open(os.path.join(dst_root, SOURCES), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def read_sources(dst_root):
    """Parse the SOURCES.md table into a list of row dicts (other lines, e.g. derived-file notes, are ignored)."""
    rows = []
    with open(os.path.join(dst_root, SOURCES), encoding="utf-8") as f:
        for line in f:
            if not line.startswith("| `"):
                continue
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split(" | ")]
            rows.append(dict(zip(HEAD, cells)))
    return rows


def check(dst_root):
    """Return the paths of SOURCES.md rows whose file is missing or whose sha256 does not match."""
    bad = []
    for r in read_sources(dst_root):
        if r["status"] == STATUS_REFERENCED:
            continue
        path = os.path.join(dst_root, r["file"])
        if r["status"] == STATUS_DERIVED:
            if not os.path.isfile(path) or not re.fullmatch(r"[0-9a-f]{64}", r["source_sha256"]):
                bad.append(r["file"])
            continue
        if not os.path.isfile(path) or sha_file(path) != r["sha256"]:
            bad.append(r["file"])
    return bad


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC
    n = len(copy_all(src, ROOT))
    print(f"copied from {src}; wrote {SOURCES} ({n} rows); check -> {check(ROOT)}")
