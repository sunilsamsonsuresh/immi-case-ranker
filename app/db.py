"""MongoDB access: connect to the project database, read cases and save rankings."""

from pymongo import DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app import config

# One shared connection for the whole app. Opening a new connection to Atlas takes
# a few hundred milliseconds, so we open it once and reuse it for every request.
shared_client = None
shared_client_uri = ""


def get_database() -> Database:
    """Return the project database. Stops with a clear error if MONGODB_URI is not set.

    MongoDB creates the database and its collections on the first write,
    so nothing needs to be created in Atlas by hand.
    """
    global shared_client, shared_client_uri

    uri = config.get_mongodb_uri()
    if not uri:
        raise RuntimeError("Missing setting MONGODB_URI. Add it to your .env file.")

    # Open the connection the first time, or again if the setting changed.
    if shared_client is None or shared_client_uri != uri:
        shared_client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        shared_client_uri = uri

    database = shared_client[config.MONGODB_DB_NAME]
    return database


def check_database(timeout_ms: int = 2000) -> str:
    """Return the database state as one word: not_configured, connected or unreachable.

    "ping" is a tiny MongoDB command that only asks "are you there?".
    A short timeout keeps the health check fast if Atlas is down.
    """
    uri = config.get_mongodb_uri()
    if not uri:
        return "not_configured"

    client = MongoClient(uri, serverSelectionTimeoutMS=timeout_ms)
    try:
        client.admin.command("ping")
        return "connected"
    except PyMongoError:
        # Do not return the error text: it can contain the host name.
        return "unreachable"
    finally:
        client.close()


def load_latest_cases(agent_id: str) -> list[dict]:
    """Return the agent's open cases from their most recent weekly snapshot.

    Our data has one snapshot per agent per week (a "ranking group").
    The latest snapshot is the agent's list of open cases right now.
    Returns an empty list if the agent has no cases.
    """
    cases = get_database()["cases"]

    # Find the agent's newest case by snapshot date, to learn the latest snapshot.
    newest_case = cases.find_one({"agent_id": agent_id}, sort=[("snapshot_at", DESCENDING)])
    if newest_case is None:
        return []
    latest_snapshot = newest_case["snapshot_at"]

    # Read all the agent's cases from that snapshot. {"_id": 0} leaves out MongoDB's own id.
    query = {"agent_id": agent_id, "snapshot_at": latest_snapshot}
    found = cases.find(query, {"_id": 0})
    return list(found)


def save_prediction(prediction: dict) -> str:
    """Save one ranking to the "predictions" collection and return its new id as text."""
    predictions = get_database()["predictions"]

    # insert_one() adds an "_id" key to the dict it gets, so give it a copy.
    document = dict(prediction)
    result = predictions.insert_one(document)
    return str(result.inserted_id)
