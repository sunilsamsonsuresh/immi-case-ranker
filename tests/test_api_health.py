"""Tests for GET /health in api/api_server.py: it reports the database state correctly."""

from fastapi.testclient import TestClient

from api.api_server import app

client = TestClient(app)


def test_health_without_database_setting(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "not_configured"}


def test_health_with_unreachable_database(monkeypatch):
    # Port 1 on this machine has no MongoDB, so the ping must fail fast.
    monkeypatch.setenv("MONGODB_URI", "mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=300")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unreachable"}
