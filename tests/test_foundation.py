"""Phase 04 foundation tests: startup, DataStore normalization, schemas, errors, and reset."""

from datetime import date, datetime, timezone, timedelta
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest

from app.errors import ToolError
from app.store import DEFAULT_DATA_DIR, DataStore, parse_aware_datetime


def test_datastore_loads_all_datasets(test_store: DataStore) -> None:
    assert len(test_store.students_by_id) == 15
    assert len(test_store.parents_by_id) == 15
    assert len(test_store.coaches_by_id) == 3
    assert len(test_store.roadmaps_by_student) == 14
    assert "ST015" not in test_store.roadmaps_by_student
    # 69 raw records, 1 identical duplicate (S057) -> 68 unique sessions
    assert len(test_store.sessions_by_id) == 68
    assert len(test_store.conflicting_session_ids) == 0
    assert sum(len(v) for v in test_store.progress_logs_by_student.values()) == 57
    assert len(test_store.faqs) == 24


def test_meta_now_is_loaded_instead_of_system_clock(test_store: DataStore) -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    expected = datetime(2026, 12, 21, 10, 0, 0, tzinfo=ist)
    assert test_store.now == expected
    assert test_store.meta["timezone"] == "Asia/Kolkata"


def test_normalization_of_messy_records(test_store: DataStore) -> None:
    # Lowercase st003 in L010 is normalized to ST003
    st003_logs = {entry["log_id"]: entry for entry in test_store.progress_logs_by_student["ST003"]}
    assert "L010" in st003_logs
    assert st003_logs["L010"]["student_id"] == "ST003"

    # DD/MM/YYYY dates in L006, L023, L042 are normalized to YYYY-MM-DD
    st002_logs = {entry["log_id"]: entry for entry in test_store.progress_logs_by_student["ST002"]}
    assert st002_logs["L006"]["date"] == "2026-12-17"
    assert st002_logs["L006"]["_date_obj"] == date(2026, 12, 17)

    # UTC 'Z' timestamps in S007 and S008 are parsed as timezone-aware datetimes
    s007 = test_store.sessions_by_id["S007"]
    assert s007["_start_dt"].utcoffset() == timedelta(0)
    assert s007["_start_dt"] > test_store.now


def test_duplicate_session_handling(tmp_path: Path) -> None:
    data_copy = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, data_copy)

    # Add a conflicting duplicate for S001
    sessions_path = data_copy / "sessions.json"
    sessions = json.loads(sessions_path.read_text(encoding="utf-8"))
    conflict = dict(sessions[0])
    conflict["mentor_name"] = "Different Mentor"
    sessions.append(conflict)
    sessions_path.write_text(json.dumps(sessions), encoding="utf-8")

    store = DataStore(data_dir=data_copy, actions_log_path=tmp_path / "actions.jsonl")
    assert "S001" in store.conflicting_session_ids
    # Identical duplicate S057 is deduplicated, not flagged as conflicting
    assert "S057" not in store.conflicting_session_ids


def test_missing_or_malformed_json_fails_fast(tmp_path: Path) -> None:
    # Missing file
    with pytest.raises(FileNotFoundError):
        DataStore(data_dir=tmp_path, actions_log_path=tmp_path / "actions.jsonl")

    # Malformed JSON
    data_copy = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA_DIR, data_copy)
    (data_copy / "students.json").write_text("{bad json", encoding="utf-8")
    with pytest.raises(ValueError):
        DataStore(data_dir=data_copy, actions_log_path=tmp_path / "actions.jsonl")


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError):
        parse_aware_datetime("2026-12-28T17:30:00")


def test_get_tools_returns_all_eight_schemas(client: TestClient) -> None:
    resp = client.get("/tools")
    assert resp.status_code == 200
    body = resp.json()
    tools = body["tools"]
    assert len(tools) == 8
    names = [t["name"] for t in tools]
    assert names == [
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    ]
    progress_tool = next(t for t in tools if t["name"] == "get_progress")
    props = progress_tool["parameters"]["properties"]
    assert "from" in props and "to" in props


def test_tool_dispatch_unknown_tool_and_error_envelopes(client: TestClient) -> None:
    # Unknown tool -> not_found
    resp = client.post(
        "/tools/unknown_tool",
        json={"caller_id": "P001", "role": "parent", "args": {}},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert resp.json()["error"]["code"] == "not_found"

    # Invalid role -> invalid_request
    bad_role = client.post(
        "/tools/list_students",
        json={"caller_id": "P001", "role": "admin", "args": {}},
    )
    assert bad_role.status_code == 200
    assert bad_role.json()["ok"] is False
    assert bad_role.json()["error"]["code"] == "invalid_request"

    # Blank caller_id -> invalid_request
    blank_caller = client.post(
        "/tools/list_students",
        json={"caller_id": "   ", "role": "parent", "args": {}},
    )
    assert blank_caller.status_code == 200
    assert blank_caller.json()["ok"] is False
    assert blank_caller.json()["error"]["code"] == "invalid_request"


def test_reset_restores_initial_state(client: TestClient, test_store: DataStore) -> None:
    # Mutate in-memory state, counters, and action log
    test_store.sessions_by_id["S001"]["start"] = "2027-02-01T10:00:00+05:30"
    assert test_store.next_task_id() == "T-0001"
    assert test_store.next_feedback_id() == "FB-0001"
    test_store.append_action({"tool": "log_feedback", "student_id": "ST010"})
    assert test_store.actions_log_path.read_text(encoding="utf-8").strip() != ""

    resp = client.post("/reset")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "data": {"reset": True}}

    # Verify restored state
    assert test_store.sessions_by_id["S001"]["start"] == "2026-12-22T18:00:00+05:30"
    assert test_store.task_counter == 0
    assert test_store.feedback_counter == 0
    assert test_store.actions_log_path.read_text(encoding="utf-8") == ""


def test_corrupt_or_non_object_lines_in_actions_log_do_not_crash_startup(tmp_path: Path) -> None:
    log_path = tmp_path / "actions_log.jsonl"
    log_path.write_text("not-json\nnull\n[1, 2, 3]\n", encoding="utf-8")
    store = DataStore(actions_log_path=log_path)
    assert len(store.students_by_id) == 15
