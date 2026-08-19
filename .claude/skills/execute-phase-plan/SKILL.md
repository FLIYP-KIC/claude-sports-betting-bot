---
name: execute-phase-plan
description: Execute an NFL/MLB phase implementation plan task-by-task using a fresh implementer subagent plus two-stage review per task. Use when a plan document under docs/superpowers/plans/ is ready to implement. Handles the venv trap, the MLB isolation constraint, and the test-count contract.
---

# Execute a Phase Plan

Runs one implementation plan to completion: a fresh implementer per task, then
spec compliance, then code quality. Derived from `superpowers:subagent-driven-development`
and specialised for this repo's constraints and its cost ceiling.

## Before the first task

**1. Confirm the environment.** The venv lives in the MAIN checkout even when
you are in a worktree:

```bash
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

**2. Record the baseline test count.** The plan states a starting and an ending
count. Verify the start matches before touching anything:

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

If it disagrees with the plan, **stop and tell the user**. Do not proceed on a
plan whose premises are already wrong — two prior plans in this repo shipped
incorrect predictions, and the user has asked explicitly to hear about it when
reality and the plan disagree.

**3. Enumerate the tasks** so you extract each one's full text once:

```bash
python scripts/plan_task_diff.py <plan.md> --list
```

**4. Branch.** Never implement on `main`.

## Per task

```dot
digraph task {
  "Dispatch phase-implementer with FULL task text" [shape=box];
  "Status DONE?" [shape=diamond];
  "Handle BLOCKED / NEEDS_CONTEXT / concerns" [shape=box];
  "Run plan_task_diff.py --task N" [shape=box];
  "Dispatch phase-spec-reviewer WITH the diff output" [shape=box];
  "Spec compliant?" [shape=diamond];
  "Implementer fixes" [shape=box];
  "Dispatch phase-quality-reviewer" [shape=box];
  "Approved?" [shape=diamond];
  "Next task" [shape=doublecircle];

  "Dispatch phase-implementer with FULL task text" -> "Status DONE?";
  "Status DONE?" -> "Handle BLOCKED / NEEDS_CONTEXT / concerns" [label="no"];
  "Handle BLOCKED / NEEDS_CONTEXT / concerns" -> "Dispatch phase-implementer with FULL task text";
  "Status DONE?" -> "Run plan_task_diff.py --task N" [label="yes"];
  "Run plan_task_diff.py --task N" -> "Dispatch phase-spec-reviewer WITH the diff output";
  "Dispatch phase-spec-reviewer WITH the diff output" -> "Spec compliant?";
  "Spec compliant?" -> "Implementer fixes" [label="no"];
  "Implementer fixes" -> "Run plan_task_diff.py --task N";
  "Spec compliant?" -> "Dispatch phase-quality-reviewer" [label="yes"];
  "Dispatch phase-quality-reviewer" -> "Approved?";
  "Approved?" -> "Implementer fixes" [label="no"];
  "Approved?" -> "Next task" [label="yes"];
}
```

**Always run `plan_task_diff.py` before the spec reviewer and paste its output
into the reviewer's prompt.** This is what makes three-agent rigor affordable:
the reviewer stops reproducing `diff(1)` by hand — which cost ~120k tokens per
task in P1a — and spends its budget on whether a test was weakened and whether
a divergence was sanctioned.

Never run two implementers in parallel; they conflict.

## Giving the implementer what it needs

Paste the task's **full text** into the prompt. Never tell a subagent to go
read the plan file — you have it, and re-reading costs context it should spend
on the work.

Include every time:
- the worktree path, and the main-checkout venv path
- which paths are forbidden (`run_daily.py`, `analysis/`, `pipeline/odds.py`,
  `tracker/`) unless the task scopes them in
- the expected test count before and after this task
- the exact commit message
- scene-setting: what already landed, what comes next, why this task exists

## Handling implementer status

- **DONE** → proceed to the diff and spec review.
- **DONE_WITH_CONCERNS** → read the concerns first. Correctness or scope
  concerns get resolved before review; observations get noted and passed on.
- **NEEDS_CONTEXT** → supply what was missing and re-dispatch.
- **BLOCKED** → change something. More context, a more capable model, or a
  smaller task. If the plan itself is wrong, escalate to the user. Never
  re-dispatch unchanged.

## When the plan is wrong

Reality wins, and the user wants to hear about it. Plans in this repo have been
wrong about grep predictions, row counts, and — in P1a — about their own
prescribed fallback fix, which did not work either. When you hit this:

1. Do not silently work around it.
2. Do not adjust a test to fit.
3. Report what the plan predicted, what you measured, and what you did.

Record the correction in `MASTER_NOTES.md` under **Measured facts** so the next
plan is not written against the same wrong number.

## Finishing

1. Full suite — it must hit the plan's stated ending count exactly.
2. MLB isolation — both halves:
   ```bash
   python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
   git diff --stat origin/main...HEAD -- run_daily.py analysis/ pipeline/odds.py tracker/
   ```
   The diff must print nothing.
3. Any end-to-end verification the plan specifies, run for real.
4. Update `MASTER_NOTES.md`: a Decisions entry, any corrected Measured facts,
   deferred review findings under Deferred / Owed, and the Phase status row.
5. Open a PR that states plainly what shipped, where reality disagreed with the
   plan, which review findings were fixed and which were deferred, and what
   actions a human still has to take.

## Cost notes

Measured during P1a: a review agent averaged ~130k tokens, and the phase burned
~945k across three tasks before hitting a spend ceiling. Two things keep this
affordable without dropping rigor:

- **Precompute the diff.** The reviewer reads a result instead of producing it.
- **Pin models by role.** Implementers and spec review on `sonnet`; only the
  quality reviewer needs `opus`, because finding a latent null-handling bug by
  probing is genuinely the hardest job in the loop.

If the user is near a spend limit, say so and offer to drop to quality review
once per phase rather than per task — but make that their decision, not yours.
