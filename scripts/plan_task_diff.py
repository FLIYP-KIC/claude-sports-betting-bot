"""Diff a plan task's verbatim code blocks against the working tree.

Our implementation plans embed the exact intended contents of each file as a
fenced code block introduced by a `# path/to/file.py` first line. That makes
spec compliance a mechanical question, and this answers it deterministically.

WHY THIS EXISTS
---------------
During P1a every spec-compliance reviewer independently wrote the plan's code
block to a scratch file and ran `diff`, then reported "byte-for-byte
identical." That is ~120k tokens of frontier model per task spent reproducing
`diff(1)`. Worse, it is spent *unreliably* — a model can miscount whitespace;
this cannot.

So the script does the mechanical half and the reviewer reads its output. The
reviewer's budget then goes where judgment is actually required: was a test
weakened, is a divergence the one the plan pre-authorized, did the implementer
quietly add scope. Those are the checks that found real problems in P1a; the
diffing was not.

    python scripts/plan_task_diff.py <plan.md> --task 2
    python scripts/plan_task_diff.py <plan.md> --task 2 --root ../other-tree
    python scripts/plan_task_diff.py <plan.md> --list

Exit codes: 0 all blocks match, 1 at least one differs or is missing,
2 the plan could not be parsed as expected.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

# A task heading looks like "## Task 3: nflverse loader wrappers".
TASK_HEADING = re.compile(r"^##\s+Task\s+(\d+[a-z]?)\s*[:—-]\s*(.+?)\s*$", re.M)

# A fenced block whose first line names a file, e.g. "# pipeline/nfl/tiers.py".
# The language tag is optional so ```python and bare ``` both work.
FENCED = re.compile(
    r"^```[a-zA-Z0-9_+-]*\n"      # opening fence
    r"(#\s*(?P<path>[\w./-]+\.(?:py|toml|cfg|ini|txt|json|md))\s*\n)"  # path line
    r"(?P<body>.*?)"
    r"^```\s*$",                   # closing fence
    re.M | re.S,
)


def split_tasks(plan_text: str) -> dict[str, tuple[str, str]]:
    """task id -> (title, section text). Preserves plan order."""
    marks = list(TASK_HEADING.finditer(plan_text))
    out: dict[str, tuple[str, str]] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(plan_text)
        out[m.group(1)] = (m.group(2), plan_text[m.start():end])
    return out


def blocks_in(section: str) -> list[tuple[str, str]]:
    """(declared path, body) for every file-declaring fenced block.

    The path comment is part of the plan's prose, not of the intended file
    contents, so it is stripped — implementations are not expected to carry it.
    """
    return [(m.group("path"), m.group("body")) for m in FENCED.finditer(section)]


def compare(expected: str, actual_path: Path) -> tuple[bool, str]:
    if not actual_path.exists():
        return False, f"    MISSING: {actual_path} does not exist"

    actual = actual_path.read_text()
    # Compare on stripped trailing whitespace per line; a plan block and a real
    # file legitimately differ on the final newline alone.
    exp_lines = [ln.rstrip() for ln in expected.rstrip().splitlines()]
    act_lines = [ln.rstrip() for ln in actual.rstrip().splitlines()]
    if exp_lines == act_lines:
        return True, ""

    diff = difflib.unified_diff(
        exp_lines, act_lines,
        fromfile=f"PLAN says {actual_path.name}",
        tofile=f"TREE has {actual_path.name}",
        lineterm="", n=2,
    )
    return False, "\n".join(f"    {ln}" for ln in diff)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("plan", type=Path, help="path to the plan markdown")
    ap.add_argument("--task", help="task id to check (e.g. 2)")
    ap.add_argument("--root", type=Path, default=Path.cwd(),
                    help="tree to compare against (default: cwd)")
    ap.add_argument("--list", action="store_true", dest="list_tasks",
                    help="list the tasks the plan declares and exit")
    args = ap.parse_args()

    if not args.plan.exists():
        print(f"plan not found: {args.plan}", file=sys.stderr)
        return 2

    tasks = split_tasks(args.plan.read_text())
    if not tasks:
        print(f"no '## Task N: ...' headings found in {args.plan}", file=sys.stderr)
        return 2

    if args.list_tasks:
        for tid, (title, section) in tasks.items():
            paths = ", ".join(p for p, _ in blocks_in(section)) or "(no code blocks)"
            print(f"  Task {tid}: {title}\n      {paths}")
        return 0

    if not args.task:
        print("need --task or --list", file=sys.stderr)
        return 2
    if args.task not in tasks:
        print(f"no Task {args.task}; plan has: {', '.join(tasks)}", file=sys.stderr)
        return 2

    title, section = tasks[args.task]
    blocks = blocks_in(section)
    print(f"[plan-diff] Task {args.task}: {title}")
    print(f"[plan-diff] {len(blocks)} file block(s) declared, comparing against {args.root}\n")

    if not blocks:
        print("  no file-declaring code blocks — nothing mechanical to check.")
        print("  The reviewer must verify this task entirely by judgment.")
        return 0

    failures = 0
    for path, body in blocks:
        ok, detail = compare(body, args.root / path)
        if ok:
            print(f"  MATCH     {path}")
        else:
            failures += 1
            print(f"  DIFFERS   {path}")
            print(detail)

    print()
    if failures:
        print(f"[plan-diff] {failures} of {len(blocks)} block(s) differ from the plan.")
        print("[plan-diff] A divergence is not automatically wrong — the plan may have")
        print("[plan-diff] pre-authorized it. That judgment is the reviewer's job.")
        return 1

    print(f"[plan-diff] all {len(blocks)} block(s) match the plan verbatim.")
    print("[plan-diff] Mechanical check done. Reviewer: spend your budget on whether")
    print("[plan-diff] tests were weakened, scope was added, or the plan itself is wrong.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
