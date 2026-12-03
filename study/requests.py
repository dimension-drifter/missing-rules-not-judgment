"""Logical requests and their request_id (sha256 of provider, model, settings, messages, retry_round)."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from study.config import RoleConfig

JSON_SETTINGS: dict[str, dict[str, Any]] = {
    "azure_openai": {"response_format": {"type": "json_object"}},
    "groq": {"response_format": {"type": "json_object"}},
    "gemini": {"response_mime_type": "application/json"},
}


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True)
class LogicalRequest:
    provider: str
    model: str
    settings: Mapping[str, Any]
    messages: tuple[Mapping[str, str], ...]
    retry_round: int = 0

    @property
    def request_id(self) -> str:
        payload = {
            "provider": self.provider,
            "model": self.model,
            "settings": dict(self.settings),
            "messages": [dict(m) for m in self.messages],
            "retry_round": self.retry_round,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_request(
    role: RoleConfig, messages: Sequence[Mapping[str, str]], json_mode: bool, retry_round: int = 0
) -> tuple[LogicalRequest, list[str]]:
    """Also returns the setting names left at the provider default: a config value of "default" is never sent."""
    json_keys = set(JSON_SETTINGS[role.provider])
    settings: dict[str, Any] = {}
    defaults: list[str] = []
    for name, value in role.settings.items():
        if value == "default":
            defaults.append(name)
        elif name not in json_keys:
            settings[name] = value
    if json_mode:
        for name, value in JSON_SETTINGS[role.provider].items():
            settings[name] = role.settings.get(name, value)
    for name in role.never_send:
        if name in settings:
            raise ValueError(f"{role.key}: refusing to send {name!r}")
    msgs = tuple({"role": m["role"], "content": nfc(m["content"])} for m in messages)
    return LogicalRequest(role.provider, role.model, settings, msgs, retry_round), sorted(defaults)
