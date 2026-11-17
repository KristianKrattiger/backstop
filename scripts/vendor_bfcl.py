"""Extract the BFCL v4 multi_turn miss_func / miss_param sets from the vendored wheel into
adapters/bfcl/vendor/bfcl/data/sets/, then write adapters/bfcl/SOURCES.md listing every file under
adapters/bfcl with its source, commit and sha256 (CRLF normalized to LF, as in Study 3's hashes.py,
so hashes survive git line-ending conversion). Idempotent; run from anywhere:
  python scripts/vendor_bfcl.py"""
import glob
import hashlib
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BFCL = os.path.join(ROOT, "adapters", "bfcl")
SETS = os.path.join(BFCL, "vendor", "bfcl", "data", "sets")
WHEEL_GLOB = os.path.join(BFCL, "vendor", "_dl", "bfcl_eval-*.whl")
COMMIT = "558f2e0"
LATCH_PREFIX = "study3/"  # copied files keep their path under study3/ in the Latch repo
SETS_SRC = {  # output name -> member of the wheel
    "miss_func_questions.json": "bfcl_eval/data/BFCL_v4_multi_turn_miss_func.json",
    "miss_param_questions.json": "bfcl_eval/data/BFCL_v4_multi_turn_miss_param.json",
    "miss_func_answers.json": "bfcl_eval/data/possible_answer/BFCL_v4_multi_turn_miss_func.json",
    "miss_param_answers.json": "bfcl_eval/data/possible_answer/BFCL_v4_multi_turn_miss_param.json",
}


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def extract_sets():
    wheel = glob.glob(WHEEL_GLOB)[0]
    os.makedirs(SETS, exist_ok=True)
    with zipfile.ZipFile(wheel) as zf:
        for name, member in SETS_SRC.items():
            with open(os.path.join(SETS, name), "wb") as f:
                f.write(zf.read(member))
    return os.path.basename(wheel)


def files():
    out = []
    for d, dirs, names in os.walk(BFCL):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for n in sorted(names):
            rel = os.path.relpath(os.path.join(d, n), BFCL).replace(os.sep, "/")
            if rel != "SOURCES.md":
                out.append(rel)
    return sorted(out)


def source_of(rel, wheel_name):
    prefix = "vendor/bfcl/data/sets/"
    if rel.startswith(prefix):
        return f"{wheel_name}!{SETS_SRC[rel[len(prefix):]]}"
    return LATCH_PREFIX + rel


def write_sources(wheel_name):
    lines = [
        "# Vendored BFCL adapter sources",
        "",
        f"Copied unchanged from the Latch repo, `study3/` at commit `{COMMIT}`, except `vendor/bfcl/data/sets/*`,",
        "which `scripts/vendor_bfcl.py` extracts from the vendored `bfcl-eval` wheel (BFCL v4 multi_turn, Apache-2.0).",
        "`study3/vendor/` is gitignored in Latch, so those files were copied from its working tree.",
        "sha256 is computed on bytes with CRLF replaced by LF. Regenerate with `python scripts/vendor_bfcl.py`.",
        "",
        "| file (under adapters/bfcl/) | source | commit | sha256 |",
        "| --- | --- | --- | --- |",
    ]
    for rel in files():
        lines.append(f"| `{rel}` | `{source_of(rel, wheel_name)}` | {COMMIT} | {sha(os.path.join(BFCL, rel))} |")
    with open(os.path.join(BFCL, "SOURCES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return len(lines) - 9


if __name__ == "__main__":
    n = write_sources(extract_sets())
    print(f"wrote {SETS} and SOURCES.md ({n} files)")
