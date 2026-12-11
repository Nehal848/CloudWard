"""Local admin HTTP API and dashboard server (AWS: API Gateway + Cognito + Lambda)."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from burnwatch.config import API_TOKENS, get_project_root
from burnwatch.dashboard import DASHBOARD_HTML, write_static_dashboard
from burnwatch.handlers import check_handler, config_handler
from burnwatch.notifier import OutboxNotifier
from burnwatch.summary import SummaryWriter


def make_handler(base_dir: Path) -> type[BaseHTTPRequestHandler]:
    """Create a request handler class bound to `base_dir`."""

    class BurnWatchHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authenticate(self, require_write: bool = False) -> dict[str, str] | None:
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            identity = API_TOKENS.get(token)
            if identity is None:
                self._send_json(401, {"error": "Unauthorized: valid Bearer token required"})
                return None
            if require_write and identity["role"] != "FinOps":
                self._send_json(403, {"error": "Forbidden: FinOps role required"})
                return None
            return identity

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep server output clean during demos and tests

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/":
                self._send_html(200, DASHBOARD_HTML)
                return
            if path == "/api/health":
                self._send_json(200, {"status": "ok"})
                return

            if not self._authenticate(require_write=False):
                return

            if path == "/api/projects":
                latest_path = base_dir / "state" / "latest_status.json"
                if latest_path.exists():
                    data = json.loads(latest_path.read_text(encoding="utf-8"))
                else:
                    data = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": base_dir})
                self._send_json(200, data)
                return

            if path == "/api/budgets":
                resp = config_handler({"method": "GET", "base_dir": base_dir})
                self._send_json(resp["statusCode"], resp["body"])
                return

            if path == "/api/alerts":
                alerts = OutboxNotifier(base_dir / "outbox").list_alerts()
                self._send_json(200, {"alerts": alerts})
                return

            if path.startswith("/api/summaries/"):
                summary_id = path.removeprefix("/api/summaries/")
                summary = SummaryWriter(base_dir / "summaries").read(summary_id)
                if summary is None:
                    self._send_json(404, {"error": f"Summary not found: {summary_id}"})
                    return
                self._send_json(200, summary)
                return

            self._send_json(404, {"error": "Not found"})

        def do_PUT(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/budgets/"):
                self._send_json(404, {"error": "Not found"})
                return

            identity = self._authenticate(require_write=True)
            if not identity:
                return

            project_id = parsed.path.removeprefix("/api/budgets/")
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                body = json.loads(raw_body)
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON body"})
                return

            resp = config_handler(
                {
                    "method": "PUT",
                    "project_id": project_id,
                    "body": body,
                    "actor": identity["user"],
                    "base_dir": base_dir,
                }
            )
            self._send_json(resp["statusCode"], resp["body"])

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/run-check":
                self._send_json(404, {"error": "Not found"})
                return

            if not self._authenticate(require_write=True):
                return

            qs = parse_qs(parsed.query)
            as_of = qs.get("as_of", ["2026-11-18"])[0]
            try:
                result = check_handler({"as_of": as_of, "period": "auto", "base_dir": base_dir})
                write_static_dashboard(base_dir)
                self._send_json(200, result)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})

    return BurnWatchHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    base_dir: Path | None = None,
) -> ThreadingHTTPServer:
    """Instantiate a ThreadingHTTPServer for BurnWatch."""
    root = Path(base_dir) if base_dir is not None else get_project_root()
    return ThreadingHTTPServer((host, port), make_handler(root))
