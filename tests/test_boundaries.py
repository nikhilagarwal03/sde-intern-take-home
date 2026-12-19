"""Phase 06 exact boundary tests for rescheduling, months, callers, and action logs."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import DEFAULT_DATA_DIR, DataStore


def test_reschedule_exact_time_and_notice_boundaries(tmp_path: Path) -> None:
    data_copy = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, data_copy)
    sessions_path = data_copy / "sessions.json"
    sessions = json.loads(sessions_path.read_text(encoding="utf-8"))

    # Add synthetic boundary sessions for ST001 relative to meta.now (2026-12-21T10:00:00+05:30)
    template = dict(sessions[0])
    template["student_id"] = "ST001"
    template["status"] = "scheduled"
    sessions.extend(
        [
            {**template, "session_id": "S_AT_NOW", "start": "2026-12-21T10:00:00+05:30"},
            {**template, "session_id": "S_11H59M", "start": "2026-12-21T21:59:59+05:30"},
            {**template, "session_id": "S_EXACT_12H", "start": "2026-12-21T22:00:00+05:30"},
        ]
    )
    sessions_path.write_text(json.dumps(sessions), encoding="utf-8")

    store = DataStore(data_dir=data_copy, actions_log_path=tmp_path / "actions.jsonl")
    c = TestClient(create_app(store=store))

    # Session starting exactly at meta.now -> invalid_request
    r_now = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S_AT_NOW", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert r_now.json()["error"]["code"] == "invalid_request"

    # Session 11h59m59s away -> invalid_request
    r_under = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S_11H59M", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert r_under.json()["error"]["code"] == "invalid_request"

    # Session exactly 12h00m00s away -> allowed
    r_exact = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S_EXACT_12H", "new_datetime": "2026-12-28T17:00:00+05:30"}})
    assert r_exact.json()["ok"] is True

    # new_datetime == meta.now -> invalid_request
    r_new_now = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-21T10:00:00+05:30"}})
    assert r_new_now.json()["error"]["code"] == "invalid_request"

    # new_datetime with UTC Z in future -> allowed
    r_utc = c.post("/tools/reschedule_session", json={"caller_id": "ST001", "role": "teen", "args": {"session_id": "S001", "new_datetime": "2026-12-28T12:00:00Z"}})
    assert r_utc.json()["ok"] is True


def test_monthly_limit_shared_across_authorized_callers_and_month_rollover(client: TestClient, test_store: DataStore) -> None:
    # ST008 has teen ST008, parents P006 and P007, coach C01. Find an upcoming ST008 session.
    listed = client.post("/tools/list_sessions", json={"caller_id": "P006", "role": "parent", "args": {"student_id": "ST008", "status": "upcoming"}})
    sess_id = listed.json()["data"]["sessions"][0]["session_id"]

    # P006 moves once, P007 moves once, ST008 moves once -> 3 total for ST008 in 2026-12
    for cid, role, dt in (
        ("P006", "parent", "2026-12-26T17:00:00+05:30"),
        ("P007", "parent", "2026-12-27T17:00:00+05:30"),
        ("ST008", "teen", "2027-01-05T17:00:00+05:30"),
    ):
        r = client.post("/tools/reschedule_session", json={"caller_id": cid, "role": role, "args": {"session_id": sess_id, "new_datetime": dt}})
        assert r.json()["ok"] is True

    # Coach C01 attempting a 4th reschedule for ST008 in 2026-12 is blocked
    r4 = client.post("/tools/reschedule_session", json={"caller_id": "C01", "role": "coach", "args": {"session_id": sess_id, "new_datetime": "2026-12-29T17:00:00+05:30"}})
    assert r4.json()["error"]["code"] == "invalid_request"

    # Advance meta.now across calendar-month boundary to 2027-01-01 -> allowed again
    ist = timezone(timedelta(hours=5, minutes=30))
    test_store.now = datetime(2027, 1, 1, 10, 0, 0, tzinfo=ist)
    r_jan = client.post("/tools/reschedule_session", json={"caller_id": "C01", "role": "coach", "args": {"session_id": sess_id, "new_datetime": "2027-01-10T17:00:00+05:30"}})
    assert r_jan.json()["ok"] is True


def test_action_log_record_structure_and_no_failed_entries(client: TestClient, test_store: DataStore) -> None:
    # Trigger one failed action and one successful action
    client.post("/tools/log_feedback", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "  "}})
    assert not test_store.actions_log_path.exists()

    client.post("/tools/log_feedback", json={"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "text": "Great session!"}})
    lines = test_store.actions_log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert set(entry.keys()) == {"timestamp", "tool", "caller_id", "role", "args", "result"}
    assert entry["timestamp"] == test_store.now.isoformat()
    assert entry["tool"] == "log_feedback"
    assert entry["result"] == {"feedback_id": "FB-0001", "student_id": "ST001"}
