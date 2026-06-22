from __future__ import annotations

import re
from pathlib import Path
from typing import Dict


def slugify(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    return value[:90] or "requirement"


def save_script(requirement: Dict[str, str], script: str) -> str:
    Path("generated_tests").mkdir(exist_ok=True)
    req_id = slugify(requirement.get("id", "REQ"))
    feature = slugify(requirement.get("feature", "test"))
    path = Path("generated_tests") / f"{req_id}_{feature}.spec.ts"
    path.write_text(script, encoding="utf-8")
    return str(path)
