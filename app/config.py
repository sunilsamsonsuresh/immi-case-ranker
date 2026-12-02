"""Project settings, read from environment variables.

Secrets come from the .env file (see .env.example). They are never written in code.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root folder (one level above this "app" folder).
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load .env if it exists. Real environment variables win over .env values.
load_dotenv(PROJECT_ROOT / ".env")

MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME", "immi_case_ranker")

# The model the API serves. Default: the Vertex AI training run that passed the ship gate.
# The folder name ("run-001") is reported as the model version in every ranking.
MODEL_PATH = Path(os.getenv("MODEL_PATH", str(PROJECT_ROOT / "models" / "run-001" / "model.json")))


def get_mongodb_uri() -> str:
    """Return the MongoDB connection string, or "" if it is not set.

    Read at call time (not import time), so tests can change it.
    """
    return os.getenv("MONGODB_URI", "")
