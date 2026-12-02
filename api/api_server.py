"""The web API. Agents call it to get their cases ranked.

Endpoints:
    GET  /health  Is the API running, and does the database answer?
    POST /rank    Rank one agent's open cases, most urgent first.

Start it on your Mac:  uvicorn api.api_server:app --reload
Then open http://127.0.0.1:8000/docs to try the endpoints in the browser.
"""

from datetime import datetime, timezone

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from pymongo.errors import PyMongoError

from api import database, settings
from case_ranking.score_cases import load_model, rank_cases

# ---- The API itself ----

app = FastAPI(title="Immigration Case Ranker", version="0.1.0")


# ---- The model ----

# The model is loaded once, on the first /rank call, and then kept in this variable.
# Loading it from disk for every request would be slow.
loaded_model = None


def get_model():
    """Return the model, loading it from disk the first time."""
    # "global" lets this function fill in the loaded_model variable above.
    global loaded_model
    if loaded_model is None:
        loaded_model = load_model(settings.MODEL_PATH)
    return loaded_model


def model_version() -> str:
    """The model's version is the name of its folder, for example "run-001"."""
    model_folder = settings.MODEL_PATH.parent
    return model_folder.name


# ---- What a caller sends to /rank ----

class RankRequest(BaseModel):
    """The body of a /rank request. Example:  {"agent_id": "AGT-01"}

    FastAPI needs this small class: it checks every request against it,
    and rejects a request without an agent_id (error 422).
    """
    agent_id: str


# ---- Endpoint: GET /health ----

# The line starting with @ tells FastAPI: "call this function for GET /health".
@app.get("/health")
def health() -> dict:
    """Say whether the API is running and whether the database answers.

    The API itself is "ok" even if the database is down, so the answer
    tells you which part has the problem.
    """
    database_state = database.check_database()
    return {"status": "ok", "database": database_state}


# ---- Endpoint: POST /rank ----

@app.post("/rank")
def rank(request: RankRequest) -> dict:
    """Rank the agent's open cases from most to least urgent, with 3 reasons each."""
    agent_id = request.agent_id

    # Step 1: get the model.
    # Error 503 means "the server is not ready", not "you did something wrong".
    try:
        model = get_model()
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="Model file is missing on the server.")

    # Step 2: read the agent's open cases from the database.
    try:
        cases = database.load_latest_cases(agent_id)
    except (RuntimeError, PyMongoError):
        raise HTTPException(status_code=503, detail="Database is not available.")

    if len(cases) == 0:
        raise HTTPException(status_code=404, detail=f"No cases found for agent {agent_id}.")

    # Step 3: score and sort the cases. rank_cases() needs a table, so turn the list into one.
    cases_table = pd.DataFrame(cases)
    ranked_cases = rank_cases(model, cases_table)

    # Step 4: save the ranking, so we can later compare it with what really happened
    # and with the agent's feedback (Phase 4).
    snapshot_at = cases[0]["snapshot_at"]
    prediction = {
        "agent_id": agent_id,
        "snapshot_at": snapshot_at,
        "model_version": model_version(),
        "created_at": datetime.now(timezone.utc),
        "cases": ranked_cases,
    }
    try:
        prediction_id = database.save_prediction(prediction)
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database is not available.")

    # Step 5: send the ranking back.
    answer = {
        "prediction_id": prediction_id,
        "agent_id": agent_id,
        "snapshot_at": snapshot_at,
        "model_version": prediction["model_version"],
        "case_count": len(ranked_cases),
        "cases": ranked_cases,
    }
    return answer
