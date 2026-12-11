"""Unit and integration tests for the BurnWatch HTTP handler and RBAC."""

from __future__ import annotations

import io
import json
import shutil
from email.message import Message
from pathlib import Path
from typing import Any

from burnwatch.config import get_project_root
from burnwatch.server import make_handler


def _dispatch(
    handler_cls: type,
    method: str,
    path: str,
    token: str | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[int, str, Any]:
    """Invoke BaseHTTPRequestHandler subclass in-memory without binding a TCP socket."""
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = Message()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(raw_body))

    out_buf = io.BytesIO()
    status_holder = {"code": 0}
    content_type_holder = {"value": ""}

    handler = handler_cls.__new__(handler_cls)
    handler.path = path
    handler.headers = headers
    handler.rfile = io.BytesIO(raw_body)
    handler.wfile = out_buf
    handler.request_version = "HTTP/1.1"
    handler.command = method

    def fake_send_response(code: int, message: str | None = None) -> None:
        status_holder["code"] = code

    def fake_send_header(keyword: str, value: str) -> None:
        if keyword.lower() == "content-type":
            content_type_holder["value"] = value

    def fake_end_headers() -> None:
        return None

    handler.send_response = fake_send_response
    handler.send_header = fake_send_header
    handler.end_headers = fake_end_headers

    getattr(handler, f"do_{method}")()
    raw_out = out_buf.getvalue().decode("utf-8")
    if "application/json" in content_type_holder["value"]:
        return status_holder["code"], content_type_holder["value"], json.loads(raw_out)
    return status_holder["code"], content_type_holder["value"], raw_out


def test_server_endpoints_and_role_checks(tmp_path: Path) -> None:
    root = get_project_root()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "data" / "usage_sample.csv", data_dir / "usage_sample.csv")
    shutil.copy2(root / "data" / "budgets.json", data_dir / "budgets.json")

    handler_cls = make_handler(tmp_path)

    # Health & dashboard
    status, _, health = _dispatch(handler_cls, "GET", "/api/health")
    assert status == 200
    assert health["status"] == "ok"

    status, ctype, html = _dispatch(handler_cls, "GET", "/")
    assert status == 200
    assert "text/html" in ctype
    assert "BurnWatch" in html

    # Unauthenticated request rejected
    status, _, _ = _dispatch(handler_cls, "GET", "/api/budgets")
    assert status == 401

    # Viewer can read, cannot PUT or POST run-check
    status, _, _ = _dispatch(
        handler_cls,
        "PUT",
        "/api/budgets/lab-ml",
        token="viewer-token",
        body={"monthly_budget": 650},
    )
    assert status == 403

    status, _, _ = _dispatch(
        handler_cls,
        "POST",
        "/api/run-check?as_of=2026-11-18",
        token="viewer-token",
    )
    assert status == 403

    # FinOps can run check, inspect alerts/projects/summaries, and update budget
    status, _, run_res = _dispatch(
        handler_cls,
        "POST",
        "/api/run-check?as_of=2026-11-18",
        token="finops-token",
    )
    assert status == 200
    assert run_res["metrics"]["alerts_sent"] == 3
    assert (tmp_path / "dashboard" / "index.html").exists()

    status, _, proj_res = _dispatch(handler_cls, "GET", "/api/projects", token="viewer-token")
    assert status == 200
    assert len(proj_res["projects"]) == 4

    status, _, alerts_res = _dispatch(handler_cls, "GET", "/api/alerts", token="viewer-token")
    assert status == 200
    assert len(alerts_res["alerts"]) == 3
    first_id = alerts_res["alerts"][0]["alert_id"]

    status, _, summary = _dispatch(
        handler_cls, "GET", f"/api/summaries/{first_id}", token="viewer-token"
    )
    assert status == 200
    assert summary["id"] == first_id

    # FinOps budget update with validation and history
    status, _, _ = _dispatch(
        handler_cls,
        "PUT",
        "/api/budgets/lab-ml",
        token="finops-token",
        body={"monthly_budget": -5},
    )
    assert status == 400

    status, _, updated = _dispatch(
        handler_cls,
        "PUT",
        "/api/budgets/lab-ml",
        token="finops-token",
        body={"monthly_budget": 650},
    )
    assert status == 200
    assert updated["monthly_budget"] == 650.0

    status, _, budgets_res = _dispatch(handler_cls, "GET", "/api/budgets", token="viewer-token")
    assert status == 200
    assert len(budgets_res["history"]) == 1
    assert budgets_res["history"][0]["who"] == "finops-admin"
