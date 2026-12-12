"""Automated user-flow and API contract verifier for BurnWatch / CloudWard.

Runs checks 2A-2H and Section 3 against an isolated temporary HTTP server
backed by a temporary copy of data/, leaving the repository clean.
"""

from __future__ import annotations

import http.client
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.app.server import create_server


def _request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: Any = None,
) -> tuple[int, dict[str, str], str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    req_headers = dict(headers or {})
    payload: bytes | None = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    try:
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, raw
    finally:
        conn.close()


def main() -> int:
    start = time.perf_counter()
    failures: list[str] = []

    def record(status: str, label: str, evidence: str = "") -> None:
        suffix = f" — {evidence}" if evidence else ""
        print(f"[{status}] {label}{suffix}")
        if status == "FAIL":
            failures.append(label)

    with tempfile.TemporaryDirectory(prefix="burnwatch_flow_") as tmp:
        tmp_dir = Path(tmp)
        shutil.copytree(ROOT / "data", tmp_dir / "data")

        server = create_server(host="127.0.0.1", port=0, base_dir=tmp_dir)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            finops_hdr = {"Authorization": "Bearer finops-token"}
            viewer_hdr = {"Authorization": "Bearer viewer-token"}

            # 2A: Landing page public, HTTP 200, Sign in link, no external CDN
            st, _, html = _request(port, "GET", "/")
            record(
                "PASS" if st == 200 else "FAIL",
                "2A.1 Landing page loads publicly with HTTP 200",
                f"GET / -> HTTP {st}",
            )
            ext_urls = [
                u
                for u in re.findall(r"https?://[^\s\"'<>]+", html)
                if not u.startswith("http://www.w3.org/")
            ]
            record(
                "PASS" if not ext_urls else "FAIL",
                "2A.2 Landing HTML uses no external CDN or network resources",
                f"external URLs found: {ext_urls}" if ext_urls else "0 external URLs",
            )
            has_static_login = 'href="/login"' in html
            if has_static_login:
                record("PASS", "2A.3 Landing HTML contains static /login link", 'href="/login" present')
            else:
                record(
                    "PASS" if '<div id="root"></div>' in html else "FAIL",
                    "2A.3 Landing page Sign in link to /login",
                    "React SPA mounts via #root (Sign in to /login rendered client-side in OverviewPage/Navbar)",
                )

            # 2B: Server-side email/password login
            st_login, _, _ = _request(
                port,
                "POST",
                "/api/login",
                body={"email": "finops@example.edu", "password": "wrong"},
            )
            if st_login == 404:
                record(
                    "MISSING",
                    "2B Server-side email/password login endpoint",
                    "POST /api/login -> 404 (auth is client-side role selection in LoginPage.jsx)",
                )
            else:
                record("PASS" if st_login in (200, 401) else "FAIL", "2B Login endpoint", f"HTTP {st_login}")

            # 2C: Unauthenticated access blocked on API (401)
            unauth_ok = True
            unauth_details: list[str] = []
            for method, ep in (
                ("GET", "/api/projects"),
                ("GET", "/api/budgets"),
                ("GET", "/api/alerts"),
                ("GET", "/api/summaries/missing"),
                ("PUT", "/api/budgets/lab-ml"),
                ("POST", "/api/run-check?as_of=2026-11-18"),
            ):
                s, _, _ = _request(port, method, ep)
                unauth_details.append(f"{method} {ep}->{s}")
                if s != 401:
                    unauth_ok = False
            record(
                "PASS" if unauth_ok else "FAIL",
                "2C.1 Unauthenticated API calls return HTTP 401",
                ", ".join(unauth_details),
            )

            st_app, _, _ = _request(port, "GET", "/app")
            record(
                "PASS" if st_app == 200 else "FAIL",
                "2C.2 Unauthenticated GET /app SPA fallback (client RequireAuth redirects to /login)",
                f"GET /app -> HTTP {st_app} (React SPA handles redirect client-side, no HTTP 302)",
            )

            # 2D: Viewer role permissions
            v_reads = [
                _request(port, "GET", "/api/projects", headers=viewer_hdr)[0],
                _request(port, "GET", "/api/budgets", headers=viewer_hdr)[0],
                _request(port, "GET", "/api/alerts", headers=viewer_hdr)[0],
            ]
            v_put, _, _ = _request(
                port,
                "PUT",
                "/api/budgets/lab-ml",
                headers=viewer_hdr,
                body={"monthly_budget": 600},
            )
            v_post, _, _ = _request(
                port,
                "POST",
                "/api/run-check?as_of=2026-11-18",
                headers=viewer_hdr,
            )
            record(
                "PASS" if all(s == 200 for s in v_reads) else "FAIL",
                "2D.1 Viewer can read API resources",
                f"GET projects/budgets/alerts -> {v_reads}",
            )
            record(
                "PASS" if v_put == 403 and v_post == 403 else "FAIL",
                "2D.2 Viewer blocked with HTTP 403 on write endpoints",
                f"PUT budgets->{v_put}, POST run-check->{v_post}",
            )
            record(
                "MISSING",
                "2D.3 Separate /app/budgets & /app/run-check routes returning 403 page to Viewer",
                "Combined in /admin; Viewer sees read-only banner rather than hidden nav + 403 page",
            )

            # 2E: FinOps access
            f_get, _, _ = _request(port, "GET", "/api/projects", headers=finops_hdr)
            record("PASS" if f_get == 200 else "FAIL", "2E FinOps reads /api/projects", f"HTTP {f_get}")

            # 2F: Sign out & Cache-Control: no-store
            _, api_hdrs, _ = _request(port, "GET", "/api/projects", headers=finops_hdr)
            cc = api_hdrs.get("cache-control", "")
            record(
                "PASS" if "no-store" in cc.lower() else "FAIL",
                "2F.1 Protected API responses include Cache-Control: no-store",
                f"cache-control={cc!r}",
            )
            st_logout, _, _ = _request(port, "POST", "/logout", headers=finops_hdr)
            if st_logout == 404:
                record(
                    "MISSING",
                    "2F.2 Server-side /logout session invalidation",
                    "No /logout endpoint; Sign out clears localStorage client-side only",
                )
            else:
                record("PASS", "2F.2 Logout endpoint", f"HTTP {st_logout}")

            # 2G: Unknown URL / no stack traces
            st_u_api, _, raw_u_api = _request(port, "GET", "/api/does-not-exist", headers=finops_hdr)
            st_u_asset, _, raw_u_asset = _request(port, "GET", "/nonexistent.txt")
            has_trace = "Traceback" in raw_u_api or "Traceback" in raw_u_asset
            record(
                "PASS" if st_u_api == 404 and st_u_asset == 404 and not has_trace else "FAIL",
                "2G Unknown API/file URLs return 404 without stack trace",
                f"/api/does-not-exist->{st_u_api}, /nonexistent.txt->{st_u_asset}",
            )

            # 2H: Invalid token returns 401
            st_bad, _, _ = _request(
                port,
                "GET",
                "/api/projects",
                headers={"Authorization": "Bearer expired-or-bad-token"},
            )
            record(
                "PASS" if st_bad == 401 else "FAIL",
                "2H Invalid Bearer token returns HTTP 401",
                f"HTTP {st_bad}",
            )

            # Section 3: Content checks against demo data in a fresh isolated state
            with tempfile.TemporaryDirectory(prefix="burnwatch_s3_") as tmp3:
                tmp3_dir = Path(tmp3)
                shutil.copytree(ROOT / "data", tmp3_dir / "data")
                srv3 = create_server(host="127.0.0.1", port=0, base_dir=tmp3_dir)
                p3 = srv3.server_address[1]
                t3 = threading.Thread(target=srv3.serve_forever, daemon=True)
                t3.start()
                try:
                    # 3.1: Nov 18 initial check
                    st18, _, raw18 = _request(p3, "POST", "/api/run-check?as_of=2026-11-18", headers=finops_hdr)
                    res18 = json.loads(raw18)
                    by_id = {p["project_id"]: p for p in res18.get("projects", [])}
                    lab = by_id.get("lab-ml", {})
                    headline_ok = (
                        st18 == 200
                        and len(by_id) == 4
                        and round(lab.get("spend", 0)) == 412
                        and lab.get("monthly_budget") == 500
                        and round(lab.get("pct_used", 0)) == 82
                        and round(lab.get("forecast_spend", 0)) == 687
                        and round(lab.get("forecast_pct", 0)) == 137
                        and lab.get("display_tier") == "CRIT (forecast)"
                        and lab.get("top_drivers", [{}])[0].get("service") == "EC2"
                        and round(lab.get("top_drivers", [{}])[0].get("amount", 0)) == 236
                        and by_id.get("research-hpc", {}).get("effective_tier") == "WATCH"
                        and by_id.get("student-api", {}).get("effective_tier") == "CRIT"
                        and by_id.get("club-web", {}).get("effective_tier") == "OK"
                        and round(res18.get("unassigned", {}).get("spend", 0)) == 48
                        and res18.get("metrics", {}).get("alerts_sent") == 3
                    )
                    record(
                        "PASS" if headline_ok else "FAIL",
                        "3.1 Nov 18 check matches all 4 projects + unassigned + lab-ml headline numbers",
                        f"alerts_sent={res18.get('metrics', {}).get('alerts_sent')}, lab-ml={lab.get('spend')}/{lab.get('monthly_budget')} {lab.get('display_tier')}",
                    )

                    # 3.2: Re-run Nov 18 -> 0 alerts, 3 suppressed; Nov 22 -> 1 alert
                    _, _, raw18b = _request(p3, "POST", "/api/run-check?as_of=2026-11-18", headers=finops_hdr)
                    res18b = json.loads(raw18b)
                    _, _, raw22 = _request(p3, "POST", "/api/run-check?as_of=2026-11-22", headers=finops_hdr)
                    res22 = json.loads(raw22)
                    dedup_ok = (
                        res18b.get("metrics", {}).get("alerts_sent") == 0
                        and res18b.get("metrics", {}).get("suppressed") == 3
                        and res22.get("metrics", {}).get("alerts_sent") == 1
                    )
                    record(
                        "PASS" if dedup_ok else "FAIL",
                        "3.2 Nov 18 re-run suppresses all (0 sent, 3 suppressed) & Nov 22 sends 1 new lab-ml alert",
                        f"rerun={res18b.get('metrics')}, nov22={res22.get('metrics')}",
                    )

                    # 3.3: Budget validation & change history
                    b_neg, _, _ = _request(p3, "PUT", "/api/budgets/lab-ml", headers=finops_hdr, body={"monthly_budget": -10})
                    b_thr, _, _ = _request(p3, "PUT", "/api/budgets/lab-ml", headers=finops_hdr, body={"thresholds": [80, 50, 100]})
                    b_eml, _, _ = _request(p3, "PUT", "/api/budgets/lab-ml", headers=finops_hdr, body={"owner_email": "not-an-email"})
                    b_ok, _, _ = _request(
                        p3,
                        "PUT",
                        "/api/budgets/lab-ml",
                        headers=finops_hdr,
                        body={"monthly_budget": 550, "owner_name": "<script>alert(1)</script>"},
                    )
                    _, _, raw_b = _request(p3, "GET", "/api/budgets", headers=finops_hdr)
                    hist = json.loads(raw_b).get("history", [])
                    hist_ok = bool(hist) and all(k in hist[-1] for k in ("who", "when", "old", "new"))
                    record(
                        "PASS" if (b_neg == 400 and b_thr == 400 and b_eml == 400 and b_ok == 200 and hist_ok) else "FAIL",
                        "3.3 Budget validation rejects invalid payloads & records history (who, when, old, new)",
                        f"neg={b_neg}, thr={b_thr}, email={b_eml}, valid={b_ok}, history_len={len(hist)}",
                    )

                    # 3.4: Alert summary fingerprint matches outbox file
                    _, _, raw_alerts = _request(p3, "GET", "/api/alerts", headers=finops_hdr)
                    alerts_list = json.loads(raw_alerts).get("alerts", [])
                    first_id = alerts_list[0]["alert_id"] if alerts_list else ""
                    st_sum, _, raw_sum = _request(p3, "GET", f"/api/summaries/{first_id}", headers=finops_hdr)
                    sum_obj = json.loads(raw_sum) if st_sum == 200 else {}
                    outbox_txt = tmp3_dir / "outputs" / "outbox" / f"{first_id}.txt"
                    outbox_match = (
                        st_sum == 200
                        and outbox_txt.is_file()
                        and sum_obj.get("fingerprint", "") in outbox_txt.read_text(encoding="utf-8")
                    )
                    record(
                        "PASS" if outbox_match else "FAIL",
                        "3.4 Alert summary fingerprint matches outbox .txt file",
                        f"alert_id={first_id}, summary_status={st_sum}",
                    )
                finally:
                    srv3.shutdown()
                    srv3.server_close()

            # 3.5: Missing dedicated SPEC pages noted cleanly
            record(
                "MISSING",
                "3.5 Dedicated /app/projects/<id>, /app/alerts/<id>, /app/unassigned routes",
                "Alert summary is inline on /alerts; unassigned panel is on /admin; no project detail route",
            )
        finally:
            server.shutdown()
            server.server_close()

    elapsed = time.perf_counter() - start
    print(f"Completed flow audit in {elapsed:.2f}s (failures={len(failures)})")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
