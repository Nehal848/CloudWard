"""CLI entry point to start the local CloudWard admin API and dashboard server."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.app.server import create_server, write_static_dashboard


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start CloudWard local admin server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8080, help="Bind port")
    args = parser.parse_args(argv)

    write_static_dashboard(ROOT)
    server = create_server(host=args.host, port=args.port, base_dir=ROOT)
    print(f"CloudWard server listening on http://{args.host}:{args.port}")
    print("Tokens: finops-token (FinOps read/write), viewer-token (Viewer read-only)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down CloudWard server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
