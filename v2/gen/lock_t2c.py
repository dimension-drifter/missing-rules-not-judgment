"""Add the t2c lock section without changing the t2 or t2b sections."""

from __future__ import annotations

import json
from pathlib import Path

from v2.checks.support import sha256_file

FILES = (
    "v2/prereg/PREREG.md",
    "v2/verifiers/judges/t2c_packet.py",
    "v2/verifiers/judges/t2_judge.txt",
    "v2/analysis/t2c_analysis.py",
    "v2/analysis/prereg_analysis.py",
    "v2/harness/run_t2c.py",
    "v2/worlds/t2.py",
    "v2/worlds/t2_rules.md",
    "v2/config/models.yaml",
    "v2/config/run.yaml",
    "v2/config/prices.yaml",
    "v2/gen/paid.py",
)


def freeze_t2c(root: Path) -> dict:
    lock_path = root / "v2" / "prereg" / "LOCK.json"
    existing = json.loads(lock_path.read_text(encoding="utf-8"))
    kept = {key: value for key, value in existing.items() if key != "t2c"}
    section = {"files": {rel: sha256_file(root / rel) for rel in FILES}}
    existing = {**kept, "t2c": section}
    lock_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"files": len(section["files"])}
