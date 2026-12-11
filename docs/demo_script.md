# BurnWatch 5-Step Demo Script

Run the entire demo in one command:

```bash
python scripts/demo.py
```

Or step-by-step:

1. **Nov 18 (Initial check)**: `python scripts/run_check.py --as-of 2026-11-18 --period auto`
   - `lab-ml` hits `CRIT (forecast)` at `$412 / $500` (82%), forecast `$687` (137%), top driver `EC2`.
   - `alerts_sent=3` (`lab-ml`, `research-hpc`, `student-api`), `unassigned_cost=$48.00`.
2. **Nov 18 (Re-run)**: `python scripts/run_check.py --as-of 2026-11-18 --period auto`
   - `alerts_sent=0 suppressed=3`.
3. **Nov 19 (Rising spend, same tier & #1 driver)**: `python scripts/run_check.py --as-of 2026-11-19 --period auto`
   - `alerts_sent=0 suppressed=3`.
4. **Nov 21 (Driver shift, same tier)**: `python scripts/run_check.py --as-of 2026-11-21 --period auto`
   - `research-hpc` #1 driver switches from `EC2` to `Data Transfer` while tier stays `WATCH`: `alerts_sent=0`, and its breach summary updates to `Data Transfer` without spamming a duplicate alert.
5. **Nov 22 (Actual breach)**: `python scripts/run_check.py --as-of 2026-11-22 --period auto`
   - `lab-ml` crosses 100% actual spend -> `CRIT`: `alerts_sent=1`.
