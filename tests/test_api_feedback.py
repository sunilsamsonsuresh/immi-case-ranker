"""Tests for POST /feedback in api/api_server.py.

These tests do not use MongoDB. They swap in fake database functions:
- one saved ranking with two cases,
- a list that remembers every feedback that was saved.
"""

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from api import api_server

# A test client calls the API directly, without starting a server.
client = TestClient(api_server.app)


# ---- Test data and fake database ----

SAVED_RANKING_ID = "6750a1b2c3d4e5f601234567"

SAVED_RANKING = {
    "agent_id": "AGT-01",
    "model_version": "run-001",
    "cases": [
        {"case_id": "CASE-1", "rank": 1, "urgency_score": 95},
        {"case_id": "CASE-2", "rank": 2, "urgency_score": 40},
    ],
}


@pytest.fixture
def saved_feedback(monkeypatch):
    """Swap the database for fakes. Returns the list of saved feedback."""
    saved = []

    def fake_load_prediction(prediction_id):
        if prediction_id == SAVED_RANKING_ID:
            return SAVED_RANKING
        return None

    def fake_save_feedback(feedback):
        saved.append(feedback)

    monkeypatch.setattr(api_server.database, "load_prediction", fake_load_prediction)
    monkeypatch.setattr(api_server.database, "save_feedback", fake_save_feedback)
    return saved


def send_feedback(body):
    """Send one /feedback request and return the response."""
    return client.post("/feedback", json=body)


# ---- Feedback that is saved ----

def test_agree_is_saved_with_the_rank(saved_feedback):
    response = send_feedback({"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-2", "verdict": "agree"})

    assert response.status_code == 200
    assert response.json()["status"] == "saved"
    assert response.json()["rank"] == 2

    assert len(saved_feedback) == 1
    saved = saved_feedback[0]
    assert saved["agent_id"] == "AGT-01"
    assert saved["model_version"] == "run-001"
    assert saved["rank"] == 2
    assert saved["urgency_score"] == 40
    assert saved["verdict"] == "agree"
    assert saved["direction"] is None


def test_disagree_with_direction_and_note_is_saved(saved_feedback):
    body = {
        "prediction_id": SAVED_RANKING_ID,
        "case_id": "CASE-1",
        "verdict": "disagree",
        "direction": "less_urgent",
        "note": "Client already sent the documents.",
    }
    response = send_feedback(body)

    assert response.status_code == 200
    saved = saved_feedback[0]
    assert saved["verdict"] == "disagree"
    assert saved["direction"] == "less_urgent"
    assert saved["note"] == "Client already sent the documents."


# ---- Wrong requests give 422 and save nothing ----

def test_wrong_requests_give_422(saved_feedback):
    long_note = "x" * 501
    wrong_bodies = [
        # Unknown verdict.
        {"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "maybe"},
        # Disagree without a direction.
        {"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "disagree"},
        # Disagree with an unknown direction.
        {"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "disagree", "direction": "up"},
        # Agree with a direction.
        {"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "agree", "direction": "more_urgent"},
        # Note too long.
        {"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "agree", "note": long_note},
        # case_id missing.
        {"prediction_id": SAVED_RANKING_ID, "verdict": "agree"},
    ]

    for body in wrong_bodies:
        response = send_feedback(body)
        assert response.status_code == 422, body

    assert len(saved_feedback) == 0


# ---- Unknown ranking or case gives 404 ----

def test_unknown_ranking_gives_404(saved_feedback):
    response = send_feedback({"prediction_id": "not-a-real-id", "case_id": "CASE-1", "verdict": "agree"})
    assert response.status_code == 404
    assert len(saved_feedback) == 0


def test_case_not_in_the_ranking_gives_404(saved_feedback):
    response = send_feedback({"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-99", "verdict": "agree"})
    assert response.status_code == 404
    assert len(saved_feedback) == 0


# ---- Database down gives 503 ----

def test_database_down_gives_503(monkeypatch):
    def database_down(prediction_id):
        raise ServerSelectionTimeoutError("no database")

    monkeypatch.setattr(api_server.database, "load_prediction", database_down)

    response = send_feedback({"prediction_id": SAVED_RANKING_ID, "case_id": "CASE-1", "verdict": "agree"})
    assert response.status_code == 503
