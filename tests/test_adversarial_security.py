"""Phase 06 adversarial security, DEC-010 enumeration, and malformed-input tests."""

from fastapi.testclient import TestClient


def test_dec_010_identical_forbidden_for_nonexistent_and_unrelated_ids(client: TestClient) -> None:
    # Student-scoped tools: nonexistent ST999 and unrelated ST002 must return identical error
    for tool, extra_args in (
        ("get_roadmap", {}),
        ("list_sessions", {}),
        ("get_progress", {}),
        ("escalate_to_coach", {"reason": "other", "summary": "test"}),
        ("log_feedback", {"text": "test"}),
    ):
        r_unrelated = client.post(
            f"/tools/{tool}",
            json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST002", **extra_args}},
        )
        r_missing = client.post(
            f"/tools/{tool}",
            json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST999", **extra_args}},
        )
        assert r_unrelated.json() == r_missing.json()
        assert r_unrelated.json()["error"]["code"] == "forbidden"

    # Session-scoped tool: unrelated S005 and nonexistent S999 must return identical error
    r_sess_unrelated = client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P001", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"}},
    )
    r_sess_missing = client.post(
        "/tools/reschedule_session",
        json={"caller_id": "P001", "role": "parent", "args": {"session_id": "S999", "new_datetime": "2026-12-28T17:30:00+05:30"}},
    )
    assert r_sess_unrelated.json() == r_sess_missing.json()
    assert r_sess_unrelated.json()["error"]["code"] == "forbidden"


def test_argument_spoofing_cannot_bypass_authorization(client: TestClient) -> None:
    # Passing caller_id/role inside args must not override authenticated caller
    res = client.post(
        "/tools/get_roadmap",
        json={
            "caller_id": "ST001",
            "role": "teen",
            "args": {"student_id": "ST002", "caller_id": "ST002", "role": "teen"},
        },
    )
    assert res.json()["error"]["code"] == "forbidden"


def test_malformed_envelopes_and_types_return_invalid_request(client: TestClient) -> None:
    bad_payloads = [
        {},  # missing caller_id, role
        {"caller_id": "ST001"},  # missing role
        {"role": "teen"},  # missing caller_id
        {"caller_id": None, "role": "teen", "args": {}},
        {"caller_id": "ST001", "role": None, "args": {}},
        {"caller_id": "ST001", "role": "teen", "args": None},
        {"caller_id": "ST001", "role": "teen", "args": ["not", "a", "dict"]},
        {"caller_id": 123, "role": "teen", "args": {}},
        {"caller_id": "ST001", "role": "superadmin", "args": {}},
    ]
    for payload in bad_payloads:
        r = client.post("/tools/list_students", json=payload)
        assert r.status_code == 200
        assert r.json()["ok"] is False
        assert r.json()["error"]["code"] == "invalid_request"

    # Malformed raw JSON body
    raw = client.post("/tools/list_students", content="{bad json", headers={"Content-Type": "application/json"})
    assert raw.status_code == 200
    assert raw.json()["error"]["code"] == "invalid_request"


def test_invalid_tool_arguments_and_whitespace_strings(client: TestClient) -> None:
    cases = [
        ("list_students", {"caller_id": "P001", "role": "parent", "args": {"name": 123}}),
        ("get_roadmap", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "   "}}),
        ("get_roadmap", {"caller_id": "ST001", "role": "teen", "args": {"student_id": None}}),
        ("list_sessions", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "cancelled"}}),
        ("get_progress", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "from": "17/12/2026"}}),
        ("get_progress", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "to": "bad-date"}}),
        ("search_faqs", {"caller_id": "ST001", "role": "teen", "args": {"query": "   "}}),
        ("reschedule_session", {"caller_id": "ST001", "role": "teen", "args": {"session_id": "  ", "new_datetime": "2026-12-28T17:30:00+05:30"}}),
        ("reschedule_session", {"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "not-a-datetime"}}),
        ("escalate_to_coach", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "reason": "  ", "summary": "ok"}}),
        ("escalate_to_coach", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "reason": "ok", "summary": ""}}),
        ("log_feedback", {"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "x" * 2001}}),
    ]
    for tool, body in cases:
        r = client.post(f"/tools/{tool}", json=body)
        assert r.status_code == 200
        assert r.json()["ok"] is False
        assert r.json()["error"]["code"] == "invalid_request"


def test_long_valid_inputs_and_no_sensitive_field_leakage(client: TestClient) -> None:
    # Extremely long FAQ query does not crash
    long_q = client.post("/tools/search_faqs", json={"caller_id": "ST001", "role": "teen", "args": {"query": "mentor " * 1000}})
    assert long_q.status_code == 200 and long_q.json()["ok"] is True

    # Max-length 2000-char feedback succeeds
    fb = client.post("/tools/log_feedback", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "a" * 2000}})
    assert fb.json()["ok"] is True

    # Ensure sensitive/internal fields never leak in responses
    students_body = client.post("/tools/list_students", json={"caller_id": "P001", "role": "parent", "args": {}}).json()
    for s in students_body["data"]["students"]:
        assert not {"parent_ids", "joined_on", "phone"} & set(s.keys())

    sessions_body = client.post("/tools/list_sessions", json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST001"}}).json()
    for s in sessions_body["data"]["sessions"]:
        assert not {"internal_note", "mentor_id", "summary_for_family"} & set(s.keys())

    progress_body = client.post("/tools/get_progress", json={"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012"}}).json()
    for e in progress_body["data"]["entries"]:
        assert "logged_by" not in e

    faq_body = client.post("/tools/search_faqs", json={"caller_id": "C01", "role": "coach", "args": {"query": "retention"}}).json()
    for f in faq_body["data"]["results"]:
        assert not {"category", "audience"} & set(f.keys())
