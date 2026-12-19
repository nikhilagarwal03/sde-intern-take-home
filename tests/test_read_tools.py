"""Tests for the five read tools and messy-data edge cases."""

from fastapi.testclient import TestClient


def test_list_students_name_filter_and_empty_match(client: TestClient) -> None:
    matched = client.post("/tools/list_students", json={"caller_id": "C01", "role": "coach", "args": {"name": "ishaan"}})
    assert [s["student_id"] for s in matched.json()["data"]["students"]] == ["ST001"]

    # Unrelated student name returns empty list (does not leak)
    empty = client.post("/tools/list_students", json={"caller_id": "P001", "role": "parent", "args": {"name": "Aarav"}})
    assert empty.json() == {"ok": True, "data": {"students": []}}


def test_get_roadmap_missing_for_authorized_student_st015(client: TestClient) -> None:
    res = client.post("/tools/get_roadmap", json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015"}})
    assert res.json()["ok"] is False
    assert res.json()["error"]["code"] == "not_found"


def test_list_sessions_statuses_timezones_and_dedup(client: TestClient) -> None:
    # S006 (ST002) is past-due but status="scheduled" -> must appear in past, NOT upcoming (DEC-002)
    up = client.post("/tools/list_sessions", json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "status": "upcoming"}})
    assert "S006" not in [s["session_id"] for s in up.json()["data"]["sessions"]]

    past = client.post("/tools/list_sessions", json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "status": "past"}})
    assert "S006" in [s["session_id"] for s in past.json()["data"]["sessions"]]

    # S009 (ST004) is future but status="cancelled" -> excluded from upcoming, included when status omitted
    up_st004 = client.post("/tools/list_sessions", json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004", "status": "upcoming"}})
    assert "S009" not in [s["session_id"] for s in up_st004.json()["data"]["sessions"]]
    all_st004 = client.post("/tools/list_sessions", json={"caller_id": "ST004", "role": "teen", "args": {"student_id": "ST004"}})
    assert "S009" in [s["session_id"] for s in all_st004.json()["data"]["sessions"]]

    # S007 (ST007) uses Z (11:30 IST > 10:00 IST) -> appears in upcoming
    up_st007 = client.post("/tools/list_sessions", json={"caller_id": "ST007", "role": "teen", "args": {"student_id": "ST007", "status": "upcoming"}})
    assert "S007" in [s["session_id"] for s in up_st007.json()["data"]["sessions"]]

    # S057 (ST012) deduplicated to 1 entry, internal_note never exposed
    all_st012 = client.post("/tools/list_sessions", json={"caller_id": "ST012", "role": "teen", "args": {"student_id": "ST012"}})
    s057_list = [s for s in all_st012.json()["data"]["sessions"] if s["session_id"] == "S057"]
    assert len(s057_list) == 1
    assert "internal_note" not in s057_list[0]


def test_get_progress_mixed_formats_and_validation(client: TestClient) -> None:
    # ST003 includes L010 (originally lowercase "st003")
    st003 = client.post("/tools/get_progress", json={"caller_id": "ST003", "role": "teen", "args": {"student_id": "ST003"}})
    assert "L010" in [e["log_id"] for e in st003.json()["data"]["entries"]]

    # ST002 includes L006 (originally "17/12/2026") and L057 (2026-12-18) normalized and sorted
    st002 = client.post("/tools/get_progress", json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "from": "2026-12-17", "to": "2026-12-18"}})
    assert [e["log_id"] for e in st002.json()["data"]["entries"]] == ["L006", "L057"]

    # ST015 has 0 logs -> empty list
    st015 = client.post("/tools/get_progress", json={"caller_id": "ST015", "role": "teen", "args": {"student_id": "ST015"}})
    assert st015.json() == {"ok": True, "data": {"entries": []}}

    # from > to -> invalid_request
    bad_range = client.post("/tools/get_progress", json={"caller_id": "ST002", "role": "teen", "args": {"student_id": "ST002", "from": "2026-12-20", "to": "2026-12-01"}})
    assert bad_range.json()["error"]["code"] == "invalid_request"


def test_search_faqs_ranking_and_no_invented_answers(client: TestClient) -> None:
    # F017 (2026-09-01) must rank above F002 (2025-08-10)
    res = client.post("/tools/search_faqs", json={"caller_id": "ST001", "role": "teen", "args": {"query": "reschedule a session"}})
    ids = [f["faq_id"] for f in res.json()["data"]["results"]]
    assert ids[0] == "F017"

    # Conflicting refund FAQs: F018 (2026-07-15) ranks first, F003 (2025-06-01) also preserved with updated_at
    refund = client.post("/tools/search_faqs", json={"caller_id": "ST001", "role": "teen", "args": {"query": "refund policy"}})
    refund_ids = [f["faq_id"] for f in refund.json()["data"]["results"]]
    assert refund_ids[:2] == ["F018", "F003"]

    # Unrelated query -> empty results
    empty = client.post("/tools/search_faqs", json={"caller_id": "ST001", "role": "teen", "args": {"query": "quantum spacecraft"}})
    assert empty.json() == {"ok": True, "data": {"results": []}}
