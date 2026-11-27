"""Tests for the transaction-failure / incident-RCA extension."""
import json
from pathlib import Path

import pytest

from helpdesk.incidents.engine import OpsData, analyze_folder
from helpdesk.incidents.parsers import parse_mobile, parse_netbanking, parse_postgres
from helpdesk.tools import ToolError

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "data" / "ops-logs"


def test_netbanking_stack_traces_fold_into_one_event():
    text = ("2026-11-20 09:13:12.750 ERROR 7 --- [nio-8080-exec-11] c.b.nb.transfer.TransferService : traceId=ab txnRef=TXN-NB-AAAAAA failed status=500 took=3ms: x\n"
            "org.springframework.dao.QueryTimeoutException: boom\n\tat com.bank.A.b(A.java:1)\nCaused by: org.postgresql.util.PSQLException: timeout\n"
            "2026-11-20 09:13:13.545  INFO 7 --- [nio-8080-exec-24] c.b.nb.auth.OtpController : traceId=cd POST /nb/otp/verify status=200 took=116ms\n")
    events = parse_netbanking(text)
    assert len(events) == 2
    assert events[0]["ref"] == "TXN-NB-AAAAAA" and "Caused by" in events[0]["raw"]
    assert events[1]["status"] == 200 and events[1]["latency_ms"] == 116


def test_mobile_json_and_raw_v8_lines():
    text = ('{"time":"2026-11-20T13:01:00.000+05:30","level":"error","service":"mobile-bff","msg":"request failed","txnRef":"TXN-MB-BBBBBB","status":502}\n'
            "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory\n")
    events = parse_mobile(text)
    assert events[0]["ref"] == "TXN-MB-BBBBBB" and events[0]["level"] == "ERROR"
    assert events[1]["level"] == "FATAL" and events[1]["fields"]["non_json"]


def test_postgres_detail_lines_attach_to_their_event():
    text = ("2026-11-20 10:31:07.299 IST [45065] user=mb_app,db=corebank,app=mobile-bff ERROR:  deadlock detected\n"
            "2026-11-20 10:31:07.299 IST [45065] user=mb_app,db=corebank,app=mobile-bff DETAIL:  Process 1 waits for ShareLock\n")
    events = parse_postgres(text)
    assert len(events) == 1 and events[0]["fields"]["detail"]


@pytest.mark.parametrize("incident", [f"INC-{i:02d}" for i in range(1, 11)])
def test_rca_finds_the_root_cause(incident):
    truth = json.loads((LOGS / incident / "truth.json").read_text(encoding="utf-8"))
    a = analyze_folder(str(LOGS / incident))
    assert a["root_cause"]["category"] == truth["category"]
    assert a["root_cause"]["root"] == truth["root_service"]
    assert a["detected"]["start"] <= truth["end"]


def test_transaction_outcomes_match_the_answer_key():   # engine level; the customer boundary is tested in test_portals.py
    ops = OpsData(LOGS)
    for incident in ops.ids:
        truth = json.loads((LOGS / incident / "truth.json").read_text(encoding="utf-8"))
        for ref, v in truth["refs"].items():
            got = ops.transaction(ref)
            if v["debits"] > 1:
                assert got["outcome"] == "duplicate_debit_reversed"
            elif v["pending"]:
                assert got["outcome"].startswith("pending")
            elif v["status"] >= 400:
                assert got["outcome"] == ("failed_debited" if v["debits"] else "failed_not_debited")
            else:
                assert got["outcome"] == "success"


def test_customers_cannot_use_engineer_tools_or_see_internal_documents():
    from helpdesk import services

    svc = services()
    with pytest.raises(ToolError):
        svc.tools.run("analyze_incident", {"incident_id": "INC-01"}, role="customer")
    hits = svc.tools.run("search_guides", {"query": "runbook redis maxmemory eviction postmortem"}, role="customer")["hits"]
    assert all(svc.corpus.guides[h["guide_id"]].audience == "customer" for h in hits)
    hits = svc.tools.run("search_guides", {"query": "runbook redis maxmemory eviction postmortem"}, role="engineer")["hits"]
    assert any(svc.corpus.guides[h["guide_id"]].audience == "internal" for h in hits)


def test_status_tool_reports_disruption_and_normal_operation():
    from helpdesk import services

    svc = services()
    assert svc.tools.run("check_service_status", {"service": "cards", "time": "19:25"})["status"] == "disrupted"
    assert svc.tools.run("check_service_status", {"service": "upi", "time": "12:30"})["status"] == "operational"
    with pytest.raises(ToolError):
        svc.tools.run("check_transaction", {"reference": "1234"})
    with pytest.raises(ToolError):   # a customer must be signed in to check a transaction
        svc.tools.run("check_transaction", {"reference": "TXN-MB-AAAAAA"})


def test_incident_api():
    from fastapi.testclient import TestClient

    from helpdesk.server import create_app

    client = TestClient(create_app())
    assert client.get("/api/incidents").status_code == 401
    token = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@123", "portal": "admin"}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    overview = client.get("/api/incidents").json()["incidents"]
    assert len(overview) == 10
    detail = client.get("/api/incidents/INC-06").json()
    assert detail["root_cause"]["category"] == "nat_port_exhaustion" and detail["timeline"] and detail["heatmap"]
    logs = client.get("/api/incidents/INC-06/logs", params={"source": "nat-gateway.log", "q": "SNAT port allocation failed"}).json()
    assert logs["matched"] > 0
    assert client.get("/api/incidents/INC-99").status_code == 404
