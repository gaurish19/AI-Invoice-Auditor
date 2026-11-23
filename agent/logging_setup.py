import logging
import sys
from config import load_rules

_configured = False

def setup_logging() -> None:
    global _configured
    if _configured:
        return

    rules = load_rules()
    log_cfg = rules.get("logging", {})
    level_name = log_cfg.get("log_level", "INFO") if log_cfg.get("enable_audit_log", True) else "WARNING"
    level = getattr(logging, level_name.upper(), logging.INFO)

    logging.basicConfig(
        level=level,
        stream=sys.stdout,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    _configured = True

def get_logger(name: str) -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)