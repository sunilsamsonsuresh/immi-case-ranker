"""FastAPI service. Phase 0 has one endpoint: GET /health.

Run locally:  uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.db import check_database

app = FastAPI(title="Immigration Case Ranker", version="0.1.0")


@app.get("/health")
def health() -> dict:
    """Say whether the API is running and whether MongoDB answers.

    The API itself is "ok" even if the database is down, so the response
    tells you which part has the problem.
    """
    return {"status": "ok", "database": check_database()}
