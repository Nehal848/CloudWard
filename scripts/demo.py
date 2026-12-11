"""Run the full 5-step BurnWatch demo sequence in one command."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.app.handlers import check_handler
from burnwatch.app.server import write_static_dashboard
from run_check import format_report


def main() -> int:
    outputs_dir = ROOT / "outputs"
    if outputs_dir.exists():
        shutil.rmtree(outputs_dir)

    steps = [
        ("Step 1: Nov 18 initial check", "2026-11-18"),
        ("Step 2: Nov 18 re-run (dedup)", "2026-11-18"),
        ("Step 3: Nov 19 rising spend (same tier & #1 driver)", "2026-11-19"),
        ("Step 4: Nov 21 driver shift (EC2 -> Data Transfer, summary updates, no alert)", "2026-11-21"),
        ("Step 5: Nov 22 actual breach (lab-ml crosses 100%)", "2026-11-22"),
    ]
    for title, as_of in steps:
        print(f"\n=== {title} ===")
        res = check_handler({"as_of": as_of, "period": "auto", "base_dir": ROOT})
        write_static_dashboard(ROOT)
        print(format_report(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
