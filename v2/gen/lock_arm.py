"""Freeze the T2 section and derive the test seed from that section."""

from __future__ import annotations

import json
from pathlib import Path

from v2.checks.support import arm_seed, sha256_file

IMAGE = "sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535"


def _listed(root: Path) -> list[Path]:
    roots = [
        root / "v2" / "config",
        root / "v2" / "gen",
        root / "v2" / "worlds",
        root / "v2" / "oracle",
        root / "v2" / "verifiers",
        root / "v2" / "schemas",
    ]
    found = [root / "v2" / "prereg" / "PREREG.md", root / "v2" / "analysis" / "prereg_analysis.py", root / "v2" / "data" / "dev" / "t2_authors.jsonl"]
    for folder in roots:
        for path in folder.rglob("*"):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            found.append(path)
    return sorted(found)


def freeze(root: Path, paths: list[Path], image: str) -> int:
    files = {path.relative_to(root).as_posix(): sha256_file(path) for path in paths}
    section = {"files": files, "image": image}
    lock_path = root / "v2" / "prereg" / "LOCK.json"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.is_file() else {}
    existing["t2"] = section
    lock_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    seed = arm_seed(section, "t2")
    seed_path = root / "v2" / "data" / "test" / "t2" / "SEEDS.json"
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text(json.dumps({"seed": seed}) + "\n", encoding="utf-8")
    return seed


def freeze_t2(root: Path) -> dict:
    seed = freeze(root, _listed(root), IMAGE)
    return {"files": len(_listed(root)), "seed": seed}


def freeze_t2b(root: Path) -> dict:
    paths = _listed(root)
    extra = root / "v2" / "data" / "dev" / "t2b_authors.jsonl"
    if extra.is_file() and extra not in paths:
        paths = sorted([*paths, extra])
    files = {path.relative_to(root).as_posix(): sha256_file(path) for path in paths}
    section = {"files": files, "image": IMAGE}
    lock_path = root / "v2" / "prereg" / "LOCK.json"
    existing = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.is_file() else {}
    existing["t2b"] = section
    lock_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    seed = arm_seed(section, "t2b")
    seed_path = root / "v2" / "data" / "test" / "t2b" / "SEEDS.json"
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text(json.dumps({"seed": seed}) + "\n", encoding="utf-8")
    return {"files": len(paths), "seed": seed}
