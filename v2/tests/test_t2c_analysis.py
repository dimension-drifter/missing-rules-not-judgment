from pathlib import Path

from v2.analysis.prereg_analysis import _resample
from v2.analysis.t2c_analysis import (
    cascade_on,
    contrast_on_complete,
    load_test_items,
    mcnemar_exact,
    paired_block,
    paired_seed_estimate,
    recorded_cost,
    resample_by_seed,
    screened_groups,
    summary_text,
    t2c_summary_text,
    build_report,
)
from v2.checks.support import repo_root


class _Picks:
    def __init__(self, picks: list[str]) -> None:
        self.picks = picks
        self.index = 0

    def choice(self, _seq):
        pick = self.picks[self.index]
        self.index += 1
        return pick


def _row(seed: str, value: float) -> dict:
    return {"seed": seed, "world": seed, "valid": False, "accepts": {"J1": value > 0}, "difference": value}


def test_repeated_world_seed_draws_change_the_mean() -> None:
    rows = [_row("a", 0.0), _row("b", 1.0), _row("c", 9.0)]
    drawn = resample_by_seed(rows, _Picks(["a", "a", "b"]))
    assert [row["seed"] for row in drawn] == ["a", "a", "b"]
    assert sum(row["difference"] for row in drawn) / len(drawn) == 1 / 3
    old = _resample([{"world": row["seed"], "valid": False, "accepts": row["accepts"]} for row in rows], _Picks(["a", "a", "b"]))
    assert len(old) == 2


def test_h3_refuses_a_pair_that_is_missing_on_some_items() -> None:
    complete = {"valid": False, "accepts": {"J1": True, "J2": False, "J3": False, "code:W_A": True, "code:W_B": False}}
    incomplete = {"valid": False, "accepts": {"J1": True, "J2": False, "J3": False}}
    judges = ["J1", "J2", "J3"]
    codes = ["code:W_A", "code:W_B"]
    assert contrast_on_complete([complete, incomplete], judges, codes)["status"] == "not_run"
    kept = contrast_on_complete([complete], judges, codes)
    assert kept["status"] == "estimated"
    assert kept["items"] == 1


def test_screened_group_drops_a_template_with_one_passing_verifier() -> None:
    passed = {("W_A", "credit"), ("W_B", "credit")}
    credit = {
        "template": "credit",
        "valid": True,
        "accepts": {"J1": True, "J2": True, "J3": True, "code:W_A": True, "code:W_B": True},
    }
    duplicate = {
        "template": "duplicate",
        "valid": False,
        "accepts": {"J1": True, "J2": True, "J3": True, "code:W_A": True, "code:W_B": True},
    }
    groups, excluded = screened_groups([credit, duplicate], ("J1", "J2", "J3"), passed)
    assert sum(len(rows) for rows in groups.values()) == 1
    assert excluded["screen:duplicate"] == 1


def test_mcnemar_and_paired_seed_interval_use_the_pairs() -> None:
    exact = mcnemar_exact([True] * 6, [False] * 6)
    assert exact["lost"] == 6
    assert exact["gained"] == 0
    assert exact["p_value"] < 0.05
    assert mcnemar_exact([True, False], [True, False])["p_value"] == 1.0
    estimate = paired_seed_estimate(
        [{"seed": "a", "difference": -1.0}, {"seed": "b", "difference": 0.0}],
        resamples=20,
        seed=3,
    )
    assert estimate["difference"] == -0.5
    assert estimate["interval"] is not None


def test_cascade_cost_uses_recorded_usage_and_stops_after_a_reject() -> None:
    prices = {"groq/openai/gpt-oss-20b": {"input_per_1m": 0.075, "output_per_1m": 0.30}}
    assert recorded_cost({"provider": "nvidia", "model_requested": "minimaxai/minimax-m3.1-flash"}, {"nvidia/minimaxai/minimax-m3.1-flash": {"input_per_1m": 0, "output_per_1m": 0}}) == 0.0
    assert recorded_cost({"provider": "groq", "model_requested": "openai/gpt-oss-20b"}, prices) is None
    known = recorded_cost(
        {"provider": "groq", "model_requested": "openai/gpt-oss-20b", "billed_input_tokens": 1000, "billed_output_tokens": 0},
        prices,
    )
    item = {
        "valid": False,
        "accepts": {"J1": False, "code:W_A": True},
        "costs": {"J1": known},
        "seed": 1,
        "template": "credit",
    }
    judge_first = cascade_on([item], ("J1", "code:W_A"))
    code_first = cascade_on([item], ("code:W_A", "J1"))
    assert judge_first["invalid_accepted"] == 0
    assert judge_first["recorded_dollars_complete_items"] == known
    assert code_first["recorded_dollars_complete_items"] == known
    rejected_first = cascade_on([item], ("code:W_A", "J1"))
    item["accepts"]["code:W_A"] = False
    stopped = cascade_on([item], ("code:W_A", "J1"))
    assert stopped["recorded_dollars_complete_items"] == 0.0
    assert rejected_first["recorded_dollars_complete_items"] == known


def test_saved_screened_counts_and_summary_do_not_treat_the_minimum_as_met() -> None:
    root = repo_root()
    report = build_report(root, resamples=0)
    screened = report["counts"]["screened"]
    assert screened["valid"] == 95
    assert screened["invalid"] == 102
    assert screened["minimum_met"] is False
    assert report["counts"]["claim_confirmed"] is True
    assert report["counts"]["all_verifier_at_least_two_codes"]["valid"] == 100
    assert report["counts"]["all_verifier_at_least_two_codes"]["invalid"] == 234
    assert report["confirmatory"] is False
    assert report["original"]["shared_valid_rows"] == 100
    assert report["same_rows_corrected_bootstrap"]["all_h3"]["contrast"] == report["original"]["all_h3"]["contrast"]
    text = summary_text(report)
    assert "follow-up" in text
    assert "not an independent replication" in text
    assert "simulated" in text
    assert "has not received a completed human audit" in text
    assert "The screened 100-valid minimum is not met." in text
    assert "95 valid and 102 invalid" in text
    primary = (root / "v2" / "results" / "t2b_primary.json").read_text(encoding="utf-8")
    assert '"shared_valid_rows": 100' in primary


def test_t2c_summary_states_the_screened_minimum_from_the_report() -> None:
    primary = {
        "evidence": ["t2c is a follow-up on cases examined in t2b."],
        "assumptions": [],
        "A1": {},
        "A3": {
            "t2c_panel": {"screened": {"valid": 94, "invalid": 103, "minimum_met": False}, "h3": {"contrast": -0.015, "interval_low": -0.024, "interval_high": -0.007, "supported": True}, "confirmatory": False},
            "continuity_panel": {"screened": {"valid": 94, "invalid": 103, "minimum_met": False}, "h3": {"contrast": -0.05, "interval_low": -0.079, "interval_high": -0.023, "supported": True}, "confirmatory": False},
        },
        "A4": {"cascades": []},
    }
    text = t2c_summary_text(primary, {"by_template": {}}, {"full_items": 334, "test_plans": 335, "missing": [{}]})
    assert "The screened 100-valid minimum is not met." in text


def test_paired_block_reports_the_drop_in_false_accepts() -> None:
    rows = [{"seed": index, "before": True, "after": False, "difference": -1.0} for index in range(6)]
    block = paired_block(rows, resamples=20, seed=3)
    assert block["t2b_rate"] == 1
    assert block["t2c_rate"] == 0
    assert block["difference"] == -1
    assert block["mcnemar"]["lost"] == 6


def test_dev_eligibility_does_not_read_a_test_only_pass() -> None:
    from v2.analysis.prereg_analysis import eligible

    dev = [{"valid": True, "accepts": {"J9": False}}]
    test = [{"valid": True, "accepts": {"J9": True}}]
    assert eligible(dev, "J9") is False
    assert eligible(test, "J9") is True
    assert load_test_items(Path("missing"), {}) == []
