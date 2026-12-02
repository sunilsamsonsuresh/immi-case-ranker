"""FastAPI service.

Endpoints:
    GET  /health  Is the API running, and does MongoDB answer?
    POST /rank    Rank one agent's open cases, most urgent first.

Run locally:  uvicorn app.main:app --reload
Then open http://127.0.0.1:8000/docs to try the endpoints in the browser.
"""

from datetime import datetime, timezone

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from pymongo.errors import PyMongoError

from app import config, db
from ranking.model import load_model, rank_cases

app = FastAPI(title="Immigration Case Ranker", version="0.1.0")

# The model is loaded once, on the first /rank call, and then kept in memory.
# Loading it for every request would be slow.
loaded_model = None


def get_model():
    """Return the model, loading it from disk the first time."""
    global loaded_model
    if loaded_model is None:
        loaded_model = load_model(config.MODEL_PATH)
    return loaded_model


def model_version() -> str:
    """The model's version is the name of its folder, for example "run-001"."""
    return config.MODEL_PATH.parent.name


class RankRequest(BaseModel):
    """What the caller sends to /rank. FastAPI checks it and rejects anything else.

    Example body:  {"agent_id": "AGT-01"}
    """
    agent_id: str


@app.get("/health")
def health() -> dict:
    """Say whether the API is running and whether MongoDB answers.

    The API itself is "ok" even if the database is down, so the response
    tells you which part has the problem.
    """
    return {"status": "ok", "database": db.check_database()}


@app.post("/rank")
def rank(request: RankRequest) -> dict:
    """Rank the agent's open cases from most to least urgent, with 3 reasons each.

    Steps: load the model, read the cases from MongoDB, score them,
    save the ranking to the "predictions" collection, and return it.
    """
    # Step 1: the model. 503 means "the service is not ready", not "you did something wrong".
    try:
        model = get_model()
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="Model file is missing on the server.")

    # Step 2: the agent's open cases from MongoDB.
    try:
        cases = db.load_latest_cases(request.agent_id)
    except (RuntimeError, PyMongoError):
        raise HTTPException(status_code=503, detail="Database is not available.")

    if len(cases) == 0:
        raise HTTPException(status_code=404, detail=f"No cases found for agent {request.agent_id}.")

    # Step 3: score and sort the cases. rank_cases() needs a table, so turn the list into one.
    cases_table = pd.DataFrame(cases)
    ranked_cases = rank_cases(model, cases_table)

    # Step 4: save the ranking, so we can later compare it with what really happened
    # and with the agent's feedback (Phase 4).
    prediction = {
        "agent_id": request.agent_id,
        "snapshot_at": cases[0]["snapshot_at"],
        "model_version": model_version(),
        "created_at": datetime.now(timezone.utc),
        "cases": ranked_cases,
    }
    try:
        prediction_id = db.save_prediction(prediction)
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database is not available.")

    # Step 5: send the ranking back.
    return {
        "prediction_id": prediction_id,
        "agent_id": request.agent_id,
        "snapshot_at": prediction["snapshot_at"],
        "model_version": prediction["model_version"],
        "case_count": len(ranked_cases),
        "cases": ranked_cases,
    }
