"""Integration tests for the CloudWard HTTP handler and RBAC."""

from __future__ import annotations

import io
import json
from email.message import Message
from pathlib import Path
from typing import Any

from burnwatch.app.server import make_handler


def _dispatch(
    handler_cls: type,
    method: str,
    path: str,
    token: str | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[int, str, Any]:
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
    handler.send_response = lambda code, message=None: status_holder.__setitem__("code", code)
    handler.send_header = (
        lambda k, v: content_type_holder.__setitem__("value", v) if k.lower() == "content-type" else None
    )
    handler.end_headers = lambda: None

    getattr(handler, f"do_{method}")()
    raw_out = out_buf.getvalue().decode("utf-8")
    if "application/json" in content_type_holder["value"]:
        return status_holder["code"], content_type_holder["value"], json.loads(raw_out)
    return status_holder["code"], content_type_holder["value"], raw_out


def test_server_endpoints_and_role_checks(sample_workspace: Path) -> None:
    handler_cls = make_handler(sample_workspace)

    status, _, health = _dispatch(handler_cls, "GET", "/api/health")
    assert status == 200
    assert health["status"] == "ok"

    status, ctype, html = _dispatch(handler_cls, "GET", "/")
    assert status == 200
    assert "text/html" in ctype
    assert "CloudWard" in html

    status, _, _ = _dispatch(handler_cls, "GET", "/api/budgets")
    assert status == 401

    status, _, _ = _dispatch(
        handler_cls, "PUT", "/api/budgets/lab-ml", token="viewer-token", body={"monthly_budget": 650}
    )
    assert status == 403

    status, _, _ = _dispatch(
        handler_cls, "POST", "/api/run-check?as_of=2026-11-18", token="viewer-token"
    )
    assert status == 403

    status, _, run_res = _dispatch(
        handler_cls, "POST", "/api/run-check?as_of=2026-11-18", token="finops-token"
    )
    assert status == 200
    assert run_res["metrics"]["alerts_sent"] == 3
    assert (sample_workspace / "outputs" / "dashboard" / "index.html").exists()

    status, _, proj_res = _dispatch(handler_cls, "GET", "/api/projects", token="viewer-token")
    assert status == 200
    assert len(proj_res["projects"]) == 4
    assert "allocation" in proj_res
    assert "freshness" in proj_res
    assert "historical" in proj_res
    assert "account_breakdown" in proj_res
    assert "anomalies" in proj_res
    assert "forecast_comparison" in proj_res
    assert "recommendations" in proj_res
    assert "forecast_details" in proj_res["projects"][0]

    # Phase 4 endpoints + RBAC: Viewer can read, cannot update recommendation status
    status, _, anom_res = _dispatch(handler_cls, "GET", "/api/anomalies", token="viewer-token")
    assert status == 200
    assert "current" in anom_res

    status, _, recs_res = _dispatch(handler_cls, "GET", "/api/recommendations", token="viewer-token")
    assert status == 200
    recs = recs_res["recommendations"]
    assert len(recs) >= 1
    rec_id = recs[0]["recommendation_id"]

    status, _, _ = _dispatch(
        handler_cls,
        "PUT",
        f"/api/recommendations/{rec_id}",
        token="viewer-token",
        body={"status": "ACKNOWLEDGED"},
    )
    assert status == 403

    status, _, upd_rec = _dispatch(
        handler_cls,
        "PUT",
        f"/api/recommendations/{rec_id}",
        token="finops-token",
        body={"status": "ACKNOWLEDGED", "note": "Investigating with owner"},
    )
    assert status == 200
    assert upd_rec["status"] == "ACKNOWLEDGED"

    status, _, recs_after = _dispatch(handler_cls, "GET", "/api/recommendations", token="viewer-token")
    assert status == 200
    matched = [r for r in recs_after["recommendations"] if r["recommendation_id"] == rec_id][0]
    assert matched["status"] == "ACKNOWLEDGED"

    status, _, alerts_res = _dispatch(handler_cls, "GET", "/api/alerts", token="viewer-token")
    assert status == 200
    assert len(alerts_res["alerts"]) == 3
    first_id = alerts_res["alerts"][0]["alert_id"]

    status, _, summary = _dispatch(handler_cls, "GET", f"/api/summaries/{first_id}", token="viewer-token")
    assert status == 200
    assert summary["id"] == first_id

    status, _, _ = _dispatch(
        handler_cls, "PUT", "/api/budgets/lab-ml", token="finops-token", body={"monthly_budget": -5}
    )
    assert status == 400

    status, _, updated = _dispatch(
        handler_cls, "PUT", "/api/budgets/lab-ml", token="finops-token", body={"monthly_budget": 650}
    )
    assert status == 200
    assert updated["monthly_budget"] == 650.0

    status, _, budgets_res = _dispatch(handler_cls, "GET", "/api/budgets", token="viewer-token")
    assert status == 200
    assert len(budgets_res["history"]) == 1
    assert budgets_res["history"][0]["who"] == "finops-admin"
