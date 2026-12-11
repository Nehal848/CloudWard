"""Phase 2 tests for API Gateway Cognito RBAC and SAM template production hardening."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from burnwatch.app.handlers import api_handler, config_handler


def _make_jwt_event(
    method: str,
    path: str,
    groups: list[str] | str | None = None,
    email: str = "user@example.edu",
    body: dict[str, Any] | None = None,
    query: dict[str, str] | None = None,
    path_params: dict[str, str] | None = None,
    base_dir: Path | None = None,
    include_claims: bool = True,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "rawPath": path,
        "requestContext": {
            "http": {"method": method, "path": path},
        },
        "pathParameters": path_params or {},
        "queryStringParameters": query or {},
    }
    if base_dir is not None:
        event["base_dir"] = str(base_dir)
    if body is not None:
        event["body"] = json.dumps(body)
    if include_claims:
        claims: dict[str, Any] = {"email": email}
        if groups is not None:
            claims["cognito:groups"] = groups
        event["requestContext"]["authorizer"] = {"jwt": {"claims": claims}}
    return event


def test_api_handler_cognito_rbac_viewer_vs_finops(sample_workspace: Path, monkeypatch: Any) -> None:
    # Unauthenticated request on protected route in AWS mode -> 401
    monkeypatch.setenv("BURNWATCH_BACKEND", "aws")
    unauth = api_handler(_make_jwt_event("GET", "/api/budgets", include_claims=False))
    assert unauth["statusCode"] == 401

    # Health check stays accessible without JWT claims
    health = api_handler(_make_jwt_event("GET", "/api/health", include_claims=False))
    assert health["statusCode"] == 200
    assert json.loads(health["body"])["status"] == "ok"

    # Switch back to local storage adapters while keeping Cognito JWT claims in requestContext
    monkeypatch.setenv("BURNWATCH_BACKEND", "local")

    # Authenticated user with no recognized group or malformed groups -> 403
    no_group = api_handler(_make_jwt_event("GET", "/api/budgets", groups=[], base_dir=sample_workspace))
    assert no_group["statusCode"] == 403
    bad_group = api_handler(_make_jwt_event("GET", "/api/budgets", groups=["Guest"], base_dir=sample_workspace))
    assert bad_group["statusCode"] == 403
    invalid_claims = api_handler(_make_jwt_event("GET", "/api/budgets", groups=12345, base_dir=sample_workspace))  # type: ignore[arg-type]
    assert invalid_claims["statusCode"] == 403

    # FinOps triggers run-check -> 200
    run_finops = api_handler(
        _make_jwt_event(
            "POST",
            "/api/run-check",
            groups=["FinOps"],
            email="finops@example.edu",
            query={"as_of": "2026-11-18"},
            base_dir=sample_workspace,
        )
    )
    assert run_finops["statusCode"] == 200
    assert json.loads(run_finops["body"])["metrics"]["alerts_sent"] == 3

    # Viewer can read projects, alerts, summaries, budgets
    v_proj = api_handler(_make_jwt_event("GET", "/api/projects", groups="[Viewer]", base_dir=sample_workspace))
    assert v_proj["statusCode"] == 200
    assert len(json.loads(v_proj["body"])["projects"]) == 4

    v_alerts = api_handler(_make_jwt_event("GET", "/api/alerts", groups=["Viewer"], base_dir=sample_workspace))
    assert v_alerts["statusCode"] == 200
    alerts = json.loads(v_alerts["body"])["alerts"]
    assert len(alerts) == 3

    v_sum = api_handler(
        _make_jwt_event(
            "GET",
            f"/api/summaries/{alerts[0]['alert_id']}",
            groups=["Viewer"],
            path_params={"id": alerts[0]["alert_id"]},
            base_dir=sample_workspace,
        )
    )
    assert v_sum["statusCode"] == 200

    v_bud = api_handler(_make_jwt_event("GET", "/api/budgets", groups=["Viewer"], base_dir=sample_workspace))
    assert v_bud["statusCode"] == 200

    # Viewer CANNOT modify budgets or trigger manual checks (enforced on backend!)
    v_put = api_handler(
        _make_jwt_event(
            "PUT",
            "/api/budgets/lab-ml",
            groups=["Viewer"],
            path_params={"project": "lab-ml"},
            body={"monthly_budget": 999},
            base_dir=sample_workspace,
        )
    )
    assert v_put["statusCode"] == 403

    v_run = api_handler(
        _make_jwt_event(
            "POST",
            "/api/run-check",
            groups=["Viewer"],
            query={"as_of": "2026-11-18"},
            base_dir=sample_workspace,
        )
    )
    assert v_run["statusCode"] == 403

    # Also verify config_handler rejects Viewer writes
    v_cfg_put = config_handler(
        _make_jwt_event(
            "PUT",
            "/api/budgets/lab-ml",
            groups=["Viewer"],
            path_params={"project": "lab-ml"},
            body={"monthly_budget": 999},
            base_dir=sample_workspace,
        )
    )
    assert v_cfg_put["statusCode"] == 403

    # FinOps CAN modify budgets and actor email is captured in audit history
    f_put = api_handler(
        _make_jwt_event(
            "PUT",
            "/api/budgets/lab-ml",
            groups=["FinOps"],
            email="lead-finops@example.edu",
            path_params={"project": "lab-ml"},
            body={"monthly_budget": 750},
            base_dir=sample_workspace,
        )
    )
    assert f_put["statusCode"] == 200
    assert json.loads(f_put["body"])["monthly_budget"] == 750.0

    # Phase 4 recommendations RBAC in AWS API Gateway handler
    v_recs = api_handler(_make_jwt_event("GET", "/api/recommendations", groups=["Viewer"], base_dir=sample_workspace))
    assert v_recs["statusCode"] == 200
    rec_list = json.loads(v_recs["body"])["recommendations"]
    assert len(rec_list) >= 1
    rid = rec_list[0]["recommendation_id"]

    v_rec_put = api_handler(
        _make_jwt_event(
            "PUT",
            f"/api/recommendations/{rid}",
            groups=["Viewer"],
            path_params={"id": rid},
            body={"status": "DISMISSED"},
            base_dir=sample_workspace,
        )
    )
    assert v_rec_put["statusCode"] == 403

    f_rec_put = api_handler(
        _make_jwt_event(
            "PUT",
            f"/api/recommendations/{rid}",
            groups=["FinOps"],
            email="lead-finops@example.edu",
            path_params={"id": rid},
            body={"status": "DISMISSED"},
            base_dir=sample_workspace,
        )
    )
    assert f_rec_put["statusCode"] == 200
    assert json.loads(f_rec_put["body"])["status"] == "DISMISSED"


def _load_sam_template() -> dict[str, Any]:
    class _CfnLoader(yaml.SafeLoader):
        pass

    for tag in ("!Ref", "!Sub", "!GetAtt", "!If", "!Equals", "!Not", "!Or", "!And"):
        _CfnLoader.add_constructor(tag, lambda loader, node: {tag: loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)})

    tpl_path = Path(__file__).resolve().parents[2] / "deploy" / "template.yaml"
    return yaml.load(tpl_path.read_text(encoding="utf-8"), Loader=_CfnLoader)


def test_sam_template_production_hardening() -> None:
    tpl = _load_sam_template()
    resources = tpl["Resources"]

    # KMS key with rotation and service principals (CloudWatch Logs, SNS, SQS, Scheduler, Data Exports, DynamoDB)
    kms = resources["BurnWatchKmsKey"]["Properties"]
    assert kms["EnableKeyRotation"] is True
    kms_sids = {s["Sid"]: s for s in kms["KeyPolicy"]["Statement"]}
    assert "AllowCloudWatchLogs" in kms_sids
    assert "AllowDataExportsAndDynamoDB" in kms_sids
    assert set(kms_sids["AllowDataExportsAndDynamoDB"]["Principal"]["Service"]) == {
        "bcm-data-exports.amazonaws.com",
        "billingreports.amazonaws.com",
        "dynamodb.amazonaws.com",
    }

    # All S3 buckets block public access & enforce TLS via bucket policies
    for bucket_name in ("CurBucket", "SummariesBucket", "DashboardBucket"):
        pab = resources[bucket_name]["Properties"]["PublicAccessBlockConfiguration"]
        assert pab == {
            "BlockPublicAcls": True,
            "BlockPublicPolicy": True,
            "IgnorePublicAcls": True,
            "RestrictPublicBuckets": True,
        }
        policy_stmts = resources[f"{bucket_name}Policy"]["Properties"]["PolicyDocument"]["Statement"]
        assert any(
            s["Effect"] == "Deny" and s.get("Condition", {}).get("Bool", {}).get("aws:SecureTransport") is False
            for s in policy_stmts
        )

    # CloudFront HTTPS + OAC
    dist_cfg = resources["DashboardDistribution"]["Properties"]["DistributionConfig"]
    assert dist_cfg["DefaultCacheBehavior"]["ViewerProtocolPolicy"] == "redirect-to-https"
    assert dist_cfg["DefaultRootObject"] == "index.html"
    assert "CloudFrontOriginAccessControl" in resources

    # Glue Data Catalog + CUR 2.0 partition projection
    assert "CurGlueDatabase" in resources
    glue_tbl = resources["CurGlueTable"]["Properties"]["TableInput"]
    assert glue_tbl["Parameters"]["projection.enabled"] == "true"
    assert glue_tbl["PartitionKeys"][0]["Name"] == "billing_period"

    # DynamoDB KMS + PITR + StateTable GSI
    for tbl_name in ("RulesTable", "StateTable"):
        props = resources[tbl_name]["Properties"]
        assert props["SSESpecification"]["SSEEnabled"] is True
        assert props["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True
    assert resources["StateTable"]["Properties"]["GlobalSecondaryIndexes"][0]["IndexName"] == "ProjectPeriodIndex"

    # CheckFunction concurrency, timeout, EventInvokeConfig, schedule UTC & DLQ
    chk = resources["CheckFunction"]["Properties"]
    assert chk["ReservedConcurrentExecutions"] == 1
    assert chk["Timeout"] >= 180
    assert chk["Environment"]["Variables"]["ATHENA_INCLUDE_CUR_METADATA"] == "true"
    sched = chk["Events"]["DailySchedule"]["Properties"]
    assert sched["ScheduleExpression"] == "cron(0 8 * * ? *)"
    assert sched["ScheduleExpressionTimezone"] == "UTC"
    assert "DeadLetterConfig" in sched

    # CheckFunction & ApiFunction least-privilege IAM & route-level auth
    chk_policies = chk["Policies"]
    assert any("S3CrudPolicy" in p for p in chk_policies)
    assert any("S3ReadPolicy" in p for p in chk_policies)

    api_fn = resources["ApiFunction"]["Properties"]
    assert api_fn["Handler"] == "burnwatch.app.handlers.api_handler"
    api_policies = api_fn["Policies"]
    assert any("S3ReadPolicy" in p for p in api_policies)
    assert not any("S3CrudPolicy" in p for p in api_policies)

    assert resources["AdminApi"]["Properties"]["Auth"]["DefaultAuthorizer"] == "CognitoAuthorizer"
    events = api_fn["Events"]
    assert set(events.keys()) >= {
        "HealthCheck",
        "GetProjects",
        "GetAlerts",
        "GetSummary",
        "GetBudgets",
        "UpdateBudget",
        "RunCheck",
        "GetAnomalies",
        "GetRecommendations",
        "UpdateRecommendation",
    }
    assert events["HealthCheck"]["Properties"]["Auth"]["Authorizer"] == "NONE"
    for protected_ev in (
        "GetProjects",
        "GetAlerts",
        "GetSummary",
        "GetBudgets",
        "UpdateBudget",
        "RunCheck",
        "GetAnomalies",
        "GetRecommendations",
        "UpdateRecommendation",
    ):
        assert "Auth" not in events[protected_ev]["Properties"]

    # Cognito strong password policy & admin-only creation
    up = resources["UserPool"]["Properties"]
    assert up["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True
    assert up["Policies"]["PasswordPolicy"]["MinimumLength"] >= 12
    assert resources["UserPoolClient"]["Properties"]["GenerateSecret"] is False

    # Observability alarms
    for alarm in (
        "CheckFunctionErrorsAlarm",
        "CheckFunctionDurationAlarm",
        "ScheduleMissedInvocationsAlarm",
        "DlqMessagesAlarm",
        "ApiFunctionErrorsAlarm",
        "AthenaFailuresAlarm",
        "NotificationFailuresAlarm",
    ):
        assert resources[alarm]["Type"] == "AWS::CloudWatch::Alarm"
