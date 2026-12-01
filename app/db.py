"""MongoDB access.

Phase 0 only needs one thing: check that the database answers.
"""

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app import config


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
