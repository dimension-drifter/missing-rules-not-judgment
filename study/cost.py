"""Billed tokens and cost from raw provider usage, pre-call cost estimates, and the budget stop."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from study.config import Price


class BudgetExceeded(Exception):
    pass


def _int(usage: Mapping[str, Any], key: str) -> int:
    value = usage.get(key)
    return int(value) if value is not None else 0


def billed_tokens(provider: str, usage: Mapping[str, Any] | None) -> tuple[int, int] | None:
    """Azure and Groq: prompt_tokens and completion_tokens; completion_tokens already include reasoning tokens.
    Gemini: prompt (+ tool-use prompt) tokens, and candidates plus thoughts tokens."""
    if not usage:
        return None
    if provider in ("azure_openai", "groq"):
        return _int(usage, "prompt_tokens"), _int(usage, "completion_tokens")
    if provider == "gemini":
        billed_in = _int(usage, "prompt_token_count") + _int(usage, "tool_use_prompt_token_count")
        billed_out = _int(usage, "candidates_token_count") + _int(usage, "thoughts_token_count")
        return billed_in, billed_out
    raise ValueError(f"unknown provider {provider!r}")


def cost_usd(price: Price, billed_input: int, billed_output: int) -> float:
    return (billed_input * price.input_per_1m + billed_output * price.output_per_1m) / 1_000_000


class Budget:
    """Tracks spend; stops before a fresh call if spent + estimate would exceed budget_usd x stop_fraction."""

    def __init__(self, budget_usd: float | None, stop_fraction: float) -> None:
        self.limit_usd = None if budget_usd is None else budget_usd * stop_fraction
        self.spent_usd = 0.0
        self._outputs: dict[tuple[str, str], list[int]] = defaultdict(list)

    @classmethod
    def from_records(
        cls, budget_usd: float | None, stop_fraction: float, records: Iterable[Mapping[str, Any]]
    ) -> Budget:
        budget = cls(budget_usd, stop_fraction)
        for r in records:
            budget.record(r["provider"], r["model_requested"], r["cost_usd"], r["billed_output_tokens"], r["cached"])
        return budget

    def record(self, provider: str, model: str, cost: float, billed_output: int | None, cached: bool) -> None:
        self.spent_usd += cost
        if not cached and billed_output is not None:
            self._outputs[(provider, model)].append(billed_output)

    def expected_output_tokens(self, provider: str, model: str) -> float:
        history = self._outputs.get((provider, model), [])
        if len(history) < 3:
            return 3000 if provider == "azure_openai" else 2000
        recent = history[-10:]
        return sum(recent) / len(recent)

    def estimate(self, provider: str, model: str, price: Price, messages: Sequence[Mapping[str, str]]) -> float:
        tokens_in = sum(len(m["content"]) for m in messages) // 4
        tokens_out = self.expected_output_tokens(provider, model)
        return (tokens_in * price.input_per_1m + tokens_out * price.output_per_1m) / 1_000_000

    def check(self, estimate_usd: float) -> None:
        if self.limit_usd is not None and self.spent_usd + estimate_usd > self.limit_usd:
            raise BudgetExceeded(
                f"spent ${self.spent_usd:.4f} + estimate ${estimate_usd:.4f} exceeds stop limit ${self.limit_usd:.2f}"
            )
