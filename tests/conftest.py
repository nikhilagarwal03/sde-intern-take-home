"""Shared pytest fixtures for the Alcovia tool layer tests."""

from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.main import create_app
from app.store import DataStore


@pytest.fixture()
def test_store(tmp_path: Path) -> DataStore:
    """Create an isolated DataStore using a temporary actions_log.jsonl."""
    return DataStore(actions_log_path=tmp_path / "actions_log.jsonl")


@pytest.fixture()
def client(test_store: DataStore) -> TestClient:
    """Create a FastAPI TestClient backed by the isolated DataStore."""
    app = create_app(store=test_store)
    return TestClient(app)
