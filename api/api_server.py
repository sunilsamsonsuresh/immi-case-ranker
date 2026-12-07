"""The web API. Agents call it to get their cases ranked.

Endpoints:
    GET  /health    Is the API running, and does the database answer?
    POST /rank      Rank one agent's open cases, most urgent first.
    POST /feedback  An agent says if they agree with the rank of one case.

Start it on your Mac:  uvicorn api.api_server:app --reload
Then open http://127.0.0.1:8000/docs to try the endpoints in the browser.
"""

from datetime import datetime, timezone

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from pymongo.errors import PyMongoError

from api import database, model_from_bucket, ranking_log, settings
from case_ranking.build_features import build_features
from case_ranking.score_cases import load_model, rank_cases

# ---- The API itself ----

app = FastAPI(title="Immigration Case Ranker", version="0.1.0")


# ---- The model ----

# The model is read from the bucket once, on the first /rank call, and then kept
# in this variable (in memory). Reading it for every request would be slow.
loaded_model = None


def get_model():
    """Return the model, reading it from the bucket the first time."""
    # "global" lets this function fill in the loaded_model variable above.
    global loaded_model
    if loaded_model is None:
        model_file_bytes = model_from_bucket.read_model_from_bucket(settings.MODEL_URI)
        loaded_model = load_model(model_file_bytes)
    return loaded_model


def model_version() -> str:
    """The model's version is the name of its run folder in the bucket, for example "run-001"."""
    return model_from_bucket.model_version_from_uri(settings.MODEL_URI)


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
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Model is not available: it could not be read from the bucket.")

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

    # Step 5: print one log line per case. Google copies these lines into BigQuery,
    # for the weekly drift check (see api/ranking_log.py).
    features = build_features(cases_table)
    case_ids = cases_table["case_id"].astype(str).tolist()
    ranking_log.log_ranking(
        prediction_id=prediction_id,
        agent_id=agent_id,
        model_version=prediction["model_version"],
        snapshot_at=snapshot_at,
        ranked_cases=ranked_cases,
        features=features,
        case_ids=case_ids,
    )

    # Step 6: send the ranking back.
    answer = {
        "prediction_id": prediction_id,
        "agent_id": agent_id,
        "snapshot_at": snapshot_at,
        "model_version": prediction["model_version"],
        "case_count": len(ranked_cases),
        "cases": ranked_cases,
    }
    return answer


# ---- What a caller sends to /feedback ----

class FeedbackRequest(BaseModel):
    """The body of a /feedback request. Examples:

        {"prediction_id": "6750a1b2...", "case_id": "CASE-4903", "verdict": "agree"}
        {"prediction_id": "6750a1b2...", "case_id": "CASE-4903", "verdict": "disagree",
         "direction": "less_urgent", "note": "Client already sent the documents."}

    "direction" and "note" can be left out; then they are None (Python's "nothing").
    """
    prediction_id: str
    case_id: str
    verdict: str
    direction: str | None = None
    note: str | None = None


# The only values allowed in the request.
ALLOWED_VERDICTS = ["agree", "disagree"]
ALLOWED_DIRECTIONS = ["more_urgent", "less_urgent"]
LONGEST_NOTE = 500  # characters


# ---- Endpoint: POST /feedback ----

@app.post("/feedback")
def feedback(request: FeedbackRequest) -> dict:
    """Save an agent's answer to "is this case ranked right?" for one case of one ranking."""

    # Step 1: check the answer makes sense. Error 422 means "your request is wrong".
    if request.verdict not in ALLOWED_VERDICTS:
        raise HTTPException(status_code=422, detail="verdict must be 'agree' or 'disagree'.")

    if request.verdict == "disagree" and request.direction not in ALLOWED_DIRECTIONS:
        raise HTTPException(
            status_code=422,
            detail="When you disagree, direction must be 'more_urgent' or 'less_urgent'.",
        )

    if request.verdict == "agree" and request.direction is not None:
        raise HTTPException(status_code=422, detail="Leave out direction when you agree.")

    if request.note is not None and len(request.note) > LONGEST_NOTE:
        raise HTTPException(status_code=422, detail=f"note can be at most {LONGEST_NOTE} characters.")

    # Step 2: find the ranking the agent is talking about.
    try:
        prediction = database.load_prediction(request.prediction_id)
    except (RuntimeError, PyMongoError):
        raise HTTPException(status_code=503, detail="Database is not available.")

    if prediction is None:
        raise HTTPException(status_code=404, detail=f"No ranking with id {request.prediction_id}.")

    # Step 3: find the case inside that ranking.
    ranked_case = None
    for case in prediction["cases"]:
        if case["case_id"] == request.case_id:
            ranked_case = case

    if ranked_case is None:
        raise HTTPException(
            status_code=404,
            detail=f"Case {request.case_id} is not in ranking {request.prediction_id}.",
        )

    # Step 4: save the feedback. We also copy what the model said about the case
    # (its rank and score), so later reports need no extra lookups.
    feedback_record = {
        "prediction_id": request.prediction_id,
        "case_id": request.case_id,
        "agent_id": prediction["agent_id"],
        "model_version": prediction["model_version"],
        "rank": ranked_case["rank"],
        "urgency_score": ranked_case["urgency_score"],
        "verdict": request.verdict,
        "direction": request.direction,
        "note": request.note,
        "created_at": datetime.now(timezone.utc),
    }
    try:
        database.save_feedback(feedback_record)
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Database is not available.")

    # Step 5: confirm what was saved.
    answer = {
        "status": "saved",
        "prediction_id": request.prediction_id,
        "case_id": request.case_id,
        "rank": ranked_case["rank"],
        "verdict": request.verdict,
        "direction": request.direction,
    }
    return answer
