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
#
# An optional parenthesised mode follows the path:
#   (fragment) — the body must appear verbatim SOMEWHERE in the file, rather
#                than being the whole file. Plans that edit an existing file
#                specify fragments; only plans creating new files can give
#                whole contents. Anything else in the parens is prose and is
#                ignored, so "(APPEND — leave existing tests alone)" reads as a
#                fragment too.
FENCED = re.compile(
    r"^```[a-zA-Z0-9_+-]*\n"      # opening fence
    r"#[ \t]*(?P<path>[\w./-]+\.(?:py|toml|cfg|ini|txt|json|md))"  # path
    r"(?P<mode>[ \t]*\([^)\n]*\))?[ \t]*\n"                        # optional mode
    r"(?P<body>.*?)"
    r"^```\s*$",                   # closing fence
    re.M | re.S,
)

# Modes that mean "this is part of the file", not "this is the file".
FRAGMENT_HINTS = ("fragment", "append", "partial", "excerpt", "add", "replace")


def split_tasks(plan_text: str) -> dict[str, tuple[str, str]]:
    """task id -> (title, section text). Preserves plan order."""
    marks = list(TASK_HEADING.finditer(plan_text))
    out: dict[str, tuple[str, str]] = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(plan_text)
        out[m.group(1)] = (m.group(2), plan_text[m.start():end])
    return out


def blocks_in(section: str) -> list[tuple[str, str, bool]]:
    """(declared path, body, is_fragment) for every file-declaring block.

    The path comment is part of the plan's prose, not of the intended file
    contents, so it is stripped — implementations are not expected to carry it.
    """
    out = []
    for m in FENCED.finditer(section):
        mode = (m.group("mode") or "").lower()
        is_fragment = any(h in mode for h in FRAGMENT_HINTS)
        out.append((m.group("path"), m.group("body"), is_fragment))
    return out


def _norm(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.rstrip().splitlines()]


def compare(expected: str, actual_path: Path, is_fragment: bool) -> tuple[bool, str]:
    if not actual_path.exists():
        return False, f"    MISSING: {actual_path} does not exist"

    actual = actual_path.read_text()

    if is_fragment:
        exp, act = _norm(expected), _norm(actual)
        if not exp:
            return True, ""
        # Does the fragment appear verbatim as a contiguous run of lines?
        for i in range(len(act) - len(exp) + 1):
            if act[i:i + len(exp)] == exp:
                return True, ""
        # Not found — show what the closest run looks like so the reviewer can
        # see whether it is a real divergence or just moved.
        best, best_i = 0.0, 0
        for i in range(max(1, len(act) - len(exp) + 1)):
            window = act[i:i + len(exp)]
            score = difflib.SequenceMatcher(None, exp, window).ratio()
            if score > best:
                best, best_i = score, i
        diff = difflib.unified_diff(
            exp, act[best_i:best_i + len(exp)],
            fromfile=f"PLAN fragment for {actual_path.name}",
            tofile=f"TREE closest run (line {best_i + 1}, {best:.0%} similar)",
            lineterm="", n=2,
        )
        return False, "\n".join(f"    {ln}" for ln in diff)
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
            paths = ", ".join(
                f"{p}{' [fragment]' if frag else ''}" for p, _, frag in blocks_in(section)
            ) or "(no file-declaring code blocks)"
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
    for path, body, is_fragment in blocks:
        ok, detail = compare(body, args.root / path, is_fragment)
        kind = "fragment" if is_fragment else "whole file"
        if ok:
            print(f"  MATCH     {path}  ({kind})")
        else:
            failures += 1
            print(f"  DIFFERS   {path}  ({kind})")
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
