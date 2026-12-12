"""Local admin HTTP API and dashboard server (AWS: API Gateway + Cognito + Lambda)."""

from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import parse_qs, urlparse

from burnwatch.adapters.local.notifier_outbox import OutboxNotifier
from burnwatch.adapters.local.rules_json import JsonRuleStore
from burnwatch.adapters.local.summary_files import FileSummaryWriter
from burnwatch.app.handlers import _apply_live_rec_statuses, check_handler, config_handler
from burnwatch.config import API_TOKENS, get_project_root

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
DIST_DIR = get_project_root() / "frontend" / "dist"

_EXPLICIT_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".eot": "application/vnd.ms-fontobject",
    ".map": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


def _guess_content_type(file_path: Path) -> str:
    """Return a deterministic HTTP Content-Type for static dashboard assets."""
    ext = file_path.suffix.lower()
    if ext in _EXPLICIT_MIME_TYPES:
        return _EXPLICIT_MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(str(file_path))
    if guessed:
        if guessed.startswith("text/") or guessed in ("application/javascript", "application/json"):
            return f"{guessed}; charset=utf-8"
        return guessed
    return "application/octet-stream"


def write_static_dashboard(base_dir: Path) -> Path:
    """Write a self-contained static copy of the dashboard to outputs/dashboard/index.html."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    bundled = html.replace('<link rel="stylesheet" href="/styles.css">', f"<style>\n{css}\n</style>")
    bundled = bundled.replace('<script src="/app.js"></script>', f"<script>\n{js}\n</script>")

    out_path = Path(base_dir) / "outputs" / "dashboard" / "index.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(bundled, encoding="utf-8")
    return out_path


def make_handler(base_dir: Path) -> type[BaseHTTPRequestHandler]:
    """Create a request handler class bound to `base_dir`."""

    class CloudWardHandler(BaseHTTPRequestHandler):
        def _write_safe(self, body: bytes) -> None:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def handle(self) -> None:
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self._write_safe(body)

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self._write_safe(body)

        def _send_text(self, status: int, content_type: str, text: str) -> None:
            self._send_bytes(status, content_type, text.encode("utf-8"))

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
            return

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/health":
                self._send_json(200, {"status": "ok"})
                return

            if not path.startswith("/api/"):
                if path in ("/legacy", "/legacy/"):
                    self._send_text(200, "text/html; charset=utf-8", (WEB_DIR / "index.html").read_text(encoding="utf-8"))
                    return

                dist_index = DIST_DIR / "index.html"
                if dist_index.is_file():
                    if path not in ("/", "/index.html"):
                        rel = path.lstrip("/")
                        dist_root = DIST_DIR.resolve()
                        asset_path = (dist_root / rel).resolve()
                        if dist_root in asset_path.parents and asset_path.is_file():
                            self._send_bytes(200, _guess_content_type(asset_path), asset_path.read_bytes())
                            return
                        # Keep legacy vanilla assets reachable while migrating
                        if path == "/styles.css":
                            self._send_text(200, "text/css; charset=utf-8", (WEB_DIR / "styles.css").read_text(encoding="utf-8"))
                            return
                        if path == "/app.js":
                            self._send_text(200, "application/javascript; charset=utf-8", (WEB_DIR / "app.js").read_text(encoding="utf-8"))
                            return
                        if path == "/config.json":
                            self._send_json(200, {"mode": "local", "apiBaseUrl": ""})
                            return
                        if path.startswith("/assets/") or PurePosixPath(path).suffix != "":
                            self._send_json(404, {"error": "Not found"})
                            return
                    self._send_bytes(200, "text/html; charset=utf-8", dist_index.read_bytes())
                    return

                if path == "/config.json":
                    self._send_json(200, {"mode": "local", "apiBaseUrl": ""})
                    return
                if path == "/":
                    self._send_text(200, "text/html; charset=utf-8", (WEB_DIR / "index.html").read_text(encoding="utf-8"))
                    return
                if path == "/styles.css":
                    self._send_text(200, "text/css; charset=utf-8", (WEB_DIR / "styles.css").read_text(encoding="utf-8"))
                    return
                if path == "/app.js":
                    self._send_text(200, "application/javascript; charset=utf-8", (WEB_DIR / "app.js").read_text(encoding="utf-8"))
                    return
                self._send_json(404, {"error": "Not found"})
                return

            if not self._authenticate(require_write=False):
                return

            outputs_dir = base_dir / "outputs"
            if path == "/api/projects":
                latest_path = outputs_dir / "latest_status.json"
                data = (
                    json.loads(latest_path.read_text(encoding="utf-8"))
                    if latest_path.exists()
                    else check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": base_dir})
                )
                data = _apply_live_rec_statuses(data, JsonRuleStore(base_dir / "data" / "budgets.json"))
                self._send_json(200, data)
                return
            if path == "/api/anomalies":
                latest_path = outputs_dir / "latest_status.json"
                latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
                history = FileSummaryWriter(outputs_dir / "summaries").read_anomaly_history()
                self._send_json(200, {"current": latest.get("anomalies", {}), "history": history})
                return
            if path == "/api/recommendations":
                latest_path = outputs_dir / "latest_status.json"
                data = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
                data = _apply_live_rec_statuses(data, JsonRuleStore(base_dir / "data" / "budgets.json"))
                self._send_json(200, {"recommendations": data.get("recommendations", [])})
                return
            if path == "/api/budgets":
                resp = config_handler({"method": "GET", "base_dir": base_dir})
                self._send_json(resp["statusCode"], resp["body"])
                return
            if path == "/api/alerts":
                self._send_json(200, {"alerts": OutboxNotifier(outputs_dir / "outbox").list_alerts()})
                return
            if path.startswith("/api/summaries/"):
                summary_id = path.removeprefix("/api/summaries/")
                summary = FileSummaryWriter(outputs_dir / "summaries").read(summary_id)
                if summary is None:
                    self._send_json(404, {"error": f"Summary not found: {summary_id}"})
                    return
                self._send_json(200, summary)
                return
            self._send_json(404, {"error": "Not found"})

        def do_PUT(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path.startswith("/api/recommendations/"):
                identity = self._authenticate(require_write=True)
                if not identity:
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                try:
                    body = json.loads(raw_body)
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON body"})
                    return
                rec_id = path.removeprefix("/api/recommendations/")
                try:
                    updated = JsonRuleStore(base_dir / "data" / "budgets.json").update_recommendation_status(
                        rec_id,
                        str(body.get("status", "")),
                        identity["user"],
                        str(body.get("note", "")),
                    )
                    self._send_json(200, updated)
                except ValueError as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if not path.startswith("/api/budgets/"):
                self._send_json(404, {"error": "Not found"})
                return
            identity = self._authenticate(require_write=True)
            if not identity:
                return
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
                    "project_id": path.removeprefix("/api/budgets/"),
                    "body": body,
                    "actor": identity["user"],
                    "base_dir": base_dir,
                }
            )
            self._send_json(resp["statusCode"], resp["body"])

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/budgets":
                identity = self._authenticate(require_write=True)
                if not identity:
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                try:
                    body = json.loads(raw_body)
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON body"})
                    return
                resp = config_handler(
                    {
                        "method": "POST",
                        "body": body,
                        "actor": identity["user"],
                        "base_dir": base_dir,
                    }
                )
                self._send_json(resp["statusCode"], resp["body"])
                return
            if parsed.path != "/api/run-check":
                self._send_json(404, {"error": "Not found"})
                return
            if not self._authenticate(require_write=True):
                return
            as_of = parse_qs(parsed.query).get("as_of", ["2026-11-18"])[0]
            try:
                result = check_handler({"as_of": as_of, "period": "auto", "base_dir": base_dir})
                write_static_dashboard(base_dir)
                self._send_json(200, result)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})

    return CloudWardHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    base_dir: Path | None = None,
) -> ThreadingHTTPServer:
    """Instantiate a ThreadingHTTPServer for CloudWard."""
    root = Path(base_dir) if base_dir is not None else get_project_root()
    return ThreadingHTTPServer((host, port), make_handler(root))
