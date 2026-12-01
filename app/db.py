"""MongoDB access: connect to the project database, and check that it answers."""

from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app import config


def get_database() -> Database:
    """Return the project database. Stops with a clear error if MONGODB_URI is not set.

    MongoDB creates the database and its collections on the first write,
    so nothing needs to be created in Atlas by hand.
    """
    uri = config.get_mongodb_uri()
    if not uri:
        raise RuntimeError("Missing setting MONGODB_URI. Add it to your .env file.")
    client = MongoClient(uri)
    database = client[config.MONGODB_DB_NAME]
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
