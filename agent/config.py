
import os
from pathlib import Path

import yaml

RULES_PATH = Path(os.environ.get("RULES_PATH", "/app/configs/rules.yaml"))
PERSONA_PATH = Path(os.environ.get("PERSONA_PATH", "/app/configs/persona.yaml"))

def load_rules() -> dict:
    with open(RULES_PATH) as f:
        return yaml.safe_load(f)


def load_persona(name: str) -> str:
    with open(PERSONA_PATH) as f:
        personas = yaml.safe_load(f)
    return personas.get(name, {}).get("description", "")