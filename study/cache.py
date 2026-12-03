"""Cache of successful responses only, one JSON file per request_id."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CachedResponse:
    request_id: str
    text: str
    finish_reason: str | None
    usage_raw: dict[str, Any]
    model_returned: str | None
    model_info: dict[str, Any]
    source_call_id: str


class ResponseCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)

    def _path(self, request_id: str) -> Path:
        return self.directory / f"{request_id}.json"

    def get(self, request_id: str) -> CachedResponse | None:
        path = self._path(request_id)
        if not path.exists():
            return None
        with open(path, encoding="utf-8") as f:
            return CachedResponse(**json.load(f))

    def put(self, entry: CachedResponse) -> None:
        if not entry.text.strip():
            raise ValueError("refusing to cache an empty response")
        path = self._path(entry.request_id)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(entry), f, ensure_ascii=False)
        os.replace(tmp, path)
