"""Compare the launchd jobs PRODUCTION is running against the ones committed here.

WHY THIS EXISTS. tests/test_launchd_plists.py validates the plists in the repo:
that they parse, that their log paths dodge the TCC trap, that their
entrypoints exist. It says nothing about whether the machine is running them.

Those are different questions, and the gap is silent. Found 2026-08-21:
com.amilli.digest-noon was retimed 09:00 -> 11:00 and merged, but the
installed copy still fired at 09:00. The repo said one thing and production
did another for as long as nobody looked.

Every plist in this repo is deliberately committed-but-not-installed —
installing is a production change for a human. That policy only works if the
gap between committed and installed is VISIBLE, which is what this reports.

    python scripts/check_launchd_drift.py

Exit 0 when everything committed is installed and identical, 1 otherwise.
"""
from __future__ import annotations

import plistlib
import sys
from pathlib import Path

REPO_PLISTS = Path(__file__).resolve().parent / "launchd"
INSTALLED = Path.home() / "Library" / "LaunchAgents"

# The keys that actually change behaviour. Comments and formatting differ
# freely; a mismatch in any of these means production does something else.
SIGNIFICANT = ("Label", "ProgramArguments", "WorkingDirectory",
               "StartCalendarInterval", "StandardOutPath", "StandardErrorPath")


def _significant(path: Path) -> dict:
    data = plistlib.load(path.open("rb"))
    return {k: data.get(k) for k in SIGNIFICANT}


def _schedule(spec) -> str:
    if isinstance(spec, dict):
        return f"{spec.get('Hour', '?'):02}:{spec.get('Minute', 0):02}"
    if isinstance(spec, list):
        return ", ".join(_schedule(s) for s in spec)
    return str(spec)


def main() -> int:
    if not REPO_PLISTS.is_dir():
        print(f"no plists at {REPO_PLISTS}", file=sys.stderr)
        return 1

    drifted, missing, ok = [], [], []
    for repo_plist in sorted(REPO_PLISTS.glob("*.plist")):
        want = _significant(repo_plist)
        label = want["Label"]
        live_path = INSTALLED / f"{label}.plist"

        if not live_path.exists():
            missing.append((label, _schedule(want["StartCalendarInterval"])))
            continue

        got = _significant(live_path)
        diffs = [k for k in SIGNIFICANT if want[k] != got[k]]
        if diffs:
            drifted.append((label, want, got, diffs))
        else:
            ok.append((label, _schedule(want["StartCalendarInterval"])))

    print("[launchd-drift] committed vs installed\n")
    for label, when in ok:
        print(f"  ok        {label:<30} {when}")
    for label, when in missing:
        print(f"  NOT INSTALLED  {label:<25} {when}  (committed, awaiting a human)")
    for label, want, got, diffs in drifted:
        print(f"  DRIFTED   {label:<30} production differs from the repo")
        for k in diffs:
            if k == "StartCalendarInterval":
                print(f"      {k}: repo={_schedule(want[k])}  live={_schedule(got[k])}")
            else:
                print(f"      {k}:\n        repo={want[k]}\n        live={got[k]}")

    print()
    if drifted:
        print(f"[launchd-drift] {len(drifted)} job(s) DRIFTED — production is not "
              "running what this repo says. Reinstall them, or change the repo to "
              "match if the live version is the intended one.")
    if missing:
        print(f"[launchd-drift] {len(missing)} job(s) committed but not installed. "
              "That is the default policy here; install when you mean to.")
    if not drifted and not missing:
        print("[launchd-drift] production matches the repo exactly.")
    return 1 if (drifted or missing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
