"""Entry point for `python -m burnwatch`."""

from __future__ import annotations

import argparse
import sys

from burnwatch.app.handlers import check_handler
from burnwatch.app.server import create_server, write_static_dashboard
from burnwatch.config import get_project_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="burnwatch", description="BurnWatch CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    check_p = sub.add_parser("check", help="Run daily cost check")
    check_p.add_argument("--as-of", default="2026-11-18")
    check_p.add_argument("--period", default="auto")
    check_p.add_argument("--inject-failure", default=None)

    serve_p = sub.add_parser("serve", help="Start local admin server")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8080)

    args = parser.parse_args(argv)
    root = get_project_root()

    if args.command == "check":
        res = check_handler(
            {"as_of": args.as_of, "period": args.period, "inject_failure": args.inject_failure}
        )
        write_static_dashboard(root)
        m = res["metrics"]
        print(
            f"Metrics: checked={m['checked']} alerts_sent={m['alerts_sent']} "
            f"suppressed={m['suppressed']} failed={m['failed']} unassigned_cost=${m['unassigned_cost']:.2f}"
        )
        return 0

    if args.command == "serve":
        write_static_dashboard(root)
        srv = create_server(host=args.host, port=args.port, base_dir=root)
        print(f"BurnWatch server listening on http://{args.host}:{args.port}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
