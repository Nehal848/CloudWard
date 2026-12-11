"""CLI entry point to run a CloudWard cost check for a given date."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.app.handlers import check_handler
from burnwatch.app.server import write_static_dashboard


def format_report(result: dict) -> str:
    """Format check_handler output into a readable console report."""
    lines = [
        f"CloudWard Check | as_of={result['as_of']} | period={result['billing_period']} | run_id={result['run_id']}",
        "-" * 78,
    ]
    for proj in result["projects"]:
        fc = (
            f"${proj['forecast_spend']:.0f} ({proj['forecast_pct']:.0f}%)"
            if proj["forecast_spend"] is not None
            else "N/A"
        )
        drivers = ", ".join(
            f"{d['service']} ${d['amount']:.0f} ({d['share_pct']:.0f}%)"
            for d in proj["top_drivers"]
        )
        pct_str = f"{proj['pct_used']:>5.1f}%" if proj["pct_used"] is not None else "  N/A "
        lines.append(
            f"{proj['project_id']:<14} | ${proj['spend']:>6.2f} / ${proj['monthly_budget']:>6.0f} "
            f"({pct_str}) | fc: {fc:<14} | {proj['display_tier']:<15}"
        )
        lines.append(f"  drivers: {drivers}")

    unassigned = result["unassigned"]
    u_drivers = ", ".join(
        f"{d['service']} ${d['amount']:.0f}" for d in unassigned["top_drivers"]
    )
    lines.append("-" * 78)
    lines.append(f"unassigned     | ${unassigned['spend']:>6.2f} (no budget) | drivers: {u_drivers or 'none'}")

    if result["warnings"]:
        lines.append(f"CSV warnings ({len(result['warnings'])}): " + "; ".join(result["warnings"][:3]))

    m = result["metrics"]
    lines.append(
        f"Metrics: checked={m['checked']} alerts_sent={m['alerts_sent']} "
        f"suppressed={m['suppressed']} failed={m['failed']} unassigned_cost=${m['unassigned_cost']:.2f}"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CloudWard daily cost check")
    parser.add_argument("--as-of", default="2026-11-18", help="Evaluation date (YYYY-MM-DD)")
    parser.add_argument("--period", default="auto", help="Billing period (YYYY-MM or auto)")
    parser.add_argument("--inject-failure", default=None, help="Project ID to force failure for demo")
    args = parser.parse_args(argv)

    result = check_handler(
        {
            "as_of": args.as_of,
            "period": args.period,
            "inject_failure": args.inject_failure,
        }
    )
    write_static_dashboard(ROOT)
    print(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
