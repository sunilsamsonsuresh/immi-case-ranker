"""Phase 3 checks for POST /rank.

These tests do not use MongoDB or the real model file. They swap in:
- fake database functions that return generated cases and remember what was saved,
- a tiny model trained on those cases.
monkeypatch (from pytest) does the swap only for one test, then puts everything back.
"""

import pandas as pd
import pytest
import xgboost as xgb
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

import app.main as main
from data_gen.generate import MAIN_FIRST_MONDAY, generate_dataset
from ranking.features import build_features

client = TestClient(main.app)


@pytest.fixture(scope="module")
def agent_cases():
    """The generated cases of one agent in one week, as MongoDB would return them."""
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
    matrix = xgb.DMatrix(build_features(table), label=table["days_to_nearest_hard_date"] * -1)
    return xgb.train({"max_depth": 2, "seed": 1}, matrix, num_boost_round=5)


@pytest.fixture
def fake_services(monkeypatch, agent_cases, tiny_model):
    """Swap the model and the database for fakes. Returns the list of saved predictions."""
    saved_predictions = []

    def fake_load_latest_cases(agent_id):
        if agent_id == agent_cases[0]["agent_id"]:
            return agent_cases
        return []

    def fake_save_prediction(prediction):
        saved_predictions.append(prediction)
        return "fake-id-1"

    monkeypatch.setattr(main, "get_model", lambda: tiny_model)
    monkeypatch.setattr(main.db, "load_latest_cases", fake_load_latest_cases)
    monkeypatch.setattr(main.db, "save_prediction", fake_save_prediction)
    return saved_predictions


def test_rank_returns_all_cases_in_order(fake_services, agent_cases):
    agent_id = agent_cases[0]["agent_id"]
    response = client.post("/rank", json={"agent_id": agent_id})

    assert response.status_code == 200
    body = response.json()
    assert body["agent_id"] == agent_id
    assert body["prediction_id"] == "fake-id-1"
    assert body["case_count"] == len(agent_cases)

    # Every case comes back once, numbered 1, 2, 3, ... with scores from high to low.
    returned_ids = sorted(case["case_id"] for case in body["cases"])
    expected_ids = sorted(case["case_id"] for case in agent_cases)
    assert returned_ids == expected_ids
    assert [case["rank"] for case in body["cases"]] == list(range(1, len(agent_cases) + 1))
    raw_scores = [case["raw_score"] for case in body["cases"]]
    assert raw_scores == sorted(raw_scores, reverse=True)
    assert len(body["cases"][0]["reasons"]) == 3


def test_rank_saves_the_prediction(fake_services, agent_cases):
    agent_id = agent_cases[0]["agent_id"]
    client.post("/rank", json={"agent_id": agent_id})

    assert len(fake_services) == 1
    saved = fake_services[0]
    assert saved["agent_id"] == agent_id
    assert saved["model_version"] == main.model_version()
    assert len(saved["cases"]) == len(agent_cases)


def test_rank_unknown_agent_gives_404(fake_services):
    response = client.post("/rank", json={"agent_id": "AGT-99"})
    assert response.status_code == 404


def test_rank_without_agent_id_gives_422():
    # 422 is FastAPI's answer when the request body has the wrong shape.
    response = client.post("/rank", json={})
    assert response.status_code == 422


def test_rank_with_database_down_gives_503(monkeypatch, tiny_model):
    def database_down(agent_id):
        raise ServerSelectionTimeoutError("no database")

    monkeypatch.setattr(main, "get_model", lambda: tiny_model)
    monkeypatch.setattr(main.db, "load_latest_cases", database_down)

    response = client.post("/rank", json={"agent_id": "AGT-01"})
    assert response.status_code == 503


def test_rank_with_missing_model_gives_503(monkeypatch):
    def model_missing():
        raise FileNotFoundError("no model")

    monkeypatch.setattr(main, "get_model", model_missing)

    response = client.post("/rank", json={"agent_id": "AGT-01"})
    assert response.status_code == 503
