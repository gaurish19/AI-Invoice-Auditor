from services import db
from logging_setup import get_logger
from state import State

logger = get_logger(__name__)

def monitor_node(state: State) -> dict:
    """Checksum the incoming file and flag whether it's already in the audit trail."""
    checksum = db.compute_checksum(state["file_path"])
    skip = db.checksum_exists(checksum)
    if skip:
        logger.info("Skipping already-processed file %s (checksum=%s)", state["file_path"], checksum)
    return {"file_checksum": checksum, "skip": skip}

def route_duplicate(state: State) -> str:
    return "skip" if state.get("skip") else "extract"


 