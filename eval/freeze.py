"""Frozen evaluation sets: a SHA-256 manifest and a check that fails if any gold set changes.

    python -m eval.freeze            # check (exit code 1 if a set changed); also run by pytest
    python -m eval.freeze --write    # rewrite the manifest: only for a deliberate, documented change

What this proves, and what it does not (see docs/05_evaluation_report.md, "Frozen evaluation set"):
the manifest was added on 26 Nov 2026, after the agent was built, and the git tag `eval-set-frozen-v1`
marks the commit that added it.
They prove the gold sets have not changed since that date, and any later change fails the tests and
shows up in git. They do not prove the sets were frozen before the agent code was written: the Week-1
set first entered this repository in the same commit as the agent (e0f9fee, 24 Nov 2026).
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "eval_set.lock.json"
SETS = ("eval_set.jsonl", "eval_set_incidents.jsonl", "eval_set_portal.jsonl")


def digest(path):
    """SHA-256 of the file with line endings normalised, so a Windows checkout (CRLF) hashes the same."""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    items = sum(1 for line in data.decode("utf-8").splitlines() if line.strip())
    return {"sha256": hashlib.sha256(data).hexdigest(), "items": items}


def check():
    """List of problems; empty when every frozen set matches the manifest."""
    if not MANIFEST.exists():
        return [f"{MANIFEST.name} is missing"]
    frozen = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    problems = []
    for name, want in frozen.items():
        path = HERE / name
        if not path.exists():
            problems.append(f"{name} is missing")
            continue
        got = digest(path)
        if got["sha256"] != want["sha256"]:
            problems.append(f"{name} changed ({want['items']} items frozen, {got['items']} now; sha256 {got['sha256'][:12]} != {want['sha256'][:12]})")
    return problems


def write():
    MANIFEST.write_text(json.dumps({
        "note": "SHA-256 of each gold evaluation set. Checked by `python -m eval.freeze` and by the test suite. "
                "Added on 2026-11-26, after the agent was built: it proves the sets are unchanged from that date on, "
                "not that they were frozen before the agent code was written.",
        "frozen_on": "2026-11-26",
        "first_committed": {"eval_set.jsonl": "e0f9fee (2026-11-24, together with the agent code)"},
        "files": {name: digest(HERE / name) for name in SETS},
    }, indent=2) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="rewrite the manifest (deliberate change only)")
    args = ap.parse_args()
    if args.write:
        write()
        print(f"wrote {MANIFEST.name}")
        return
    problems = check()
    for p in problems:
        print("CHANGED:", p)
    if not problems:
        print("all evaluation sets match", MANIFEST.name)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
