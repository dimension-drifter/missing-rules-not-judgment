"""Typed loading of .env and config/*.yaml."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
SMOKE_STEP = "smoke"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class RoleConfig:
    key: str
    role: str
    provider: str
    model: str  # the deployment name for Azure
    developer: str
    settings: Mapping[str, Any]
    price_key: str
    expected_model: str | None = None
    never_send: tuple[str, ...] = ()


@dataclass(frozen=True)
class Price:
    input_per_1m: float
    output_per_1m: float


@dataclass(frozen=True)
class RunConfig:
    budget_usd: float | None
    budget_stop_fraction: float
    seed: int
    bootstrap_resamples: int
    scale: str
    run_q4: bool | None


@dataclass(frozen=True)
class ClientConfig:
    sdk_max_retries: int
    max_tries_per_request: int
    json_retry_rounds: int


@dataclass(frozen=True)
class Secrets:
    azure_endpoint: str = field(default="", repr=False)
    azure_api_key: str = field(default="", repr=False)
    groq_api_key: str = field(default="", repr=False)
    gemini_api_key: str = field(default="", repr=False)


@dataclass(frozen=True)
class Config:
    roles: Mapping[str, RoleConfig]
    prices: Mapping[str, Price]
    run: RunConfig
    client: ClientConfig
    secrets: Secrets
    root: Path

    def require_budget(self, step: str) -> None:
        if self.run.budget_usd is None and step != SMOKE_STEP:
            raise ConfigError(f"budget_usd is null in config/run.yaml; only step={SMOKE_STEP!r} may run")

    def role(self, key: str) -> RoleConfig:
        if key not in self.roles:
            raise ConfigError(f"unknown model key {key!r}")
        return self.roles[key]

    def price(self, price_key: str) -> Price:
        if price_key not in self.prices:
            raise ConfigError(f"no price for {price_key!r} in config/prices.yaml")
        return self.prices[price_key]


def _yaml(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a mapping")
    return data


def _role(key: str, role: str, raw: Mapping[str, Any], env: Mapping[str, str]) -> RoleConfig:
    provider = raw["provider"]
    if "model_env" in raw:
        model = env.get(raw["model_env"], "")
        if not model:
            raise ConfigError(f"{key}: {raw['model_env']} is not set in .env")
    else:
        model = raw["model"]
    expected = raw.get("expected_model")
    settings = dict(raw.get("settings") or {})
    never_send = tuple(raw.get("never_send") or ())
    clash = set(settings) & set(never_send)
    if clash:
        raise ConfigError(f"{key}: settings include never_send keys {sorted(clash)}")
    if provider == "azure_openai":
        env_effort = env.get("AZURE_OPENAI_REASONING_EFFORT", "")
        if env_effort and env_effort != settings.get("reasoning_effort"):
            raise ConfigError(f"{key}: AZURE_OPENAI_REASONING_EFFORT={env_effort!r} disagrees with models.yaml")
    return RoleConfig(
        key=key,
        role=role,
        provider=provider,
        model=model,
        developer=raw["developer"],
        settings=settings,
        price_key=f"{provider}/{expected or model}",
        expected_model=expected,
        never_send=never_send,
    )


def load_config(root: Path = ROOT, env: Mapping[str, str] | None = None) -> Config:
    """Without `env`, reads .env and then the process environment (process wins)."""
    if env is None:
        file_env = {k: v for k, v in dotenv_values(root / ".env").items() if v is not None}
        env = {**file_env, **os.environ}
    models = _yaml(root / "config" / "models.yaml")
    prices_raw = _yaml(root / "config" / "prices.yaml")
    run_raw = _yaml(root / "config" / "run.yaml")

    roles: dict[str, RoleConfig] = {}
    for group, role in (("writers", "writer"), ("judges", "judge")):
        for key, raw in models[group].items():
            roles[key] = _role(key, role, raw, env)

    prices: dict[str, Price] = {}
    for key, raw in prices_raw.items():
        if raw.get("input_per_1m") is None or raw.get("output_per_1m") is None:
            raise ConfigError(f"prices.yaml: {key} has a null price")
        prices[key] = Price(float(raw["input_per_1m"]), float(raw["output_per_1m"]))

    budget = run_raw.get("budget_usd")
    run = RunConfig(
        budget_usd=None if budget is None else float(budget),
        budget_stop_fraction=float(run_raw["budget_stop_fraction"]),
        seed=int(run_raw["seed"]),
        bootstrap_resamples=int(run_raw["bootstrap_resamples"]),
        scale=str(run_raw["scale"]),
        run_q4=run_raw.get("run_q4"),
    )
    c = models["client"]
    client = ClientConfig(int(c["sdk_max_retries"]), int(c["max_tries_per_request"]), int(c["json_retry_rounds"]))
    if client.sdk_max_retries != 0:
        raise ConfigError("client.sdk_max_retries must be 0")
    secrets = Secrets(
        azure_endpoint=env.get("AZURE_OPENAI_ENDPOINT", ""),
        azure_api_key=env.get("AZURE_OPENAI_API_KEY", ""),
        groq_api_key=env.get("GROQ_API_KEY", ""),
        gemini_api_key=env.get("GEMINI_API_KEY", ""),
    )
    return Config(roles=roles, prices=prices, run=run, client=client, secrets=secrets, root=root)
