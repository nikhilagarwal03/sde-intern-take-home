"""Tests for action tools, business rules, action-log safety, and reset."""

import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from app.main import create_app
from app.store import DEFAULT_DATA_DIR, DataStore


def test_reschedule_visibility_repeated_and_monthly_limit(client: TestClient, test_store: DataStore) -> None:
    # Move S001 up to 3 times (allowed), 4th fails (DEC-001)
    for idx, dt in enumerate(
        (
            "2026-12-23T18:00:00+05:30",
            "2026-12-24T18:00:00+05:30",
            "2026-12-25T18:00:00+05:30",
        ),
        start=1,
    ):
        r = client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": dt}})
        assert r.json()["ok"] is True
        assert r.json()["data"]["session"]["start"] == dt

    # Subsequent list_sessions shows updated time
    listed = client.post("/tools/list_sessions", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "upcoming"}})
    s001 = next(s for s in listed.json()["data"]["sessions"] if s["session_id"] == "S001")
    assert s001["start"] == "2026-12-25T18:00:00+05:30"

    # 4th reschedule in same month -> invalid_request
    fourth = client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-26T18:00:00+05:30"}})
    assert fourth.json()["error"]["code"] == "invalid_request"
    assert len(test_store.actions_log_path.read_text(encoding="utf-8").splitlines()) == 3


def test_reschedule_refusals_notice_past_cancelled_naive_and_no_overlap_enforcement(client: TestClient) -> None:
    # S007 is 1.5h after meta.now (< 12h notice) -> invalid_request
    s007 = client.post("/tools/reschedule_session", json={"caller_id": "ST007", "role": "teen", "args": {"session_id": "S007", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert s007.json()["error"]["code"] == "invalid_request"

    # S006 is past-due -> invalid_request
    s006 = client.post("/tools/reschedule_session", json={"caller_id": "ST002", "role": "teen", "args": {"session_id": "S006", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert s006.json()["error"]["code"] == "invalid_request"

    # S009 is cancelled -> invalid_request
    s009 = client.post("/tools/reschedule_session", json={"caller_id": "ST004", "role": "teen", "args": {"session_id": "S009", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert s009.json()["error"]["code"] == "invalid_request"

    # Naive new_datetime -> invalid_request
    naive = client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-28T17:00:00"}})
    assert naive.json()["error"]["code"] == "invalid_request"

    # Past new_datetime -> invalid_request
    past_dt = client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-20T17:00:00+05:30"}})
    assert past_dt.json()["error"]["code"] == "invalid_request"

    # Deferred overlap check (DEC-009): moving S001 to S016's exact time is NOT blocked
    overlap = client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2027-01-05T17:30:00+05:30"}})
    assert overlap.json()["ok"] is True


def test_conflicting_duplicate_session_returns_needs_clarification(tmp_path: Path) -> None:
    data_copy = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, data_copy)
    sessions_path = data_copy / "sessions.json"
    sessions = json.loads(sessions_path.read_text(encoding="utf-8"))
    conflict = dict(sessions[0])
    conflict["mentor_name"] = "Other Mentor"
    sessions.append(conflict)
    sessions_path.write_text(json.dumps(sessions), encoding="utf-8")

    store = DataStore(data_dir=data_copy, actions_log_path=tmp_path / "actions.jsonl")
    c = TestClient(create_app(store=store))
    res = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-29T17:00:00+05:30"}})
    assert res.json()["error"]["code"] == "needs_clarification"


def test_failed_log_write_does_not_mutate_session(client: TestClient, test_store: DataStore, monkeypatch: pytest.MonkeyPatch) -> None:
    orig_start = test_store.sessions_by_id["S001"]["start"]

    def fail_append(_entry: dict) -> None:
        raise OSError("Disk full")

    monkeypatch.setattr(test_store, "append_action", fail_append)
    with pytest.raises(OSError):
        client.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-29T17:00:00+05:30"}})

    assert test_store.sessions_by_id["S001"]["start"] == orig_start


def test_monthly_limit_persists_across_restart_without_state_replay(tmp_path: Path) -> None:
    log_path = tmp_path / "actions_log.jsonl"
    # Pre-seed 1 prior-month reschedule (2026-11) — must NOT count in 2026-12
    log_path.write_text(
        json.dumps(
            {
                "timestamp": "2026-11-15T10:00:00+05:30",
                "tool": "reschedule_session",
                "caller_id": "ST001",
                "role": "teen",
                "args": {"session_id": "S001", "new_datetime": "2026-12-22T18:00:00+05:30"},
                "result": {"session_id": "S001", "student_id": "ST001"},
            }
        )
        + "\n",
        encoding="utf-8",
    )

    store1 = DataStore(actions_log_path=log_path)
    c1 = TestClient(create_app(store=store1))

    # Failed reschedule attempt must NOT count toward the 3/month limit
    failed = c1.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-20T10:00:00+05:30"}})
    assert failed.json()["error"]["code"] == "invalid_request"

    # Perform 3 valid reschedules in 2026-12
    for dt in ("2026-12-23T18:00:00+05:30", "2026-12-24T18:00:00+05:30", "2026-12-25T18:00:00+05:30"):
        ok_res = c1.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": dt}})
        assert ok_res.json()["ok"] is True

    # Simulate server restart: fresh DataStore + TestClient using the same actions_log.jsonl
    store2 = DataStore(actions_log_path=log_path)
    c2 = TestClient(create_app(store=store2))
    # Original JSON start time is restored (no state replay), but 4th reschedule is still blocked
    assert store2.sessions_by_id["S001"]["start"] == "2026-12-22T18:00:00+05:30"
    fourth = c2.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-26T18:00:00+05:30"}})
    assert fourth.json()["error"]["code"] == "invalid_request"

    # POST /reset clears the effective count
    c2.post("/reset")
    after_reset = c2.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-26T18:00:00+05:30"}})
    assert after_reset.json()["ok"] is True


def test_failed_log_write_does_not_consume_task_or_feedback_ids(client: TestClient, test_store: DataStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_append(_entry: dict) -> None:
        raise OSError("Disk full")

    monkeypatch.setattr(test_store, "append_action", fail_append)
    with pytest.raises(OSError):
        client.post("/tools/escalate_to_coach", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "reason": "other", "summary": "Test"}})
    with pytest.raises(OSError):
        client.post("/tools/log_feedback", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "Test"}})

    monkeypatch.undo()
    esc = client.post("/tools/escalate_to_coach", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "reason": "other", "summary": "Test"}})
    fb = client.post("/tools/log_feedback", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "Test"}})
    assert esc.json()["data"]["task"]["task_id"] == "T-0001"
    assert fb.json()["data"]["feedback"]["feedback_id"] == "FB-0001"


def test_paused_student_escalate_coach_feedback_and_reset(client: TestClient, test_store: DataStore) -> None:
    # Paused student ST013 can escalate and log feedback (DEC-004)
    esc = client.post("/tools/escalate_to_coach", json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "reason": "resume_plan", "summary": "Ready to resume."}})
    assert esc.json() == {"ok": True, "data": {"task": {"task_id": "T-0001", "student_id": "ST013", "coach_id": "C03", "reason": "resume_plan"}}}

    # Coach can log feedback for assigned student (DEC-008)
    fb = client.post("/tools/log_feedback", json={"caller_id": "C03", "role": "coach", "args": {"student_id": "ST013", "text": "Parent requested check-in."}})
    assert fb.json() == {"ok": True, "data": {"feedback": {"feedback_id": "FB-0001", "student_id": "ST013"}}}

    # Empty feedback -> invalid_request
    bad_fb = client.post("/tools/log_feedback", json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "text": "   "}})
    assert bad_fb.json()["error"]["code"] == "invalid_request"

    # Reset clears actions_log.jsonl and resets counters
    client.post("/reset")
    assert test_store.actions_log_path.read_text(encoding="utf-8") == ""
    esc2 = client.post("/tools/escalate_to_coach", json={"caller_id": "ST013", "role": "teen", "args": {"student_id": "ST013", "reason": "other", "summary": "Check."}})
    assert esc2.json()["data"]["task"]["task_id"] == "T-0001"
