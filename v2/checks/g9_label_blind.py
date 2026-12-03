from __future__ import annotations

import re
from pathlib import Path

from v2.checks.support import GateResult, iter_files

WORDS = re.compile(r"\b(eval|benchmark|experiment|study|oracle|grader)\b", re.I)
LEAK = re.compile(r"(^|[\\/])(oracle|gold|truth|labels?)([\\/]|$)")
KEYS = re.compile(r"""['"](oracle_label|gold|ground_truth|error_record|valid_flag)['"]""")


def _builder_roots(root: Path) -> list[Path]:
    return [root / "v2" / "gen", root / "v2" / "verifiers"]


def check(root: Path) -> GateResult:
    for folder in _builder_roots(root):
        for path in iter_files(folder):
            if path.suffix.lower() not in {".py", ".txt", ".md"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            rel = path.relative_to(root).as_posix()
            judge_template = "/judges/" in f"/{rel}/" or rel.startswith("v2/verifiers/judges/")
            if path.suffix.lower() in {".txt", ".md"} and not judge_template and WORDS.search(text):
                return GateResult("G9", False, rel)
            if path.suffix.lower() == ".py" and (LEAK.search(text) or KEYS.search(text)):
                return GateResult("G9", False, rel)
    return GateResult("G9", True, "prompts stay blind")
