"""The only paid-call entry point. One process holds the lock, and each request is reserved before it is sent."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from study.calllog import CallLog, CallRecord, new_call_id, utc_now
from study.cache import CachedResponse, ResponseCache
from study.clients import CallResult, Caller, ProviderResponse, TransportError
from study.config import Config
from study.cost import Budget
from study.requests import LogicalRequest, build_request, nfc

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
COMPAT_TIMEOUT_S = 300
ROTATING = ("GROQ", "GEMINI", "OPENROUTER")

RESERVATION_NAME = "reservations.jsonl"
CALL_LOG_NAME = "calls.jsonl"
LOCK_NAME = "paid.lock"


class PaidBusy(RuntimeError):
    pass


class PaidBudget(RuntimeError):
    pass


class PaidRoleStop(RuntimeError):
    pass


class PaidKeysExhausted(RuntimeError):
    pass


def hold_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    if handle.seek(0, 2) == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise PaidBusy("v2/runs/paid.lock is already held") from exc
    return handle


def release_lock(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def output_cap(config: Config, role_key: str) -> int:
    role = config.role(role_key)
    for name in ("max_completion_tokens", "max_output_tokens"):
        value = role.settings.get(name)
        if isinstance(value, int) and value > 0:
            return value
    peak = 0
    for row in _jsonl(config.root / "runs" / CALL_LOG_NAME):
        if row.get("model_key") == role_key and not row.get("cached"):
            billed = row.get("billed_output_tokens") or 0
            peak = max(peak, int(billed))
    if peak:
        return peak * 3
    return 6000


def reservation_usd(config: Config, role_key: str, messages: Sequence[Mapping[str, str]]) -> float:
    role = config.role(role_key)
    price = config.price(role.price_key)
    chars = sum(len(message["content"]) for message in messages)
    one_try = (chars * price.input_per_1m + output_cap(config, role_key) * price.output_per_1m) / 1_000_000
    tries = config.client.max_tries_per_request
    return one_try * tries * 2


def exposure(root: Path) -> tuple[float, float]:
    calls = _jsonl(root / "runs" / CALL_LOG_NAME)
    settled = sum(float(row.get("cost_usd") or 0) for row in calls if not row.get("cached"))
    seen_calls = {row.get("request_id") for row in calls}
    settled_ids = set()
    open_rows: dict[str, float] = {}
    for row in _jsonl(root / "runs" / RESERVATION_NAME):
        request_id = row.get("request_id")
        if not request_id:
            continue
        if row.get("status") == "settled":
            settled_ids.add(request_id)
            open_rows.pop(request_id, None)
        elif row.get("status") == "open" and request_id not in settled_ids:
            open_rows[request_id] = float(row.get("reserved_usd") or 0)
    pending = sum(amount for request_id, amount in open_rows.items() if request_id not in seen_calls)
    return settled, pending


def _settle(root: Path, request_id: str, reserved: float) -> float:
    cost = sum(
        float(row.get("cost_usd") or 0)
        for row in _jsonl(root / "runs" / CALL_LOG_NAME)
        if row.get("request_id") == request_id and not row.get("cached")
    )
    _append(
        root / "runs" / RESERVATION_NAME,
        {"request_id": request_id, "reserved_usd": reserved, "status": "settled", "cost_usd": cost},
    )
    return cost


class Paid:
    def __init__(self, caller: Any):
        self.caller = caller
        self.root = Path(caller.config.root)
        self._lock = hold_lock(self.root / "runs" / LOCK_NAME)

    def close(self) -> None:
        if self._lock is not None:
            release_lock(self._lock)
            self._lock = None

    def call(
        self,
        role: str,
        model_key: str,
        messages: Sequence[Mapping[str, str]],
        json_mode: bool,
        purpose: str,
        step: str,
    ) -> CallResult:
        config = self.caller.config
        budget = config.run.budget_usd
        if budget is None:
            raise PaidBudget("budget_usd is null")
        reserved = reservation_usd(config, model_key, messages)
        settled, pending = exposure(self.root)
        room = budget * config.run.budget_stop_fraction
        if settled + pending + reserved > room or settled + pending + reserved > budget:
            raise PaidBudget("reservation does not fit")
        role_cfg = config.role(model_key)
        if role_cfg.provider in {"nvidia", "openrouter"}:
            settings = {name: value for name, value in role_cfg.settings.items() if value != "default"}
            msgs = tuple({"role": message["role"], "content": nfc(message["content"])} for message in messages)
            request = LogicalRequest(role_cfg.provider, role_cfg.model, settings, msgs, 0)
        else:
            request, _defaults = build_request(role_cfg, messages, json_mode, 0)
        _append(
            self.root / "runs" / RESERVATION_NAME,
            {"request_id": request.request_id, "reserved_usd": reserved, "status": "open"},
        )
        if role_cfg.provider in {"nvidia", "openrouter"}:
            prefix = "NVIDIA" if role_cfg.provider == "nvidia" else "OPENROUTER"
            base = NVIDIA_BASE if role_cfg.provider == "nvidia" else OPENROUTER_BASE
            try:
                response, slot = send_rotating(_runtime_env(), prefix, request, CompatibleTransport(base))
            except TransportError:
                _settle(self.root, request.request_id, reserved)
                raise
            record = log_free_call(self.root, request, response, step, purpose, model_key, slot)
            _settle(self.root, request.request_id, reserved)
            return CallResult(
                response.text,
                response.finish_reason,
                response.usage_raw,
                record.billed_input_tokens,
                record.billed_output_tokens,
                0.0,
                False,
                None,
                record.call_id,
                request.request_id,
                response.model_returned,
            )
        result = self.caller.call_model(role, model_key, messages, json_mode, purpose, step)
        cost = _settle(self.root, request.request_id, reserved)
        cap = output_cap(config, model_key)
        billed = result.billed_output_tokens or 0
        if billed > cap:
            _append(
                self.root / "ledger" / "role_stops.jsonl",
                {"model_key": model_key, "billed_output_tokens": billed, "cap": cap},
            )
            raise PaidRoleStop(model_key)
        if cost > reserved:
            raise PaidBudget("settled cost passed the reservation")
        return result


def _runtime_env() -> dict[str, str]:
    from dotenv import dotenv_values
    from study.config import ROOT

    file_env = {key: value for key, value in dotenv_values(ROOT / ".env").items() if value}
    return {**file_env, **os.environ}


def open_paid(root: Path | None = None) -> Paid:
    from study.config import ROOT, load_config

    repo = root or ROOT
    env = _runtime_env()
    config_root = repo / "v2" if (repo / "v2" / "config").exists() and repo.name != "v2" else repo
    return Paid(Caller(load_config(config_root, env=env)))


def hold_for_probe(path: str) -> None:
    handle = hold_lock(Path(path))
    print("HELD", flush=True)
    time.sleep(30)
    release_lock(handle)


def lock_is_exclusive(directory: Path) -> bool:
    target = directory / "runs" / LOCK_NAME
    env = os.environ.copy()
    env["V2_PROBE_LOCK"] = str(target)
    proc = subprocess.Popen(
        [sys.executable, "-c", "import os; from v2.gen.paid import hold_for_probe; hold_for_probe(os.environ['V2_PROBE_LOCK'])"],
        cwd=Path(__file__).resolve().parents[2],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        started = time.monotonic()
        while time.monotonic() - started < 10:
            if proc.poll() is not None:
                return False
            line = proc.stdout.readline() if proc.stdout is not None else ""
            if "HELD" in line:
                try:
                    handle = hold_lock(target)
                except PaidBusy:
                    return True
                release_lock(handle)
                return False
        return False
    finally:
        proc.kill()
        proc.wait(timeout=5)


def ten_x_stays_under_cap(directory: Path, caller: Any, budget_usd: float) -> bool:
    runner = Paid(caller)
    try:
        try:
            runner.call("judge", "J1", [{"role": "user", "content": "x" * 80}], True, "probe", "probe")
        except PaidBudget:
            pass
    finally:
        runner.close()
    settled, _pending = exposure(directory)
    return settled <= budget_usd


def estimate_usd(config: Config, role_key: str, messages: Sequence[Mapping[str, str]]) -> float:
    role = config.role(role_key)
    price = config.price(role.price_key)
    return Budget(None, 1).estimate(role.provider, role.model, price, messages)


def key_names(env: Mapping[str, str], prefix: str) -> tuple[str, ...]:
    found = []
    primary = f"{prefix}_API_KEY"
    if env.get(primary):
        found.append(primary)
    number = 2
    while env.get(f"{primary}_{number}"):
        found.append(f"{primary}_{number}")
        number += 1
    return tuple(found)


PAUSE_LINE = "STUDY_PAUSED: all configured keys are exhausted"


def next_key_name(env: Mapping[str, str], prefix: str) -> str:
    names = key_names(env, prefix)
    if not names:
        return f"{prefix}_API_KEY"
    last = names[-1]
    if last == f"{prefix}_API_KEY":
        return f"{prefix}_API_KEY_2"
    return f"{prefix}_API_KEY_{int(last.rsplit('_', 1)[1]) + 1}"


def write_key_pause(repo: Path, env: Mapping[str, str], exhausted: Sequence[str]) -> Path:
    v2 = repo / "v2"
    settled, pending = exposure(v2)
    budget = None
    run_file = v2 / "config" / "run.yaml"
    if run_file.exists():
        for line in run_file.read_text(encoding="utf-8").splitlines():
            stripped = line.split("#", 1)[0].strip()
            if stripped.startswith("budget_usd:"):
                raw = stripped.split(":", 1)[1].strip()
                budget = None if raw in {"", "null", "None", "~"} else float(raw)
    left = None if budget is None else budget - settled - pending
    needed = [next_key_name(env, prefix) for prefix in exhausted]
    todos = []
    board = v2 / "ledger" / "board.tsv"
    if board.exists():
        for line in board.read_text(encoding="utf-8").splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) > 7 and parts[7] == "todo":
                todos.append(parts[0])
    lines = [
        "# Key pause",
        "",
        f"settled_usd: {settled}",
        f"pending_reservation_usd: {pending}",
        f"budget_usd: {budget}",
        f"budget_left_usd: {left}",
        "exhausted: " + ", ".join(exhausted),
        "needed:",
        *[f"- {name}" for name in needed],
        "units_todo:",
        *[f"- {unit}" for unit in todos],
        "",
        "Research is stopped. It resumes only when new keys are in .env or the operator says to continue.",
        "",
    ]
    target = v2 / "ledger" / "KEY_PAUSE.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    status = v2 / "ledger" / "status.md"
    body = status.read_text(encoding="utf-8") if status.exists() else ""
    kept = [line for line in body.splitlines() if not line.startswith("STUDY_PAUSED:")]
    status.write_text("\n".join([*kept, PAUSE_LINE]) + "\n", encoding="utf-8")
    return target


def send_rotating(env: Mapping[str, str], prefix: str, request: LogicalRequest, transport: Any) -> tuple[ProviderResponse, str]:
    names = key_names(env, prefix)
    if not names:
        raise PaidKeysExhausted(prefix)
    index = 0
    server_tries = 0
    while True:
        slot = names[index]
        try:
            return transport.send(request, env[slot]), slot
        except TransportError as exc:
            if exc.status is not None and exc.status >= 500 and server_tries < 2:
                server_tries += 1
                time.sleep(1)
                continue
            server_tries = 0
            if exc.status != 429:
                raise
            index += 1
            if index >= len(names):
                raise PaidKeysExhausted(prefix) from exc


def log_free_call(root: Path, request: LogicalRequest, response: ProviderResponse, step: str, purpose: str, model_key: str, key_slot: str) -> CallRecord:
    call_id = new_call_id()
    usage = response.usage_raw or {}
    info = dict(response.model_info or {})
    latency_ms = int(info.pop("latency_ms", 0) or 0)
    record = CallRecord(
        call_id=call_id,
        request_id=request.request_id,
        try_index=1,
        retry_round=request.retry_round,
        step=step,
        purpose=purpose,
        model_key=model_key,
        provider=request.provider,
        model_requested=request.model,
        model_returned=response.model_returned,
        model_info={**info, "key_slot": key_slot},
        settings_sent=dict(request.settings),
        settings_provider_default=[],
        cached=False,
        latency_ms=latency_ms,
        usage_raw=response.usage_raw,
        billed_input_tokens=int(usage.get("prompt_tokens") or 0),
        billed_output_tokens=int(usage.get("completion_tokens") or 0),
        finish_reason=response.finish_reason,
        error=None,
        error_status=None,
        cost_usd=0.0,
        estimated_cost_usd=0.0,
        timestamp_utc=utc_now(),
    )
    CallLog(root / "runs" / CALL_LOG_NAME, root / "data" / "raw").append(record, response.text)
    if response.text.strip():
        ResponseCache(root / "cache").put(
            CachedResponse(
                request.request_id,
                response.text,
                response.finish_reason,
                response.usage_raw or {},
                response.model_returned,
                response.model_info,
                call_id,
            )
        )
    return record


def openai_compatible_send(base_url: str, api_key: str, request: LogicalRequest) -> ProviderResponse:
    import openai

    client = openai.OpenAI(base_url=base_url, api_key=api_key, max_retries=0, timeout=COMPAT_TIMEOUT_S)
    started = time.perf_counter()
    try:
        resp = client.chat.completions.create(
            model=request.model,
            messages=[dict(message) for message in request.messages],
            **dict(request.settings),
        )
    except openai.OpenAIError as exc:
        raise TransportError(getattr(exc, "status_code", None), "provider error") from exc
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    choice = resp.choices[0] if resp.choices else None
    usage = resp.usage.model_dump(mode="json", exclude_none=True) if resp.usage else None
    return ProviderResponse(
        text=(choice.message.content or "") if choice else "",
        finish_reason=choice.finish_reason if choice else None,
        usage_raw=usage,
        model_returned=resp.model,
        model_info={"id": resp.id, "latency_ms": elapsed_ms},
    )


class CompatibleTransport:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    def send(self, request: LogicalRequest, api_key: str) -> ProviderResponse:
        return openai_compatible_send(self.base_url, api_key, request)


def call_nvidia(root: Path, env: Mapping[str, str], request: LogicalRequest, step: str, purpose: str, model_key: str) -> CallRecord:
    response, slot = send_rotating(env, "NVIDIA", request, CompatibleTransport(NVIDIA_BASE))
    return log_free_call(root, request, response, step, purpose, model_key, slot)


def call_openrouter(root: Path, env: Mapping[str, str], request: LogicalRequest, step: str, purpose: str, model_key: str) -> CallRecord:
    response, slot = send_rotating(env, "OPENROUTER", request, CompatibleTransport(OPENROUTER_BASE))
    return log_free_call(root, request, response, step, purpose, model_key, slot)


def gemini_generate(env: Mapping[str, str], model: str, prompt: str, mode: str, max_tokens: int) -> dict:
    from datetime import datetime, timezone

    from google import genai
    from google.genai import errors, types

    names = key_names(env, "GEMINI")
    if not names:
        raise PaidKeysExhausted("GEMINI")
    last = None
    for slot in names:
        client = genai.Client(api_key=env[slot], http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)))
        config = {"temperature": 0, "max_output_tokens": max_tokens}
        if mode == "json":
            config["response_mime_type"] = "application/json"
        try:
            started = datetime.now(timezone.utc)
            response = client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(**config))
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            candidate = response.candidates[0] if response.candidates else None
            parts = candidate.content.parts if candidate and candidate.content and candidate.content.parts else []
            text = "".join(part.text for part in parts if getattr(part, "text", None) and not getattr(part, "thought", False))
            usage = response.usage_metadata.model_dump(mode="json", exclude_none=True) if response.usage_metadata else {}
            return {"text": text, "model": response.model_version, "usage": usage, "slot": slot, "seconds": elapsed, "error": None}
        except errors.APIError as exc:
            last = f"{type(exc).__name__}: {exc}"
            if getattr(exc, "code", None) in {429, 503}:
                continue
            return {"text": "", "model": model, "usage": {}, "slot": slot, "seconds": 0, "error": last}
        except Exception as exc:
            name = type(exc).__name__
            if name not in {"ConnectError", "ReadError", "RemoteProtocolError", "APIConnectionError", "ConnectTimeout", "ReadTimeout"}:
                raise
            return {"text": "", "model": model, "usage": {}, "slot": slot, "seconds": 0, "error": f"{name}: {exc}"}
    return {"text": "", "model": model, "usage": {}, "slot": names[-1], "seconds": 0, "error": last or "PaidKeysExhausted"}

