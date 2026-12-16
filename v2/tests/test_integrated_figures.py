"""Check integrated figures against saved results and their coverage."""

import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib.pyplot as plt

from v2.analysis.figures import _claude_baseline_code, _claude_strict_rules_only, rules_effect, two_questions

ROOT = Path(__file__).resolve().parents[2]


def test_rules_only_naming_slip_denominators_use_all_scored_t2c_cases() -> None:
    split = json.loads((ROOT / "v2/results/format_split.json").read_text(encoding="utf-8"))
    text = (ROOT / "WRITEUP.md").read_text(encoding="utf-8")
    for judge, numerator, denominator in (("J3", 34, 150), ("J5", 0, 150)):
        block = split["t2c"][judge]
        assert (block["false_accepts_format_only"], block["format_only_scored"]) == (numerator, denominator)
        assert f"| {judge} | {numerator} of {denominator} |" in text


def test_claude_rules_only_and_baseline_code_coverage() -> None:
    judges = _claude_strict_rules_only()
    assert (judges["h"]["format_only_scored"], judges["h"]["substantive_scored"]) == (149, 85)
    assert (judges["s"]["format_only_scored"], judges["s"]["substantive_scored"]) == (31, 19)
    assert (judges["o"]["format_only_scored"], judges["o"]["substantive_scored"]) == (1, 2)
    baseline = _claude_baseline_code()
    for block in baseline.values():
        assert (block["false_accepts_format_only"], block["format_only_scored"]) == (0, 150)
        assert (block["false_accepts_substantive"], block["substantive_scored"]) == (0, 85)


def test_scatter_reports_low_coverage_without_plotting_sonnet_or_opus() -> None:
    split = json.loads((ROOT / "v2/results/format_split.json").read_text(encoding="utf-8"))
    with patch("matplotlib.figure.Figure.savefig"), patch("matplotlib.pyplot.close"):
        two_questions(split)
        fig = plt.gcf()
        assert len(fig.axes[0].collections) == 9
        labels = "\n".join(text.get_text() for text in fig.texts)
        assert "0/31" in labels and "0/19" in labels
        assert "0/1" in labels and "0/2" in labels
        assert "Sonnet and Opus are not plotted" in labels
    plt.close("all")


def test_rules_figure_includes_all_judges_and_both_code_groups() -> None:
    split = json.loads((ROOT / "v2/results/format_split.json").read_text(encoding="utf-8"))
    with patch("matplotlib.figure.Figure.savefig"), patch("matplotlib.pyplot.close"):
        rules_effect(split)
        ax = plt.gcf().axes[0]
        labels = [label.get_text() for label in ax.get_yticklabels()]
        assert len(labels) == 14
        for name in ("Haiku 5.5, 12 Dec", "Sonnet 5.5, 12 Dec", "Opus 5.5, 12 Dec",
                     "Haiku 5.5 baseline code", "Sonnet 5.5 baseline code", "Opus 5.5 baseline code"):
            assert name in labels
        assert any("No strict matched pairs" in text.get_text() for text in ax.texts)
    plt.close("all")


def test_sensitivity_panels_include_all_eight_judges() -> None:
    followup = ROOT / "followups" / "claude_2026_12"
    sys.path.insert(0, str(followup))
    script = runpy.run_path(str(followup / "figures.py"))
    with patch("matplotlib.figure.Figure.savefig"), patch("matplotlib.pyplot.close"):
        script["draw"]()
        fig = plt.gcf()
        assert len(fig.axes) == 3
        for ax in fig.axes:
            labels = [text.get_text() for text in ax.texts]
            for name in ("J1", "J2", "J3", "J4", "J5", "Haiku", "Sonnet", "Opus"):
                assert any(name in label for label in labels)
        assert any("No matched pairs" in text.get_text() for text in fig.axes[0].texts)
    plt.close("all")
