"""Mirror the irreplaceable NFL snapshot store to iCloud Drive.

WHAT IS AND IS NOT IRREPLACEABLE. The store has two halves and they are not
equally precious:

    data/nfl/raw/        OUR OWN point-in-time snapshots. nflverse serves only
                         current state and The Odds API only the current board,
                         so a lost day here cannot be re-fetched at any price.
                         This is the entire reason P1a, P1a-2 and P2b-0 exist.

    data/nfl/backfill/   Historical FINAL-state, pulled from nflverse. Larger
                         (23 MB vs 5 MB) but fully re-creatable with
                         `python scripts/nfl_backfill.py`. Deliberately NOT
                         mirrored — backing up what can be rebuilt buys nothing.

Measured 2026-08-21: `tmutil destinationinfo` reported no Time Machine
destination, so the archive existed on exactly one disk with zero backup.

WHY A VERIFY STEP. A backup that silently fails is worse than none, because it
converts a known risk into an assumed safety. This repo's recurring failure is
precisely that shape — a job dying with no output, a plist drifting unnoticed,
a report saying "ok" while capturing the wrong data. So this counts files and
bytes on both sides afterwards and exits non-zero on any mismatch.

    python scripts/backup_nfl_store.py
    python scripts/backup_nfl_store.py --dry-run
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCE = PROJECT_ROOT / "data" / "nfl" / "raw"
DEST = (
    Path.home()
    / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    / "amilli-nfl-store" / "raw"
)


def _tally(root: Path) -> tuple[int, int]:
    """(file count, total bytes) of the parquet files under ``root``."""
    files = list(root.rglob("*.parquet")) if root.exists() else []
    return len(files), sum(f.stat().st_size for f in files)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="show what rsync would copy, change nothing")
    args = ap.parse_args()

    # UTC: this repo's dates cross the store boundary and a local clock has
    # already caused three silent bugs. See tests/test_nfl_utc_discipline.py.
    now = datetime.now(timezone.utc)
    print(f"[nfl-backup] {now.isoformat(timespec='seconds')}")

    if not SOURCE.exists():
        print(f"  nothing to back up — {SOURCE} does not exist")
        return 0

    src_files, src_bytes = _tally(SOURCE)
    print(f"  source: {src_files} parquet files, {src_bytes / 1e6:.1f} MB")

    if not DEST.parent.parent.exists():
        print(f"  ERROR: iCloud Drive not found at {DEST.parent.parent}")
        print("  Enable iCloud Drive, or change DEST in this script.")
        return 1

    DEST.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-a", "--itemize-changes"]
    if args.dry_run:
        cmd.append("--dry-run")
    # Trailing slashes: copy the CONTENTS of raw/ into the mirror, not raw/
    # nested inside itself on every run.
    cmd += [f"{SOURCE}/", f"{DEST}/"]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  ERROR: rsync failed ({result.returncode})\n{result.stderr}")
        return 1

    changed = [ln for ln in result.stdout.splitlines() if ln.strip()]
    print(f"  {'would copy' if args.dry_run else 'copied'}: {len(changed)} item(s)")

    if args.dry_run:
        return 0

    # Verify rather than assume. An unverified backup is a belief, not a backup.
    dst_files, dst_bytes = _tally(DEST)
    print(f"  mirror: {dst_files} parquet files, {dst_bytes / 1e6:.1f} MB")
    if (dst_files, dst_bytes) != (src_files, src_bytes):
        print("  ERROR: mirror does not match source — "
              f"files {src_files}->{dst_files}, bytes {src_bytes}->{dst_bytes}")
        return 1

    print(f"  verified: mirror matches source exactly -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
