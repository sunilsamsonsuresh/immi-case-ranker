"""Tests for POST /rank in api/api_server.py.

These tests do not use MongoDB or the real model file. They swap in:
- fake database functions that return fake cases and remember what was saved,
- a tiny model trained on those cases.
monkeypatch (from pytest) does the swap only for one test, then puts everything back.
"""

import pandas as pd
import pytest
import xgboost as xgb
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from api import api_server
from case_ranking.build_features import build_features
from fake_data.make_fake_cases import MAIN_FIRST_MONDAY, generate_dataset

# A test client calls the API directly, without starting a server.
client = TestClient(api_server.app)


# ---- Test data and fake services ----

@pytest.fixture(scope="module")
def agent_cases():
    """The fake cases of one agent in one week, as MongoDB would return them."""
    cases, outcomes = generate_dataset(40, MAIN_FIRST_MONDAY, 1, seed=21, id_prefix="E")
    first_agent = cases[0]["agent_id"]

    cases_of_agent = []
    for case in cases:
        if case["agent_id"] == first_agent:
            cases_of_agent.append(case)
    return cases_of_agent


@pytest.fixture(scope="module")
def tiny_model(agent_cases):
    """A small model. It only needs to give scores; how good it is does not matter here."""
    table = pd.DataFrame(agent_cases)
    fewer_days_is_more_urgent = table["days_to_nearest_hard_date"] * -1
    matrix = xgb.DMatrix(build_features(table), label=fewer_days_is_more_urgent)
    return xgb.train({"max_depth": 2, "seed": 1}, matrix, num_boost_round=5)


@pytest.fixture
def fake_services(monkeypatch, agent_cases, tiny_model):
    """Swap the model and the database for fakes. Returns the list of saved predictions."""
    saved_predictions = []

    def fake_get_model():
        return tiny_model

    def fake_load_latest_cases(agent_id):
        if agent_id == agent_cases[0]["agent_id"]:
            return agent_cases
        return []

    def fake_save_prediction(prediction):
        saved_predictions.append(prediction)
        return "fake-id-1"

    monkeypatch.setattr(api_server, "get_model", fake_get_model)
    monkeypatch.setattr(api_server.database, "load_latest_cases", fake_load_latest_cases)
    monkeypatch.setattr(api_server.database, "save_prediction", fake_save_prediction)
    return saved_predictions


# ---- Normal requests ----

def test_rank_returns_all_cases_in_order(fake_services, agent_cases):
    agent_id = agent_cases[0]["agent_id"]
    response = client.post("/rank", json={"agent_id": agent_id})

    assert response.status_code == 200
    body = response.json()
    assert body["agent_id"] == agent_id
    assert body["prediction_id"] == "fake-id-1"
    assert body["case_count"] == len(agent_cases)

    # Every case comes back exactly once.
    returned_ids = set()
    for case in body["cases"]:
        returned_ids.add(case["case_id"])
    expected_ids = set()
    for case in agent_cases:
        expected_ids.add(case["case_id"])
    assert returned_ids == expected_ids
    assert len(body["cases"]) == len(agent_cases)

    # Ranks are 1, 2, 3, ... and raw scores go from high to low.
    ranked = body["cases"]
    for position in range(len(ranked)):
        assert ranked[position]["rank"] == position + 1
        if position > 0:
            assert ranked[position]["raw_score"] <= ranked[position - 1]["raw_score"]

    assert len(ranked[0]["reasons"]) == 3


def test_rank_saves_the_prediction(fake_services, agent_cases):
    agent_id = agent_cases[0]["agent_id"]
    client.post("/rank", json={"agent_id": agent_id})

    assert len(fake_services) == 1
    saved = fake_services[0]
    assert saved["agent_id"] == agent_id
    assert saved["model_version"] == api_server.model_version()
    assert len(saved["cases"]) == len(agent_cases)


# ---- Requests that should fail with a clear error ----

def test_rank_unknown_agent_gives_404(fake_services):
    response = client.post("/rank", json={"agent_id": "AGT-99"})
    assert response.status_code == 404


def test_rank_without_agent_id_gives_422():
    # 422 is FastAPI's answer when the request body has the wrong shape.
    response = client.post("/rank", json={})
    assert response.status_code == 422


def test_rank_with_database_down_gives_503(monkeypatch, tiny_model):
    def fake_get_model():
        return tiny_model

    def database_down(agent_id):
        raise ServerSelectionTimeoutError("no database")

    monkeypatch.setattr(api_server, "get_model", fake_get_model)
    monkeypatch.setattr(api_server.database, "load_latest_cases", database_down)

    response = client.post("/rank", json={"agent_id": "AGT-01"})
    assert response.status_code == 503


def test_rank_with_missing_model_gives_503(monkeypatch):
    def model_missing():
        raise FileNotFoundError("no model")

    monkeypatch.setattr(api_server, "get_model", model_missing)

    response = client.post("/rank", json={"agent_id": "AGT-01"})
    assert response.status_code == 503
