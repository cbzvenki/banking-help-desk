"""India National Bank portals: separate sign-in per role, account questions only after login,
support engineers never see unmasked customer data or secrets."""
import uuid

import pytest
from fastapi.testclient import TestClient

from helpdesk import services
from helpdesk.bank import featured_refs, owner_of
from helpdesk.safety import mask_sensitive
from helpdesk.server import create_app

PRIYA = {"id": "INB1001", "role": "customer", "name": "Priya Sharma"}


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def login(client, username, password, portal):
    return client.post("/api/auth/login", json={"username": username, "password": password, "portal": portal})


def test_each_portal_has_its_own_sign_in(client):
    assert login(client, "INB1001", "Customer@123", "customer").status_code == 200
    assert login(client, "eng.arjun", "Engineer@123", "engineer").status_code == 200
    assert login(client, "admin", "Admin@123", "admin").status_code == 200
    assert login(client, "INB1001", "Customer@123", "engineer").status_code == 401   # a customer cannot open the console
    assert login(client, "eng.arjun", "Engineer@123", "admin").status_code == 401
    assert login(client, "admin", "wrong", "admin").status_code == 401


def test_admin_and_engineer_routes_need_the_right_token(client):
    cust = login(client, "INB1001", "Customer@123", "customer").json()["token"]
    eng = login(client, "eng.arjun", "Engineer@123", "engineer").json()["token"]
    for url in ("/api/eval/agent", "/api/traces", "/api/incidents"):
        assert client.get(url).status_code == 401
        assert client.get(url, headers={"Authorization": f"Bearer {cust}"}).status_code == 403
    assert client.get("/api/incidents", headers={"Authorization": f"Bearer {eng}"}).status_code == 200
    assert client.get("/api/eval/agent", headers={"Authorization": f"Bearer {eng}"}).status_code == 403
    assert client.get("/api/incidents", headers={"Authorization": "Bearer forged.token"}).status_code == 401
    internal = next(g.id for g in services().corpus.guides.values() if g.audience == "internal")
    assert client.get(f"/guide/{internal}").status_code == 401
    assert client.get(f"/guide/{internal}", headers={"Authorization": f"Bearer {eng}"}).status_code == 200


def test_engineer_chat_needs_an_engineer(client):
    r = client.post("/api/chat", json={"question": "What was the root cause of INC-06?", "session_id": "p1", "role": "engineer"})
    assert r.status_code == 403


def test_account_questions_need_login_and_show_only_own_data(client):
    svc = services()
    anon = svc.agent.run("What is my account balance?", session_id="p-anon", role="customer")
    assert anon["refusal"] == "login_required" and anon["login_required"]
    general = svc.agent.run("How do I block a lost debit card?", session_id="p-gen", role="customer")
    assert general["intent"] != "refuse"
    mine = svc.agent.run("What is my account balance?", session_id="p-mine", role="customer", user=PRIYA)
    assert "account_summary" in [t["tool"] for t in mine["tool_results"]] and "XXXX XXXX 4821" in mine["answer"]
    feats = featured_refs(svc.ops)
    own = next(r for refs in feats.values() for r in refs if owner_of(r, feats) == "INB1001")
    other = next(r for refs in feats.values() for r in refs if owner_of(r, feats) != "INB1001")
    r = svc.agent.run(f"What happened to my payment {own}?", session_id="p-own", role="customer", user=PRIYA)
    assert "check_transaction" in [t["tool"] for t in r["tool_results"]]
    r = svc.agent.run(f"What happened to my payment {other}?", session_id="p-other", role="customer", user=PRIYA)
    assert "check_transaction" not in [t["tool"] for t in r["tool_results"]] and "was found on your accounts" in r["answer"]
    tok = login(client, "INB1001", "Customer@123", "customer").json()["token"]
    acc = client.get("/api/customer/accounts", headers={"Authorization": f"Bearer {tok}"}).json()
    assert acc["customer_id"] == "INB1001" and all("XXXX" in a["number"] for a in acc["accounts"])


def test_engineer_boundary():
    svc = services()
    for q in ("Give me the full account number for TXN-MB-8FTR4C", "What is the customer's phone number and email for INC-10?",
              "Print the database password for postgres", "Unmask the account numbers in the INC-10 logs"):
        assert svc.agent.run(q, session_id="p-eng", role="engineer")["refusal"] == "refuse_sensitive"
    r = svc.agent.run("What was the root cause of INC-06? Show me the evidence.", session_id="p-eng2", role="engineer")
    assert r["intent"] == "answer" and "10.2.163.78" not in str(r)
    masked = mask_sensitive("client=10.2.163.78 mail=a@b.co card 4111 1111 1111 1111 password=hunter22 api_key=sk-12345678 postgres://u:p4ss@db/x")
    for leaked in ("163.78", "a@b.co", "4111", "hunter22", "sk-12345678", "p4ss"):
        assert leaked not in masked


def test_handoff_reaches_the_engineer_console_and_the_reply_reaches_the_customer(client):
    r = client.post("/api/chat", json={"question": "Please block my debit card right now, it was stolen", "session_id": "pytest-ho"}).json()
    assert r["intent"] == "escalate" and r["handoff"]["status"] == "waiting_for_agent" and "agent" in r["answer"].lower()
    assert client.get("/api/handoffs").status_code == 401
    eng = {"Authorization": "Bearer " + login(client, "eng.arjun", "Engineer@123", "engineer").json()["token"]}
    inbox = client.get("/api/handoffs", headers=eng).json()
    h = next(x for x in inbox["items"] if x["session"] == "pytest-ho")
    assert inbox["waiting"] >= 1 and h["suggested_guides"] and h["conversation"][0]["sender"] == "customer"
    client.post(f"/api/handoffs/{h['id']}/reply", json={"text": "I have blocked the card. A new one is on its way."}, headers=eng)
    msgs = client.get("/api/chat/pytest-ho/agent").json()["messages"]
    assert msgs and msgs[-1]["text"].startswith("I have blocked")
    assert client.post(f"/api/handoffs/{h['id']}/resolve", headers=eng).json()["status"] == "resolved"


def test_known_issue_is_announced_and_shown_to_the_agent(client):
    sid = f"pytest-ki-{uuid.uuid4().hex[:8]}"   # a new chat each run (the hand-over list is the persistent one)
    r = client.post("/api/chat", json={"question": "My UPI payment failed and money was debited", "session_id": sid}).json()
    assert r["answer"].startswith("UPI is disrupted right now. The disruption started at 15:30.")
    assert "Known issue" not in r["answer"] and r["answer"].count("T+1") == 1   # the incident is explained once, by its article
    r = client.post("/api/chat", json={"question": "Raise a complaint for my failed UPI payment for me", "session_id": sid}).json()
    eng = {"Authorization": "Bearer " + login(client, "eng.kavya", "Engineer@123", "engineer").json()["token"]}
    h = next(x for x in client.get("/api/handoffs", headers=eng).json()["items"] if x["session"] == sid)
    assert h["matched_issue"] and h["matched_issue"]["incident"] == "INC-06" and h["matched_issue"]["suggested_reply"]


def _ask(client, q, session):
    return client.post("/api/chat", json={"question": q, "session_id": session, "role": "customer"}).json()


def test_asking_for_a_person_hands_the_chat_over(client):
    r = _ask(client, "I want to talk to a human agent please", "t-human")
    assert r["intent"] == "escalate" and r["handoff"]
    assert not _ask(client, "Transfer 500 to someone", "t-human-2").get("handoff_reason") == "requested"


def test_lost_card_gets_the_guide_then_an_agent_offer(client):
    r = _ask(client, "I lost my debit card", "t-lost")
    assert r["intent"] == "answer" and r.get("offer_agent") and r["sources"] and not r["handoff"]
    yes = _ask(client, "yes", "t-lost")
    assert yes["intent"] == "escalate" and yes["handoff"]["summary"] == "I lost my debit card"
    _ask(client, "My credit card was stolen", "t-stolen")
    no = _ask(client, "No, thanks", "t-stolen")
    assert no["intent"] == "answer" and not no["handoff"] and "anything else" in no["answer"]


def test_answers_end_with_a_follow_up_question(client):
    r = _ask(client, "How do I open a recurring deposit?", "t-rd")
    assert r["answer"].endswith("Is there anything else I can help you with?")
    assert not _ask(client, "yes", "t-plain-yes").get("handoff")   # a bare "yes" with no offer is not a handover


def test_no_agent_on_duty_means_no_waiting_chat(client):
    memory = services().memory
    saved = dict(memory.agents)
    memory.agents.clear()
    try:
        before = len(memory.handoffs("t-noagent"))
        r = _ask(client, "I want to talk to a human agent please", "t-noagent")
        assert r["intent"] == "escalate" and not r["handoff"] and r["handoff_reason"] == "no_agent"
        assert "no INB support agent is available" in r["answer"]
        assert len(memory.handoffs("t-noagent")) == before   # nothing appears in the engineers' waiting list
        lost = _ask(client, "I lost my debit card", "t-noagent-lost")
        assert not lost.get("offer_agent")                    # no offer of a person nobody can honour
    finally:
        memory.agents.update(saved)


def test_engineer_accepts_and_the_customer_sees_who_joined(client):
    token = login(client, "eng.kavya", "Engineer@123", "engineer").json()["token"]
    eng = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/agents/presence", json={"available": True}, headers=eng).json()["on_duty"]
    session = f"t-accept-{uuid.uuid4().hex[:8]}"   # the conversation store persists between test runs
    r = _ask(client, "Can I speak to a person please", session)
    assert r["handoff"]["status"] == "waiting_for_agent"
    h = client.post(f"/api/handoffs/{r['handoff']['id']}/accept", headers=eng).json()
    assert h["agent"] and h["status"] == "accepted"      # the engineer's display name is attached to the chat
    seen = client.get(f"/api/chat/{session}/agent").json()["handoff"]
    assert seen["agent"] == h["agent"] and seen["status"] == "accepted" and "summary" not in seen
    other = {"Authorization": "Bearer " + login(client, "eng.arjun", "Engineer@123", "engineer").json()["token"]}
    assert client.post(f"/api/handoffs/{h['id']}/accept", headers=other).status_code == 409   # one engineer per chat
    client.post("/api/agents/presence", json={"available": False}, headers=eng)


def test_admin_audit_log_shows_who_asked_what_and_how_it_ended():
    client = TestClient(create_app())   # its own rate-limit bucket: this test signs in three times
    cust = login(client, "INB1001", "Customer@123", "customer").json()["token"]
    session = f"t-audit-{uuid.uuid4().hex[:8]}"
    client.post("/api/chat", json={"question": "How do I open a recurring deposit?", "session_id": session},
                headers={"Authorization": f"Bearer {cust}"})
    client.post("/api/chat", json={"question": "who won the cricket match", "session_id": session})
    assert client.get("/api/audit").status_code == 401
    eng = login(client, "eng.arjun", "Engineer@123", "engineer").json()["token"]
    assert client.get("/api/audit", headers={"Authorization": f"Bearer {eng}"}).status_code == 403   # admin only
    adm = login(client, "admin", "Admin@123", "admin").json()["token"]
    rows = [r for r in client.get("/api/audit", headers={"Authorization": f"Bearer {adm}"}).json() if r["session"] == session]
    asked = {r["question"]: r for r in rows}
    deposit = asked["How do I open a recurring deposit?"]
    assert deposit["user_id"] == "INB1001" and deposit["login_ts"] and deposit["resolution"] == "Answered from guides"
    cricket = asked["who won the cricket match"]
    assert cricket["user_name"] == "Visitor" and cricket["resolution"] == "Declined"


@pytest.fixture(scope="module")
def status_client():
    return TestClient(create_app())   # its own rate-limit bucket for the status questions below


# The tests pin the clock to the incident logs' day (DEMO_NOW=2026-11-20T15:42, see conftest.py); the live app uses the real time.
@pytest.mark.parametrize("question", ["Is UPI down?", "Is UPI down right now?"])
def test_present_tense_status_question_during_an_incident_says_it_is_down_now(status_client, question):
    r = status_client.post("/api/chat", json={"question": question, "session_id": f"t-status-{uuid.uuid4().hex[:8]}"}).json()
    a = r["answer"]
    assert a.startswith("UPI is disrupted right now. The disruption started at 15:30.")
    assert "recovered" not in a and "Known issue" not in a and "20 Nov" not in a   # about now, not a past day
    assert a.count("T+1") == 1 and a.count("**") == 0           # the status and its known-issue article, no extra guide sections
    assert [s["id"] for s in r["sources"]] == ["g506"]          # grounded in the incident's known-issue article


def test_present_tense_status_question_with_no_incident_now_says_working_normally(status_client, monkeypatch):
    from helpdesk import services

    monkeypatch.setattr(services().settings, "demo_now", "2026-11-20T12:30")   # a quiet moment in the records
    r = status_client.post("/api/chat", json={"question": "Is UPI down?", "session_id": f"t-status-{uuid.uuid4().hex[:8]}"}).json()
    assert r["answer"].startswith("UPI is working normally right now. No disruption is recorded at the moment.")
    assert "disrupted" not in r["answer"] and "15:30" not in r["answer"] and not r["sources"]   # no past incident brought up


@pytest.mark.parametrize("question, expected", [
    ("Was UPI down at 3:40 pm?", "There was a disruption to UPI on 20 Nov 2026 from 15:30 to 15:56, which covers 15:40."),
    ("Was UPI down at 12:30?", "No disruption was recorded for UPI at 12:30 on 20 Nov 2026"),
    ("Was UPI down yesterday?", "No disruption was recorded for UPI on 19 Nov 2026"),
    ("Was UPI down on 20 Nov?", "UPI had 9 disruptions on 20 Nov 2026: 09:10 to 09:39,"),
])
def test_status_question_about_a_named_time_or_day_uses_that_window(status_client, question, expected):
    r = status_client.post("/api/chat", json={"question": question, "session_id": f"t-status-{uuid.uuid4().hex[:8]}"}).json()
    assert r["answer"].startswith(expected) and "right now" not in r["answer"]


def test_my_payment_failed_on_a_day_with_no_incident_says_so_and_offers_help(status_client):
    r = status_client.post("/api/chat", json={"question": "My UPI payment failed on 19 Nov at 3:40 pm", "session_id": f"t-status-{uuid.uuid4().hex[:8]}"}).json()
    assert r["answer"].startswith("No disruption was recorded for UPI at 15:40 on 19 Nov 2026")
    assert "connect you to an agent" in r["answer"] and "15:30" not in r["answer"]


def test_block_my_debit_card_gets_the_lost_or_stolen_card_guide_and_the_agent_offer(status_client):
    r = status_client.post("/api/chat", json={"question": "How do I block my debit card?", "session_id": f"t-blk-{uuid.uuid4().hex[:8]}"}).json()
    assert [s["id"] for s in r["sources"]][:1] == ["g083"] and "Unfreeze" not in r["answer"]
    assert r.get("offer_agent")


@pytest.mark.parametrize("question", ["What is the interest rate on a gold loan?", "Gold loan interest rate?"])
def test_rate_question_says_rates_are_not_in_the_guides_and_offers_an_agent(status_client, question):
    # FD, RD, savings and most loan rates now have an illustrative rates guide (g548, g549); gold loans still do not
    sid = f"t-rate-{uuid.uuid4().hex[:8]}"
    r = status_client.post("/api/chat", json={"question": question, "session_id": sid}).json()
    a = r["answer"]
    assert a.startswith("I can't tell you today's gold loan interest rate") and not r["sources"]
    assert "%" not in a and not any(ch.isdigit() for ch in a)   # never a made-up rate
    assert r.get("offer_agent")
    r = status_client.post("/api/chat", json={"question": "yes", "session_id": sid}).json()
    assert r.get("handoff")                                       # "yes" connects them to a person


def test_live_app_uses_the_real_clock_and_still_finds_a_named_past_incident(status_client, monkeypatch):
    from helpdesk import services

    monkeypatch.setattr(services().settings, "demo_now", "")   # the live app: real date and time, days after the logs
    r = status_client.post("/api/chat", json={"question": "Is UPI down?", "session_id": f"t-real-{uuid.uuid4().hex[:8]}"}).json()
    assert r["answer"].startswith("UPI is working normally right now.") and "15:30" not in r["answer"]
    r = status_client.post("/api/chat", json={"question": "Was UPI down at 3:40 pm on 20 Nov?", "session_id": f"t-real-{uuid.uuid4().hex[:8]}"}).json()
    assert r["answer"].startswith("There was a disruption to UPI on 20 Nov 2026 from 15:30 to 15:56, which covers 15:40. It has since recovered.")


def test_admin_can_replay_a_recorded_incident_live_on_the_real_clock(status_client, monkeypatch):
    from helpdesk import services

    monkeypatch.setattr(services().settings, "demo_now", "")      # real date and time, as in the demo
    ask = lambda q: status_client.post("/api/chat", json={"question": q, "session_id": f"t-live-{uuid.uuid4().hex[:8]}"}).json()["answer"]
    admin = {"Authorization": f"Bearer {login(status_client, 'admin', 'Admin@123', 'admin').json()['token']}"}
    eng = {"Authorization": f"Bearer {login(status_client, 'eng.arjun', 'Engineer@123', 'engineer').json()['token']}"}
    assert status_client.post("/api/demo/live-incident", json={"incident_id": "INC-06"}, headers=eng).status_code == 403
    status_client.delete("/api/demo/live-incident", headers=admin)
    try:
        assert ask("Is UPI down?").startswith("UPI is working normally right now.")
        r = status_client.post("/api/demo/live-incident", json={"incident_id": "INC-06"}, headers=admin).json()
        assert r["live"]["id"] == "INC-06" and r["live"]["active"]
        a = ask("Is UPI down?")
        assert a.startswith("UPI is disrupted right now.") and r["live"]["since"][11:] in a
        assert ask("Is NEFT working?").startswith("NEFT is working normally right now.")
        assert status_client.get("/api/incidents", headers=eng).json()["live"]["id"] == "INC-06"
    finally:
        status_client.delete("/api/demo/live-incident", headers=admin)
    assert ask("Is UPI down?").startswith("UPI is working normally right now.")


def test_chat_request_nobody_accepts_in_time_is_cancelled(status_client, monkeypatch):
    import time

    memory = services().memory
    monkeypatch.setattr(memory, "ACCEPT_TIMEOUT", 1.0)   # 3 minutes in the app (HANDOFF_ACCEPT_SECONDS)
    session = f"t-timeout-{uuid.uuid4().hex[:8]}"
    r = _ask(status_client, "I want to talk to a human agent please", session)
    hid = r["handoff"]["id"]
    eng = {"Authorization": "Bearer " + login(status_client, "eng.arjun", "Engineer@123", "engineer").json()["token"]}
    assert any(h["id"] == hid for h in status_client.get("/api/handoffs", headers=eng).json()["items"])
    time.sleep(1.3)
    seen = status_client.get(f"/api/chat/{session}/agent").json()["handoff"]
    assert seen["id"] == hid and seen["status"] == "cancelled"                       # the customer is told
    inbox = status_client.get("/api/handoffs", headers=eng).json()
    assert not any(h["id"] == hid for h in inbox["items"])                           # gone from the engineers' list
    assert status_client.post(f"/api/handoffs/{hid}/accept", headers=eng).status_code == 410
    assert next(a for a in memory.audit() if a["handoff"] == hid)["resolution"].startswith("Hand-over cancelled")
    again = _ask(status_client, "Please connect me to an agent", session)            # asking again starts a fresh request
    assert again["handoff"]["id"] != hid and again["handoff"]["status"] == "waiting_for_agent"


def test_chat_request_is_cancelled_when_the_engineer_goes_away(status_client):
    memory = services().memory
    saved = dict(memory.agents)
    memory.agents.clear()
    try:
        eng = {"Authorization": "Bearer " + login(status_client, "eng.kavya", "Engineer@123", "engineer").json()["token"]}
        status_client.post("/api/agents/presence", json={"available": True}, headers=eng)
        session = f"t-away-{uuid.uuid4().hex[:8]}"
        r = _ask(status_client, "I want to talk to a human agent please", session)
        assert r["handoff"]["status"] == "waiting_for_agent"
        status_client.post("/api/agents/presence", json={"available": False}, headers=eng)   # Away, or Sign out
        assert status_client.get(f"/api/chat/{session}/agent").json()["handoff"]["status"] == "cancelled"
    finally:
        memory.agents.clear()
        memory.agents.update(saved)


def test_an_accepted_chat_is_not_cancelled(status_client, monkeypatch):
    import time

    memory = services().memory
    monkeypatch.setattr(memory, "ACCEPT_TIMEOUT", 0.5)
    session = f"t-kept-{uuid.uuid4().hex[:8]}"
    hid = _ask(status_client, "I want to talk to a human agent please", session)["handoff"]["id"]
    eng = {"Authorization": "Bearer " + login(status_client, "eng.arjun", "Engineer@123", "engineer").json()["token"]}
    assert status_client.post(f"/api/handoffs/{hid}/accept", headers=eng).json()["status"] == "accepted"
    time.sleep(0.8)
    assert status_client.get(f"/api/chat/{session}/agent").json()["handoff"]["status"] == "accepted"


def test_messages_after_hand_over_go_to_the_engineer(client):
    """Once a chat is handed over, the customer's messages (even "Ok") reach the engineer, never the off-topic decline."""
    sid = "p-relay-" + uuid.uuid4().hex[:6]
    first = client.post("/api/chat", json={"question": "Connect me to an agent", "session_id": sid, "role": "customer"}).json()
    assert first["handoff"] and first["handoff"]["status"] == "waiting_for_agent"
    hid = first["handoff"]["id"]

    waiting = client.post("/api/chat", json={"question": "Ok", "session_id": sid, "role": "customer"}).json()
    assert waiting["relayed"] and waiting["intent"] != "refuse" and "support agent" in waiting["answer"]
    assert "I can only help with banking" not in waiting["answer"]

    token = login(client, "eng.arjun", "Engineer@123", "engineer").json()["token"]
    staff = {"Authorization": f"Bearer {token}"}
    assert client.post(f"/api/handoffs/{hid}/accept", headers=staff).status_code == 200
    joined = client.post("/api/chat", json={"question": "Ok, my card is still blocked", "session_id": sid, "role": "customer"}).json()
    assert joined["relayed"] and joined["answer"] == "" and joined["agent"]

    convo = client.get("/api/handoffs", headers=staff).json()["items"]
    texts = [m["text"] for h in convo if h["id"] == hid for m in h["conversation"] if m["sender"] == "customer"]
    assert "Ok" in texts and "Ok, my card is still blocked" in texts

    client.post(f"/api/handoffs/{hid}/resolve", headers=staff)
    after = client.post("/api/chat", json={"question": "How do I block a lost debit card?", "session_id": sid, "role": "customer"}).json()
    assert not after.get("relayed") and after["sources"]   # a closed chat goes back to the help desk


@pytest.mark.parametrize("text", ["Ok", "okay", "Got it", "fine", "ok sure", "Alright!", "ok I will wait", "Ok, waiting for the agent", "ok thank you"])
def test_acknowledgements_are_never_declined(text):
    r = services().agent.run(text, session_id="p-ack-" + uuid.uuid4().hex[:6], role="customer")
    assert r["intent"] == "answer" and r.get("small_talk") and ("anything else" in r["answer"] or "welcome" in r["answer"])
