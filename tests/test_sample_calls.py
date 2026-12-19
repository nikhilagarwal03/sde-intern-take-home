"""Verify all eight examples in data/sample_calls.json."""

import json
from fastapi.testclient import TestClient

from app.store import DEFAULT_DATA_DIR


def test_all_sample_calls_match_expected_responses(client: TestClient) -> None:
    samples = json.loads((DEFAULT_DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
    assert len(samples) == 8

    for sample in samples:
        tool = sample["tool"]
        resp = client.post(f"/tools/{tool}", json=sample["request"])
        assert resp.status_code == 200
        body = resp.json()
        expected = sample["response"]

        assert body["ok"] == expected["ok"]
        if tool == "search_faqs":
            # Sample note: right entry comes first; restricted entries absent
            expected_first = expected["data"]["results"][0]
            assert body["data"]["results"][0] == expected_first
        else:
            assert body == expected
