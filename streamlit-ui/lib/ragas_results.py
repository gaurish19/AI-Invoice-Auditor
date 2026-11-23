import json
import os
from pathlib import Path

RESULTS_DIR = Path(os.environ.get("RAGAS_RESULTS_DIR", "/app/eval_results"))


def list_runs() -> list[dict]:
    """Returns {"stamp", "json_path", "csv_path"} for each saved run,
    newest first, skipping any run whose JSON file is missing/unreadable."""
    if not RESULTS_DIR.exists():
        return []

    runs = []
    for json_path in sorted(RESULTS_DIR.glob("ragas_results_*.json"), reverse=True):
        stamp = json_path.stem.replace("ragas_results_", "")
        csv_path = json_path.with_suffix(".csv")
        runs.append({
            "stamp": stamp,
            "json_path": json_path,
            "csv_path": csv_path if csv_path.exists() else None,
        })
    return runs


def load_run(json_path: Path) -> list[dict]:
    try:
        return json.loads(json_path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
