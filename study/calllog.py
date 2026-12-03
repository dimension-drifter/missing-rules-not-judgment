"""Call records appended to runs/calls.jsonl; raw response text saved to data/raw/<call_id>.txt."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CallRecord:
    call_id: str
    request_id: str
    try_index: int  # 1..max tries for fresh calls; 0 for a cache hit
    retry_round: int
    step: str
    purpose: str
    model_key: str
    provider: str
    model_requested: str
    model_returned: str | None
    model_info: dict[str, Any]
    settings_sent: dict[str, Any]
    settings_provider_default: list[str]
    cached: bool
    latency_ms: int
    usage_raw: dict[str, Any] | None
    billed_input_tokens: int | None
    billed_output_tokens: int | None
    finish_reason: str | None
    error: str | None
    error_status: int | None
    cost_usd: float
    estimated_cost_usd: float | None
    timestamp_utc: str


def new_call_id() -> str:
    return uuid.uuid4().hex


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class CallLog:
    def __init__(self, path: Path, raw_dir: Path) -> None:
        self.path = path
        self.raw_dir = raw_dir
        path.parent.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)

    def append(self, record: CallRecord, raw_text: str) -> None:
        (self.raw_dir / f"{record.call_id}.txt").write_text(raw_text, encoding="utf-8", newline="")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")

    def records(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)
