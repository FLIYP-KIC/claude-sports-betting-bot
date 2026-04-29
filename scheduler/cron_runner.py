"""
APScheduler-based automation.

Run once as a background process — picks execute at 8:00 AM ET every day.

Usage:
  python scheduler/cron_runner.py
"""
import sys
import logging
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
PYTHON = sys.executable

scheduler = BlockingScheduler(timezone="America/New_York")


@scheduler.scheduled_job(CronTrigger(hour=8, minute=0, day_of_week="mon-sun"))
def run_daily_picks():
    log.info("Starting daily picks pipeline...")
    result = subprocess.run(
        [PYTHON, "run_daily.py"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    if result.returncode == 0:
        log.info("Daily picks completed successfully.")
        for line in result.stdout.strip().splitlines():
            log.info("  " + line)
    else:
        log.error("Daily picks FAILED:")
        for line in result.stderr.strip().splitlines():
            log.error("  " + line)


if __name__ == "__main__":
    log.info("Scheduler started — daily picks will run at 8:00 AM ET.")
    log.info(f"Python: {PYTHON}")
    log.info(f"Root:   {ROOT}")
    log.info("Press Ctrl+C to stop.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Scheduler stopped.")
