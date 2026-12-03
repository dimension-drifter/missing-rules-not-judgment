import json
from pathlib import Path

from study.clients import CallResult
from study.config import ClientConfig, Config, Price, RoleConfig, RunConfig, Secrets
from study.requests import build_request

from v2.gen.paid import PaidBudget, estimate_usd, lock_is_exclusive, reservation_usd, ten_x_stays_under_cap


def _config(root: Path, budget: float) -> Config:
    role = RoleConfig(
        key="J1",
        role="judge",
        provider="groq",
        model="openai/gpt-oss-20b",
        developer="openai",
        settings={"temperature": 0, "max_completion_tokens": 16384},
        price_key="groq/openai/gpt-oss-20b",
    )
    return Config(
        roles={"J1": role},
        prices={"groq/openai/gpt-oss-20b": Price(100.0, 100.0)},
        run=RunConfig(budget, 0.85, 1, 10, "full", False),
        client=ClientConfig(0, 4, 1),
        secrets=Secrets(),
        root=root,
    )


class _TenX:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.calls = 0

    def call_model(self, role, model_key, messages, json_mode, purpose, step, retry_round=0):
        self.calls += 1
        request, _defaults = build_request(self.config.role(model_key), messages, json_mode, retry_round)
        cost = estimate_usd(self.config, model_key, messages) * 10
        path = self.config.root / "runs" / "calls.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {"request_id": request.request_id, "cost_usd": cost, "cached": False, "billed_output_tokens": 100}
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(row) + "\n")
        return CallResult("", None, None, 10, 100, cost, False, None, "c", request.request_id, "m")


def test_a_second_process_cannot_hold_the_lock(tmp_path: Path) -> None:
    assert lock_is_exclusive(tmp_path)


def test_a_ten_x_bill_cannot_pass_the_budget(tmp_path: Path) -> None:
    config = _config(tmp_path, budget=1.0)
    messages = [{"role": "user", "content": "x" * 80}]
    estimate = estimate_usd(config, "J1", messages)
    reserved = reservation_usd(config, "J1", messages)
    assert estimate < config.run.budget_usd * config.run.budget_stop_fraction
    assert estimate * 10 > config.run.budget_usd
    assert reserved > config.run.budget_usd
    caller = _TenX(config)
    assert ten_x_stays_under_cap(tmp_path, caller, config.run.budget_usd)
    assert caller.calls == 0


def test_reservation_refusal_is_the_reason_the_call_is_not_sent(tmp_path: Path) -> None:
    caller = _TenX(_config(tmp_path, budget=1.0))
    from v2.gen.paid import Paid

    runner = Paid(caller)
    try:
        runner.call("judge", "J1", [{"role": "user", "content": "x" * 80}], False, "probe", "probe")
    except PaidBudget:
        assert caller.calls == 0
    else:
        raise AssertionError("the reservation fit")
    finally:
        runner.close()


class _Quota:
    def __init__(self, fail_keys: set[str]) -> None:
        self.fail_keys = fail_keys
        self.seen: list[str] = []

    def send(self, request, api_key: str):
        self.seen.append(api_key)
        if api_key in self.fail_keys:
            from study.clients import TransportError

            raise TransportError(429, "quota")
        from study.clients import ProviderResponse

        return ProviderResponse("ok", "stop", {"prompt_tokens": 3, "completion_tokens": 4}, "meta/llama", {})


def test_a_spent_key_rotates_to_the_next_slot(tmp_path: Path) -> None:
    from study.requests import LogicalRequest
    from v2.gen.paid import log_free_call, send_rotating

    first = "groq-test-slot-one"
    second = "groq-test-slot-two"
    env = {"GROQ_API_KEY": first, "GROQ_API_KEY_2": second}
    request = LogicalRequest("groq", "openai/gpt-oss-20b", {}, ({"role": "user", "content": "hi"},), 0)
    transport = _Quota({first})
    response, slot = send_rotating(env, "GROQ", request, transport)
    assert slot == "GROQ_API_KEY_2"
    assert transport.seen == [first, second]
    record = log_free_call(tmp_path, request, response, "probe", "probe", "J1", slot)
    text = (tmp_path / "runs" / "calls.jsonl").read_text(encoding="utf-8")
    assert first not in text and second not in text
    assert record.cost_usd == 0.0
    assert record.model_info["key_slot"] == "GROQ_API_KEY_2"


def test_exhausted_keys_stop_that_provider_only(tmp_path: Path) -> None:
    from study.requests import LogicalRequest
    from v2.gen.paid import PaidKeysExhausted, send_rotating

    env = {"OPENROUTER_API_KEY": "route-test-slot-one", "OPENROUTER_API_KEY_2": "route-test-slot-two"}
    request = LogicalRequest("openrouter", "meta/llama:free", {}, ({"role": "user", "content": "hi"},), 0)
    try:
        send_rotating(env, "OPENROUTER", request, _Quota(set(env.values())))
    except PaidKeysExhausted as exc:
        assert "OPENROUTER" in str(exc)
    else:
        raise AssertionError("keys still available")


def test_a_server_error_is_retried_on_the_same_key() -> None:
    from study.clients import ProviderResponse, TransportError
    from study.requests import LogicalRequest
    from v2.gen.paid import send_rotating

    class _Once:
        def __init__(self) -> None:
            self.seen = 0

        def send(self, request, api_key: str):
            self.seen += 1
            if self.seen == 1:
                raise TransportError(504, "provider error")
            return ProviderResponse("ok", "stop", {"prompt_tokens": 1, "completion_tokens": 1}, "m", {})

    transport = _Once()
    request = LogicalRequest("nvidia", "meta/muse-glimmer-30b", {}, ({"role": "user", "content": "hi"},), 0)
    _response, slot = send_rotating({"NVIDIA_API_KEY": "nvidia-test-slot-one"}, "NVIDIA", request, transport)
    assert slot == "NVIDIA_API_KEY"
    assert transport.seen == 2


def test_compatible_send_bounds_the_wait_and_records_latency(monkeypatch) -> None:
    import importlib

    openai = importlib.import_module("openai")
    from study.requests import LogicalRequest
    from v2.gen.paid import COMPAT_TIMEOUT_S, openai_compatible_send

    seen: dict = {}

    class _Message:
        content = "ok"

    class _Choice:
        message = _Message()
        finish_reason = "stop"

    class _Usage:
        def model_dump(self, **kwargs):
            return {"prompt_tokens": 1, "completion_tokens": 1}

    class _Resp:
        choices = [_Choice()]
        usage = _Usage()
        model = "meta/muse-glimmer-30b"
        id = "cmpl-test"

    class _Completions:
        def create(self, **kwargs):
            return _Resp()

    class _Chat:
        completions = _Completions()

    class _Client:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            self.chat = _Chat()

    monkeypatch.setattr(openai, "OpenAI", _Client)
    request = LogicalRequest("nvidia", "meta/muse-glimmer-30b", {}, ({"role": "user", "content": "hi"},), 0)
    response = openai_compatible_send("https://integrate.api.nvidia.com/v1", "nvidia-test-slot-one", request)
    assert seen["timeout"] == COMPAT_TIMEOUT_S
    assert seen["max_retries"] == 0
    assert response.text == "ok"
    assert response.model_info["latency_ms"] >= 0


def test_a_nvidia_role_does_not_use_the_v1_caller(tmp_path: Path, monkeypatch) -> None:
    from study.clients import ProviderResponse
    from study.config import ClientConfig, Config, Price, RoleConfig, RunConfig, Secrets
    from v2.gen.paid import Paid

    role = RoleConfig(
        key="J4",
        role="judge",
        provider="nvidia",
        model="meta/muse-glimmer-30b",
        developer="meta",
        settings={"temperature": 0, "max_tokens": 32},
        price_key="nvidia/meta/muse-glimmer-30b",
    )
    config = Config(
        roles={"J4": role},
        prices={"nvidia/meta/muse-glimmer-30b": Price(0, 0)},
        run=RunConfig(1, 0.85, 1, 10, "full", False),
        client=ClientConfig(0, 4, 1),
        secrets=Secrets(),
        root=tmp_path,
    )

    class _Boom:
        def call_model(self, *args, **kwargs):
            raise AssertionError("v1 caller was used")

    caller = _Boom()
    caller.config = config

    def fake_send(env, prefix, request, transport):
        return ProviderResponse("ok", "stop", {"prompt_tokens": 1, "completion_tokens": 1}, request.model, {}), "NVIDIA_API_KEY"

    monkeypatch.setattr("v2.gen.paid.send_rotating", fake_send)
    monkeypatch.setattr("v2.gen.paid._runtime_env", lambda: {"NVIDIA_API_KEY": "nvidia-test-slot-one"})
    runner = Paid(caller)
    try:
        result = runner.call("judge", "J4", [{"role": "user", "content": "pong"}], False, "probe", "probe")
    finally:
        runner.close()
    assert result.model_returned == "meta/muse-glimmer-30b"
    assert result.cost_usd == 0.0
    text = Path(__file__).resolve().parents[1].joinpath("gen", "paid.py").read_text(encoding="utf-8").lower()
    assert "https://integrate.api.nvidia.com/v1" in text
    assert "https://openrouter.ai/api/v1" in text
    assert "ollama" not in text
    assert "cerebras" not in text


def test_exhausted_keys_name_the_next_slot_and_omit_the_secret(tmp_path: Path) -> None:
    from v2.gen.paid import write_key_pause

    v2 = tmp_path / "v2"
    (v2 / "config").mkdir(parents=True)
    (v2 / "runs").mkdir()
    (v2 / "config" / "run.yaml").write_text("budget_usd: 25\n", encoding="utf-8")
    (v2 / "runs" / "calls.jsonl").write_text('{"cost_usd": 1.5, "cached": false}\n', encoding="utf-8")
    secret = "groq-secret-value-1"
    env = {
        "GROQ_API_KEY": secret,
        "GROQ_API_KEY_2": "groq-secret-value-2",
        "GEMINI_API_KEY": "gemini-secret-value",
        "GEMINI_API_KEY_2": "gemini-secret-value2",
        "GEMINI_API_KEY_3": "gemini-secret-value3",
        "GEMINI_API_KEY_4": "gemini-secret-value4",
    }
    path = write_key_pause(tmp_path, env, ["GROQ", "GEMINI"])
    text = path.read_text(encoding="utf-8")
    assert "budget_left_usd: 23.5" in text
    assert "GROQ_API_KEY_3" in text
    assert "GEMINI_API_KEY_5" in text
    assert secret not in text
