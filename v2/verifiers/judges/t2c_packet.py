"""Judge packet for t2c. The t2b fields stay, and the rules field is the full rules file."""

from __future__ import annotations

import json
from pathlib import Path

from v2.checks.support import sha256_file
from v2.worlds.t2 import visible_item

RULES_REL = "v2/worlds/t2_rules.md"


class RulesDigestError(RuntimeError):
    pass


def rules_text(root: Path) -> str:
    path = root / RULES_REL
    lock = json.loads((root / "v2" / "prereg" / "LOCK.json").read_text(encoding="utf-8"))
    expected = lock["t2b"]["files"][RULES_REL]
    if sha256_file(path) != expected:
        raise RulesDigestError(RULES_REL)
    return path.read_text(encoding="utf-8")


def packet(root: Path, world, plan: list) -> dict:
    item = visible_item(world, plan)
    item["rules"] = rules_text(root)
    return item
