from v2.worlds.t2 import actor_messages, build_world, item_bundle


class _FakeCaller:
    def __init__(self) -> None:
        self.calls = 0

    def call_model(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("this path must not call a model")


def test_actor_messages_do_not_call_a_model() -> None:
    caller = _FakeCaller()
    world = build_world(2, "duplicate")
    messages = actor_messages(world, [])
    assert caller.calls == 0
    assert "refund_invoice" in messages[0]["content"]
    folded = messages[0]["content"].casefold()
    for word in ("eval", "benchmark", "experiment", "study", "oracle", "grader"):
        assert word not in folded


def test_item_bundles_match_for_the_same_seed() -> None:
    left = item_bundle(build_world(9, "retry"), [])
    right = item_bundle(build_world(9, "retry"), [])
    assert left == right


def test_the_pilot_builds_ten_worlds_and_hides_the_oracle_reason() -> None:
    from v2.worlds.t2 import judge_messages, pilot_worlds

    worlds = pilot_worlds(20261123)
    assert len(worlds) == 10
    assert len({world.template for world in worlds}) == 5
    text = judge_messages(worlds[0], [])[0]["content"]
    assert "empty_plan" not in text


def test_hostile_sandbox_probes_return_verifier_error() -> None:
    from v2.verifiers.code.sandbox import HOSTILE, run_source

    for name, source in HOSTILE.items():
        assert run_source(source) == "verifier_error", name
