"""Authorization, privacy, and DEC-010 enumeration-safety tests."""

from fastapi.testclient import TestClient


def test_teen_can_only_access_own_records(client: TestClient) -> None:
    own = client.post("/tools/list_students", json={"caller_id": "ST001", "role": "teen", "args": {}})
    assert [s["student_id"] for s in own.json()["data"]["students"]] == ["ST001"]

    other = client.post("/tools/get_roadmap", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST002"}})
    assert other.json()["error"]["code"] == "forbidden"


def test_parent_multi_student_and_multi_parent_access(client: TestClient) -> None:
    # P004 has ST005 and ST006
    p004 = client.post("/tools/list_students", json={"caller_id": "P004", "role": "parent", "args": {}})
    assert [s["student_id"] for s in p004.json()["data"]["students"]] == ["ST005", "ST006"]

    # ST008 has P006 and P007
    for pid in ("P006", "P007"):
        res = client.post("/tools/list_sessions", json={"caller_id": pid, "role": "parent", "args": {"student_id": "ST008"}})
        assert res.json()["ok"] is True

    # P001 cannot access ST002
    denied = client.post("/tools/get_progress", json={"caller_id": "P001", "role": "parent", "args": {"student_id": "ST002"}})
    assert denied.json()["error"]["code"] == "forbidden"


def test_coach_assigned_vs_unassigned_and_escalate_denied(client: TestClient) -> None:
    c01_list = client.post("/tools/list_students", json={"caller_id": "C01", "role": "coach", "args": {}})
    assert [s["student_id"] for s in c01_list.json()["data"]["students"]] == ["ST001", "ST002", "ST005", "ST008", "ST012"]

    # Unassigned ST003 -> forbidden
    denied = client.post("/tools/get_progress", json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST003"}})
    assert denied.json()["error"]["code"] == "forbidden"

    # Coach cannot escalate to themselves (DEC-006)
    esc = client.post(
        "/tools/escalate_to_coach",
        json={"caller_id": "C01", "role": "coach", "args": {"student_id": "ST001", "reason": "other", "summary": "test"}},
    )
    assert esc.json()["error"]["code"] == "forbidden"


def test_no_id_enumeration_dec_010(client: TestClient) -> None:
    # Nonexistent student ID and unrelated student ID must both return forbidden
    for target in ("ST002", "ST999"):
        r = client.post("/tools/get_roadmap", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": target}})
        assert r.json()["error"]["code"] == "forbidden"

    # Nonexistent session ID and unrelated student's session ID must both return forbidden
    for sess in ("S005", "S999"):
        r = client.post(
            "/tools/reschedule_session",
            json={"caller_id": "P001", "role": "parent", "args": {"session_id": sess, "new_datetime": "2026-12-28T17:30:00+05:30"}},
        )
        assert r.json()["error"]["code"] == "forbidden"


def test_role_mismatch_and_internal_faq_visibility(client: TestClient) -> None:
    # Valid IDs paired with wrong roles -> forbidden
    for cid, wrong_role in (("P001", "teen"), ("C01", "parent"), ("ST001", "coach")):
        mismatch = client.post("/tools/list_students", json={"caller_id": cid, "role": wrong_role, "args": {}})
        assert mismatch.json()["error"]["code"] == "forbidden"

    # Unknown caller IDs -> forbidden
    for cid, role in (("ST999", "teen"), ("P999", "parent"), ("C999", "coach")):
        unknown = client.post("/tools/list_students", json={"caller_id": cid, "role": role, "args": {}})
        assert unknown.json()["error"]["code"] == "forbidden"

    # Internal FAQs (F020, F021) hidden from teen and parent, visible to coach (DEC-007)
    for role, cid in (("teen", "ST001"), ("parent", "P001")):
        r = client.post("/tools/search_faqs", json={"caller_id": cid, "role": role, "args": {"query": "retention discount"}})
        ids = [f["faq_id"] for f in r.json()["data"]["results"]]
        assert "F020" not in ids and "F021" not in ids

    coach_r = client.post("/tools/search_faqs", json={"caller_id": "C01", "role": "coach", "args": {"query": "retention discount"}})
    coach_ids = [f["faq_id"] for f in coach_r.json()["data"]["results"]]
    assert "F020" in coach_ids
