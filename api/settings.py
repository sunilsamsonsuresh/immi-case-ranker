"""The API's settings: database name, database address and which model to use.

Secrets (like the database password) come from the .env file, never from code.
See .env.example for the list of settings.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ---- Step 1: find the project folder and read the .env file ----

# The project folder is one level above this "api" folder.
PROJECT_FOLDER = Path(__file__).resolve().parent.parent

# Read .env if it exists. A real environment variable wins over a value in .env.
load_dotenv(PROJECT_FOLDER / ".env")


# ---- Step 2: the settings ----

DATABASE_NAME = os.getenv("MONGODB_DB_NAME", "immi_case_ranker")

# The model the API serves: its address in the bucket. The API reads it into memory on the first /rank.
# Default: the Vertex AI training run that passed the ship gate.
# This line is the "pointer" to the live model. To serve a new model, change it here and push.
# The run folder name ("run-001") is reported as the model version in every ranking.
default_model_uri = "gs://gcp-projects-dev-516409-immi-ranker/runs/run-001/model/model.json"
MODEL_URI = os.getenv("MODEL_URI", default_model_uri)


def get_database_address() -> str:
    """Return the MongoDB connection string (MONGODB_URI), or "" if it is not set.

    It is read each time this function is called, not once at the start,
    so tests can change it.
    """
    return os.getenv("MONGODB_URI", "")
