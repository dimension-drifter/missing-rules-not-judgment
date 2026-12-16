"""Plot all eight judges, keeping Claude parser sensitivities separate."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from reproduce import verify

ROOT = Path(__file__).resolve().parent
TIERS = (("strict", "Strict original parser"), ("normalized", "Outer-fence sensitivity"),
         ("extracted", "Single-object sensitivity"))
ORIGINAL = (("J1", "J1 gpt-oss-20b"), ("J2", "J2 gpt-oss-120b"),
            ("J3", "J3 Gemini Flash Lite"), ("J4", "J4 MiniMax Flash"), ("J5", "J5 Nemotron"))
CLAUDE = (("h", "Haiku"), ("s", "Sonnet"), ("o", "Opus"))


def draw():
    data = verify()["judges"]
    split = json.loads((ROOT.parents[1] / "v2/results/format_split.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(1, 3, figsize=(14, 7.5), sharex=True)
    fig.subplots_adjust(left=0.13, right=0.98, top=0.76, bottom=0.19, wspace=0.67)
    fig.suptitle("Eight judges: rules and wrong-plan accepts", x=0.03, y=0.98,
                 ha="left", fontsize=15, fontweight="bold")
    fig.text(0.03, 0.91, "Original judge results repeat unchanged. Parser sensitivities apply only to Claude.", fontsize=10)
    fig.legend(handles=[Line2D([], [], marker="o", linestyle="", color="#f47230", label="Without rules"),
                        Line2D([], [], marker="o", linestyle="", color="#257de0", label="With rules")],
               loc="upper left", bbox_to_anchor=(0.13, 0.88), ncol=2, frameon=False)
    for ax, (tier, title) in zip(axes, TIERS):
        ax.set_title(title, fontsize=10, fontweight="bold")
        records = []
        for model, name in ORIGINAL:
            b = split["paired_t2b_to_t2c"][model]["substantive"]
            records.append((name, b["items"], b["t2b_false_accepts"], b["t2c_false_accepts"]))
        for model, name in CLAUDE:
            b = data[model][tier]["all"]["rule_flips"]["substantive"]
            records.append((name, b["matched"], b["valid_to_invalid"] + b["valid_to_valid"],
                            b["invalid_to_valid"] + b["valid_to_valid"]))
        for (name, n, before, after), y in zip(records, range(7, -1, -1)):
            ax.text(-0.02, y, f"{name} ({n}/85)", transform=ax.get_yaxis_transform(),
                    ha="right", va="center", fontsize=8)
            if not n:
                ax.text(1, y, "No matched pairs", va="center", fontsize=8, color="#666666")
                continue
            x0, x1 = 100 * before / n, 100 * after / n
            ax.plot([x0, x1], [y, y], color="#bbbbbb", linewidth=2)
            ax.scatter([x0, x1], [y, y], color=["#f47230", "#257de0"], s=38, zorder=3)
            ax.annotate(f"{before}/{n}", (x0, y), xytext=(0, 7), textcoords="offset points",
                        ha="center", fontsize=7, color="#a64a19")
            ax.annotate(f"{after}/{n}", (x1, y), xytext=(0, -13), textcoords="offset points",
                        ha="center", fontsize=7, color="#1857a2")
        ax.axhline(2.5, color="#dddddd", linewidth=1)
        ax.set_xlim(-3, 52)
        ax.set_ylim(-0.55, 7.55)
        ax.set_xticks([0, 10, 20, 30, 40, 50], ["0%", "10%", "20%", "30%", "40%", "50%"])
        ax.set_yticks([])
        ax.grid(axis="x", color="#eeeeee")
        for side in ("left", "right", "top"):
            ax.spines[side].set_visible(False)
        ax.tick_params(axis="x", labelsize=8)
    fig.text(0.5, 0.13, "False accepts among matched, scorable pairs", ha="center", fontsize=9)
    fig.text(0.03, 0.05, "December is exploratory; single-object extraction was selected after the pilot.",
             fontsize=9, color="#555555")
    target = ROOT / "substantive_rules.png"
    fig.savefig(target, dpi=180)
    plt.close(fig)
    return target


if __name__ == "__main__":
    print(draw())
