"""Everything the API does with the MongoDB Atlas database.

- get_database()       connect to the database
- check_database()     answer "is the database there?" for /health
- load_latest_cases()  read one agent's open cases
- save_prediction()    save one ranking
"""

from pymongo import DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from api import settings

# ---- The shared connection ----

# Opening a new connection to Atlas takes a few hundred milliseconds.
# So we open it once, keep it in these two variables, and reuse it for every request.
shared_connection = None
shared_connection_address = ""


# ---- Connect ----

def get_database() -> Database:
    """Return the project database. Stops with a clear error if MONGODB_URI is not set.

    MongoDB creates the database and its collections on the first write,
    so nothing needs to be created in Atlas by hand.
    """
    # "global" lets this function change the two variables above,
    # instead of making new ones that disappear when the function ends.
    global shared_connection, shared_connection_address

    address = settings.get_database_address()
    if address == "":
        raise RuntimeError("Missing setting MONGODB_URI. Add it to your .env file.")

    # Open the connection the first time, or again if the address changed.
    no_connection_yet = shared_connection is None
    address_changed = shared_connection_address != address
    if no_connection_yet or address_changed:
        shared_connection = MongoClient(address, serverSelectionTimeoutMS=5000)
        shared_connection_address = address

    database = shared_connection[settings.DATABASE_NAME]
    return database


# ---- Health check ----

def check_database(timeout_ms: int = 2000) -> str:
    """Return the database state as one word: not_configured, connected or unreachable.

    "ping" is a tiny MongoDB command that only asks "are you there?".
    A short timeout keeps the health check fast if Atlas is down.
    """
    address = settings.get_database_address()
    if address == "":
        return "not_configured"

    connection = MongoClient(address, serverSelectionTimeoutMS=timeout_ms)
    try:
        connection.admin.command("ping")
        return "connected"
    except PyMongoError:
        # Do not return the error text: it can contain the host name.
        return "unreachable"
    finally:
        # "finally" always runs, so the test connection is always closed.
        connection.close()


# ---- Read cases ----

def load_latest_cases(agent_id: str) -> list[dict]:
    """Return the agent's open cases from their most recent weekly snapshot.

    Our data has one snapshot per agent per week (a "ranking group").
    The latest snapshot is the agent's list of open cases right now.
    Returns an empty list if the agent has no cases.
    """
    cases_collection = get_database()["cases"]

    # Find the agent's newest case by snapshot date, to learn the latest snapshot.
    newest_first = [("snapshot_at", DESCENDING)]
    newest_case = cases_collection.find_one({"agent_id": agent_id}, sort=newest_first)
    if newest_case is None:
        return []
    latest_snapshot = newest_case["snapshot_at"]

    # Read all the agent's cases from that snapshot.
    # {"_id": 0} means "leave out MongoDB's own id field".
    search = {"agent_id": agent_id, "snapshot_at": latest_snapshot}
    found_cases = cases_collection.find(search, {"_id": 0})
    return list(found_cases)


# ---- Save a ranking ----

def save_prediction(prediction: dict) -> str:
    """Save one ranking to the "predictions" collection and return its new id as text."""
    predictions_collection = get_database()["predictions"]

    # insert_one() adds an "_id" key to the dict it gets, so give it a copy.
    document = dict(prediction)
    result = predictions_collection.insert_one(document)
    return str(result.inserted_id)
