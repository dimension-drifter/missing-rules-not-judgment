from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GateResult:
    gate: str
    ok: bool
    detail: str


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def git_out(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def git_text(root: Path, *args: str) -> str:
    proc = git_out(root, *args)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "git failed")
    return proc.stdout


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def iter_files(root: Path):
    if not root.exists():
        return
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "__pycache__", ".pytest_cache"} for part in path.parts):
            continue
        if path.suffix.lower() in {".pyc", ".png", ".zip", ".whl"}:
            continue
        yield path


def jsonl_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in read_text(path).splitlines():
        line = line.strip()
        if not line:
            continue
        records.append(json.loads(line))
    return records


def parse_budget(root: Path) -> float | None:
    path = root / "v2" / "config" / "run.yaml"
    if not path.exists():
        return None
    for line in read_text(path).splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped.startswith("budget_usd:"):
            continue
        raw = stripped.split(":", 1)[1].strip().strip("'\"")
        if raw in {"", "null", "None", "~"}:
            return None
        return float(raw)
    return None


def porcelain_entries(root: Path) -> list[tuple[str, str]]:
    text = git_text(root, "status", "--porcelain=v1", "-uall")
    entries = []
    for line in text.splitlines():
        if not line.strip():
            continue
        code = line[:2]
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        entries.append((code, path.replace("\\", "/")))
    return entries


def is_allowed_v2_path(path: str) -> bool:
    normal = path.replace("\\", "/").lstrip("./")
    return normal == "v2" or normal.startswith("v2/") or normal == "docs/v2" or normal.startswith("docs/v2/")


def is_v1_tree_path(path: str) -> bool:
    normal = path.replace("\\", "/").lstrip("./")
    if is_allowed_v2_path(normal):
        return False
    prefixes = (
        "study/",
        "labeling/",
        "tests/",
        "config/",
        "prompts/",
        "data/",
        "labels/",
        "results/",
        "figures/",
        "runs/",
        "docs/",
    )
    exact = {"README.md", "WRITEUP.md", ".gitignore", "requirements.txt", ".gitattributes"}
    return normal in exact or normal.startswith(prefixes)


def arm_seed(section: dict, arm: str) -> int:
    payload = json.dumps(section, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + arm
    return int(hashlib.sha256(payload.encode("utf-8")).hexdigest(), 16)
