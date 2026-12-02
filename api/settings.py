"""The API's settings: database name, database address and which model file to use.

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

# The model the API serves. Default: the Vertex AI training run that passed the ship gate.
# The folder name ("run-001") is reported as the model version in every ranking.
default_model_path = PROJECT_FOLDER / "models" / "run-001" / "model.json"
MODEL_PATH = Path(os.getenv("MODEL_PATH", str(default_model_path)))


def get_database_address() -> str:
    """Return the MongoDB connection string (MONGODB_URI), or "" if it is not set.

    It is read each time this function is called, not once at the start,
    so tests can change it.
    """
    return os.getenv("MONGODB_URI", "")
