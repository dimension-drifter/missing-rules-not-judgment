"""Model calls: Azure OpenAI, Groq and Gemini adapters behind one call_model with cache, log, retries and budget."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from study.cache import CachedResponse, ResponseCache
from study.calllog import CallLog, CallRecord, new_call_id, utc_now
from study.config import Config, RoleConfig
from study.cost import Budget, billed_tokens, cost_usd
from study.requests import LogicalRequest, build_request, nfc

EMPTY_CONTENT_ERROR = "empty visible content"


class TransportError(Exception):
    def __init__(self, status: int | None, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    finish_reason: str | None
    usage_raw: dict[str, Any] | None
    model_returned: str | None
    model_info: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    def send(self, request: LogicalRequest) -> ProviderResponse: ...


class _ChatCompletionsProvider:
    def __init__(self, client: Any, error_types: tuple[type[Exception], ...], status_error: type[Exception]) -> None:
        self._client = client
        self._errors = error_types
        self._status_error = status_error

    def send(self, request: LogicalRequest) -> ProviderResponse:
        try:
            resp = self._client.chat.completions.create(
                model=request.model, messages=[dict(m) for m in request.messages], **dict(request.settings)
            )
        except self._errors as e:
            status = getattr(e, "status_code", None) if isinstance(e, self._status_error) else None
            raise TransportError(status, f"{type(e).__name__}: {e}") from e
        choice = resp.choices[0] if resp.choices else None
        return ProviderResponse(
            text=(choice.message.content or "") if choice else "",
            finish_reason=choice.finish_reason if choice else None,
            usage_raw=resp.usage.model_dump(mode="json", exclude_none=True) if resp.usage else None,
            model_returned=resp.model,
            model_info={"id": resp.id, "system_fingerprint": getattr(resp, "system_fingerprint", None)},
        )


class GeminiProvider:
    def __init__(self, api_key: str) -> None:
        from google import genai
        from google.genai import types

        if not api_key:
            raise TransportError(None, "GEMINI_API_KEY is not set")
        self._types = types
        retry_off = types.HttpRetryOptions(attempts=1)
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(retry_options=retry_off))

    def send(self, request: LogicalRequest) -> ProviderResponse:
        import httpx
        from google.genai import errors

        types = self._types
        system = "\n\n".join(m["content"] for m in request.messages if m["role"] == "system")
        contents = [
            types.Content(role="model" if m["role"] == "assistant" else "user", parts=[types.Part(text=m["content"])])
            for m in request.messages
            if m["role"] != "system"
        ]
        config = types.GenerateContentConfig(system_instruction=system or None, **dict(request.settings))
        try:
            resp = self._client.models.generate_content(model=request.model, contents=contents, config=config)
        except errors.APIError as e:
            raise TransportError(e.code, f"{type(e).__name__}: {e}") from e
        except httpx.HTTPError as e:
            raise TransportError(None, f"{type(e).__name__}: {e}") from e
        candidate = resp.candidates[0] if resp.candidates else None
        parts = candidate.content.parts if candidate and candidate.content and candidate.content.parts else []
        text = "".join(p.text for p in parts if p.text and not p.thought)
        finish = candidate.finish_reason if candidate else None
        usage = resp.usage_metadata.model_dump(mode="json", exclude_none=True) if resp.usage_metadata else None
        return ProviderResponse(
            text=text,
            finish_reason=getattr(finish, "name", None if finish is None else str(finish)),
            usage_raw=usage,
            model_returned=resp.model_version,
            model_info={"response_id": resp.response_id},
        )


@dataclass(frozen=True)
class CallResult:
    text: str
    finish_reason: str | None
    usage: dict[str, Any] | None
    billed_input_tokens: int | None
    billed_output_tokens: int | None
    cost_usd: float
    cached: bool
    error: str | None
    call_id: str
    request_id: str
    model_returned: str | None


class Caller:
    def __init__(
        self,
        config: Config,
        providers: Mapping[str, Provider] | None = None,
        cache: ResponseCache | None = None,
        log: CallLog | None = None,
        sleep: Callable[[float], None] = time.sleep,
        backoff_base_s: float = 2.0,
    ) -> None:
        self.config = config
        self._providers: dict[str, Provider] = dict(providers or {})
        self.cache = cache or ResponseCache(config.root / "cache")
        self.log = log or CallLog(config.root / "runs" / "calls.jsonl", config.root / "data" / "raw")
        self.budget = Budget.from_records(config.run.budget_usd, config.run.budget_stop_fraction, self.log.records())
        self._sleep = sleep
        self._backoff_base_s = backoff_base_s

    def _provider(self, name: str) -> Provider:
        if name not in self._providers:
            s = self.config.secrets
            if name == "azure_openai":
                import openai

                if not s.azure_endpoint or not s.azure_api_key:
                    raise TransportError(None, "AZURE_OPENAI_ENDPOINT or AZURE_OPENAI_API_KEY is not set")
                base = s.azure_endpoint.rstrip("/")
                base_url = base + "/" if base.endswith("/openai/v1") else base + "/openai/v1/"
                client = openai.OpenAI(base_url=base_url, api_key=s.azure_api_key, max_retries=0)
                self._providers[name] = _ChatCompletionsProvider(client, (openai.OpenAIError,), openai.APIStatusError)
            elif name == "groq":
                import groq

                if not s.groq_api_key:
                    raise TransportError(None, "GROQ_API_KEY is not set")
                client = groq.Groq(api_key=s.groq_api_key, max_retries=0)
                self._providers[name] = _ChatCompletionsProvider(client, (groq.GroqError,), groq.APIStatusError)
            elif name == "gemini":
                self._providers[name] = GeminiProvider(s.gemini_api_key)
            else:
                raise ValueError(f"unknown provider {name!r}")
        return self._providers[name]

    def call_model(
        self,
        role: str,
        model_key: str,
        messages: Sequence[Mapping[str, str]],
        json_mode: bool,
        purpose: str,
        step: str,
        retry_round: int = 0,
    ) -> CallResult:
        self.config.require_budget(step)
        cfg = self.config.role(model_key)
        if cfg.role != role:
            raise ValueError(f"{model_key} is a {cfg.role}, not a {role}")
        request, defaults = build_request(cfg, messages, json_mode, retry_round)
        common: dict[str, Any] = {
            "request_id": request.request_id,
            "retry_round": retry_round,
            "step": step,
            "purpose": purpose,
            "model_key": model_key,
            "provider": cfg.provider,
            "model_requested": cfg.model,
            "settings_sent": dict(request.settings),
            "settings_provider_default": defaults,
        }

        hit = self.cache.get(request.request_id)
        if hit is not None:
            return self._log_cache_hit(cfg, hit, common)

        price = self.config.price(cfg.price_key)
        max_tries = self.config.client.max_tries_per_request
        for try_index in range(1, max_tries + 1):
            estimate = self.budget.estimate(cfg.provider, cfg.model, price, request.messages)
            self.budget.check(estimate)
            call_id = new_call_id()
            started = time.perf_counter()
            status: int | None = None
            try:
                resp = self._provider(cfg.provider).send(request)
                error = None if resp.text.strip() else EMPTY_CONTENT_ERROR
            except TransportError as e:
                resp = ProviderResponse("", None, None, None)
                error, status = str(e), e.status
            latency_ms = round((time.perf_counter() - started) * 1000)
            text = nfc(resp.text)
            billed = billed_tokens(cfg.provider, resp.usage_raw)
            cost = cost_usd(price, *billed) if billed else 0.0
            record = CallRecord(
                call_id=call_id,
                try_index=try_index,
                model_returned=resp.model_returned,
                model_info=resp.model_info,
                cached=False,
                latency_ms=latency_ms,
                usage_raw=resp.usage_raw,
                billed_input_tokens=billed[0] if billed else None,
                billed_output_tokens=billed[1] if billed else None,
                finish_reason=resp.finish_reason,
                error=error,
                error_status=status,
                cost_usd=cost,
                estimated_cost_usd=estimate,
                timestamp_utc=utc_now(),
                **common,
            )
            self.log.append(record, text)
            self.budget.record(cfg.provider, cfg.model, cost, record.billed_output_tokens, cached=False)
            if error is None:
                self.cache.put(
                    CachedResponse(
                        request.request_id, text, resp.finish_reason, resp.usage_raw or {},
                        resp.model_returned, resp.model_info, call_id,
                    )
                )
            retryable = status is not None and (status == 429 or status >= 500)
            if error is None or not retryable or try_index == max_tries:
                return _result(record, text)
            self._sleep(self._backoff_base_s * 2 ** (try_index - 1))
        raise AssertionError("unreachable")

    def _log_cache_hit(self, cfg: RoleConfig, hit: CachedResponse, common: dict[str, Any]) -> CallResult:
        billed = billed_tokens(cfg.provider, hit.usage_raw)
        record = CallRecord(
            call_id=new_call_id(),
            try_index=0,
            model_returned=hit.model_returned,
            model_info={**hit.model_info, "source_call_id": hit.source_call_id},
            cached=True,
            latency_ms=0,
            usage_raw=hit.usage_raw,
            billed_input_tokens=billed[0] if billed else None,
            billed_output_tokens=billed[1] if billed else None,
            finish_reason=hit.finish_reason,
            error=None,
            error_status=None,
            cost_usd=0.0,
            estimated_cost_usd=None,
            timestamp_utc=utc_now(),
            **common,
        )
        self.log.append(record, hit.text)
        self.budget.record(cfg.provider, cfg.model, 0.0, record.billed_output_tokens, cached=True)
        return _result(record, hit.text)


def _result(record: CallRecord, text: str) -> CallResult:
    return CallResult(
        text=text,
        finish_reason=record.finish_reason,
        usage=record.usage_raw,
        billed_input_tokens=record.billed_input_tokens,
        billed_output_tokens=record.billed_output_tokens,
        cost_usd=record.cost_usd,
        cached=record.cached,
        error=record.error,
        call_id=record.call_id,
        request_id=record.request_id,
        model_returned=record.model_returned,
    )
