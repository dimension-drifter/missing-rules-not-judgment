"""Draw the Claude substantive-error comparison from verified saved evidence."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from reproduce import verify


ROOT = Path(__file__).resolve().parent
MODELS = (("h", "Haiku"), ("s", "Sonnet"), ("o", "Opus"))
TIERS = (("strict", "Strict original parser"), ("normalized", "Outer-fence sensitivity"),
         ("extracted", "Single-object sensitivity"))


def draw():
    data = verify()["judges"]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.4), sharex=True)
    fig.subplots_adjust(left=0.13, right=0.98, top=0.72, bottom=0.23, wspace=0.5)
    fig.suptitle("12 December Claude judges, three parsers", x=0.04, y=0.98,
                 ha="left", fontsize=15, fontweight="bold")
    fig.text(0.04, 0.89, "Same 85 substantive plans. A row counts only plans both responses scored. Strict parsing is primary.",
             fontsize=10, color="#555555")
    fig.legend(handles=[Line2D([], [], marker="o", linestyle="", color="#f47230", label="Without rules"),
                        Line2D([], [], marker="o", linestyle="", color="#257de0", label="With rules")],
               loc="upper left", bbox_to_anchor=(0.13, 0.86), ncol=2, frameon=False)
    for ax, (tier, title) in zip(axes, TIERS):
        ax.set_title(title, fontsize=10, fontweight="bold")
        for (model, name), y in zip(MODELS, (2, 1, 0)):
            block = data[model][tier]["all"]["rule_flips"]["substantive"]
            n = block["matched"]
            ax.text(-0.02, y, f"{name} ({n}/85)", transform=ax.get_yaxis_transform(),
                    ha="right", va="center", fontsize=9)
            if not n:
                ax.text(1, y, "No matched pairs. Not zero errors.", va="center", fontsize=8, color="#666666")
                continue
            before = block["valid_to_invalid"] + block["valid_to_valid"]
            after = block["invalid_to_valid"] + block["valid_to_valid"]
            x0, x1 = 100 * before / n, 100 * after / n
            ax.plot([x0, x1], [y, y], color="#bbbbbb", linewidth=2)
            ax.scatter([x0, x1], [y, y], color=["#f47230", "#257de0"], s=45, zorder=3)
            ax.annotate(f"{before}/{n}", (x0, y), xytext=(0, 8), textcoords="offset points",
                        ha="center", fontsize=8, color="#a64a19")
            ax.annotate(f"{after}/{n}", (x1, y), xytext=(0, -15), textcoords="offset points",
                        ha="center", fontsize=8, color="#1857a2")
        ax.set_xlim(-3, 42)
        ax.set_ylim(-0.55, 2.55)
        ax.set_xticks([0, 10, 20, 30, 40], ["0%", "10%", "20%", "30%", "40%"])
        ax.set_yticks([])
        ax.grid(axis="x", color="#eeeeee")
        for side in ("left", "right", "top"):
            ax.spines[side].set_visible(False)
        ax.tick_params(axis="x", labelsize=8)
    fig.text(0.5, 0.16, "False accepts among scorable pairs", ha="center", fontsize=9)
    fig.text(0.04, 0.05, "Exploratory December run on the original plans. Single-object extraction was selected after the pilot.",
             fontsize=9, color="#555555")
    target = ROOT / "substantive_rules.png"
    fig.savefig(target, dpi=180)
    plt.close(fig)
    return target


if __name__ == "__main__":
    print(draw())
