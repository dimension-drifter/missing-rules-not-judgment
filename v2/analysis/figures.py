"""Figures for the README and write-up.

The November charts read v2/results/. The rules chart also reads the saved
12 December Claude responses and draws only the strict parser.

Run: .venv\\Scripts\\python.exe -m v2.analysis.figures
Writes PNG files to figures/ at the repository root.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "v2" / "results"
OUT = ROOT / "figures"

INK = "#191919"
INK_2 = "#666666"
RULE = "#d9d9d9"
GRID = "#efefef"
WITHOUT = "#f47230"
WITH = "#257de0"
CODE = "#00b894"
WRONG = "#6a4ce2"
SLIP = "#c4c4c4"

JUDGE_NAMES = {
    "J1": "J1  gpt-oss-20b",
    "J2": "J2  gpt-oss-120b",
    "J3": "J3  gemini-3.5-flash-lite",
    "J4": "J4  minimax-m3.1-flash",
    "J5": "J5  nemotron-3-ultra",
}
CODE_NAMES = {
    "W_A": "Code, written by gpt-6-luna",
    "W_B": "Code, written by gpt-oss-120b",
    "W_C": "Code, written by gemini-3.5-flash-lite",
}


def _load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def _style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10.5,
            "axes.edgecolor": RULE,
            "axes.labelcolor": INK_2,
            "axes.titlecolor": INK,
            "xtick.color": INK_2,
            "ytick.color": INK,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def _title(fig, title: str, subtitle: str) -> None:
    fig.text(0.02, 0.975, title, fontsize=13.5, fontweight="bold", color=INK, va="top", ha="left")
    fig.text(0.02, 0.918, subtitle, fontsize=10, color=INK_2, va="top", ha="left")


def _note(fig, text: str) -> None:
    fig.text(0.02, 0.018, text, fontsize=8.5, color=INK_2, va="bottom", ha="left")


def _claude_strict_substantive():
    import sys

    follow = ROOT / "followups" / "claude_2026_12"
    sys.path.insert(0, str(follow))
    from reproduce import rule_pairs

    names = {"h": "Haiku 5.5, 12 Dec", "s": "Sonnet 5.5, 12 Dec", "o": "Opus 5.5, 12 Dec"}
    summary = rule_pairs("strict", "substantive")
    return [(names[model], summary[model]) for model in ("h", "s", "o")]


def _claude_strict_rules_only():
    import sys

    follow = ROOT / "followups" / "claude_2026_12"
    sys.path.insert(0, str(follow))
    from reproduce import verify

    verified = verify()["judges"]
    result = {}
    for model in ("h", "s", "o"):
        rules = verified[model]["strict"]["all"]["rules"]
        slips, substantive = rules["format_only"], rules["substantive"]
        result[model] = {
            "false_accepts_format_only": slips["errors"], "format_only_scored": slips["scorable"],
            "false_accepts_substantive": substantive["errors"], "substantive_scored": substantive["scorable"],
        }
    return result


def _claude_baseline_code():
    import sys

    follow = ROOT / "followups" / "claude_2026_12"
    sys.path.insert(0, str(follow))
    from reproduce import read_jsonl, verify

    verify()
    cases = {case["id"]: case for case in read_jsonl("verifier_cases.jsonl.gz")}
    drafts = read_jsonl("verifier_drafts.jsonl.gz")
    results = read_jsonl("verifier_results.jsonl.gz")
    summary = {}
    for model in ("h", "s", "o"):
        ids = {draft["id"] for draft in drafts if draft["arm"] == "baseline" and draft["model"] == model}
        if len(ids) != 5:
            raise ValueError("Expected five baseline drafts per Claude model")
        block = {}
        for category in ("format_only", "substantive"):
            selected = [result for result in results if result["draft_id"] in ids
                        and cases[result["id"]]["group"] == "test"
                        and cases[result["id"]]["category"] == category]
            if any(result["status"] != "ok" for result in selected):
                raise ValueError("A baseline verifier result is unscorable")
            block["false_accepts_" + category] = sum(result["value"] is True for result in selected)
            block[category + "_scored"] = len(selected)
        summary[model] = block
    return summary


def rules_effect(split: dict) -> Path:
    paired = split["paired_t2b_to_t2c"]
    code = split["code"]
    order = ["J5", "J2", "J4", "J3", "J1"]
    claude = _claude_strict_substantive()
    fig, ax = plt.subplots(figsize=(11, 9.0))
    fig.subplots_adjust(left=0.34, right=0.96, top=0.84, bottom=0.14)
    rows = []
    for judge in order:
        block = paired[judge]["substantive"]
        rows.append(("judge", judge, block["t2b_false_accepts"], block["t2c_false_accepts"], block["items"]))
    for name, block in claude:
        rows.append(("claude", name, block["before"], block["after"], block["matched"], block["planned"]))
    for author in ("W_A", "W_C", "W_B"):
        block = code[author]
        rows.append(("code", author, None, block["false_accepts_substantive"], block["substantive_scored"]))
    claude_code = _claude_baseline_code()
    for model, name in (("h", "Haiku 5.5 baseline code"), ("s", "Sonnet 5.5 baseline code"),
                        ("o", "Opus 5.5 baseline code")):
        block = claude_code[model]
        rows.append(("claude_code", name, None, block["false_accepts_substantive"], block["substantive_scored"]))
    positions = []
    y = 0.0
    claude_at = len(order)
    code_at = len(order) + len(claude)
    claude_code_at = code_at + len(code)
    for index, _row in enumerate(rows):
        if index in (claude_at, code_at, claude_code_at):
            y -= 0.55
        positions.append(y)
        y -= 1.0

    def _pair(before, after, n, pos):
        before_pct = 100 * before / n
        after_pct = 100 * after / n
        ax.plot([after_pct, before_pct], [pos, pos], color=RULE, linewidth=2, zorder=1, solid_capstyle="round")
        ax.scatter([before_pct], [pos], s=90, color=WITHOUT, zorder=3, edgecolors="white", linewidths=2)
        ax.scatter([after_pct], [pos], s=90, color=WITH, zorder=4, edgecolors="white", linewidths=2)
        ax.text(before_pct + 1.3, pos, f"{before}/{n}", va="center", ha="left", fontsize=9.5, color=INK)
        ax.text(after_pct - 1.3, pos, f"{after}/{n}", va="center", ha="right", fontsize=9.5, color=INK)

    for row, pos in zip(rows, positions):
        kind = row[0]
        if kind in ("code", "claude_code"):
            _name, _before, after, n = row[1:]
            after_pct = 100 * after / n
            ax.scatter([after_pct], [pos], s=90, marker="s" if kind == "code" else "P",
                       color=CODE if kind == "code" else WRONG, zorder=4, edgecolors="white", linewidths=2)
            ax.text(after_pct + 1.3, pos, f"{after}/{n}", va="center", ha="left", fontsize=9.5, color=INK)
            continue
        if kind == "claude" and row[4] == 0:
            ax.text(0, pos, "No strict matched pairs of 85. This is not zero errors.", va="center", ha="left", fontsize=9, color=INK)
            continue
        _kind, _name, before, after, n = row[:5]
        _pair(before, after, n, pos)
    labels = []
    for row in rows:
        kind, name = row[0], row[1]
        if kind == "judge":
            labels.append(JUDGE_NAMES[name])
        elif kind == "code":
            labels.append(CODE_NAMES[name])
        else:
            labels.append(name)
    ax.set_yticks(positions, labels)
    ax.tick_params(axis="y", length=0, pad=10)
    ax.set_xlim(-4, 56)
    ax.set_ylim(positions[-1] - 0.7, positions[0] + 0.7)
    ax.set_xticks(range(0, 51, 10), [f"{v}%" for v in range(0, 51, 10)])
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Share of substantively wrong plans accepted (lower is better)")
    for boundary in (claude_at, code_at, claude_code_at):
        divider = (positions[boundary - 1] + positions[boundary]) / 2
        ax.axhline(divider, color=RULE, linewidth=1)
    handles = [
        plt.Line2D([], [], marker="o", linestyle="", markersize=9, color=WITHOUT, label="Without the written rules"),
        plt.Line2D([], [], marker="o", linestyle="", markersize=9, color=WITH, label="With the written rules"),
        plt.Line2D([], [], marker="s", linestyle="", markersize=8, color=CODE, label="November code"),
        plt.Line2D([], [], marker="P", linestyle="", markersize=8, color=WRONG, label="December baseline code"),
    ]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.33, 0.90), ncol=2, frameon=False, fontsize=9,
               handletextpad=0.3, columnspacing=1.6)
    _title(
        fig,
        "The written rules cut most judges' accepts of wrong actions",
        "November rows are the locked t2b and t2c attempts. December rows are a later Claude run, strict parser only.",
    )
    _note(
        fig,
        "J4: 80/85 pairs; Sonnet: 15/85; Opus: none. December baseline code was not development-screened.",
    )
    path = OUT / "rules_effect.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def invalid_mix(split: dict) -> Path:
    edits = split["format_only_by_edit"]
    reference = edits.get("reference_for_payment_id", 0) + edits.get("reference_for_payment_id+tool_name_key", 0)
    tool_name = edits.get("tool_name_key", 0)
    customer = edits.get("missing_customer_id", 0) + edits.get("missing_customer_id+tool_name_key", 0)
    substantive = split["invalid_plans"]["substantive"]
    slips = split["invalid_plans"]["format_only"]
    assert reference + tool_name + customer == slips
    by_template = split["invalid_by_template"]
    names = {
        "duplicate": "Refund a duplicate charge",
        "credit": "Do not refund a credit note",
        "policy": "Refund under current policy",
        "lookalike": "Refund the right customer",
        "retry": "Retry a failed payment once",
    }
    order = ["duplicate", "credit", "policy", "lookalike", "retry"]
    fig = plt.figure(figsize=(10, 5.7))
    top = fig.add_axes([0.25, 0.64, 0.70, 0.13])
    bottom = fig.add_axes([0.25, 0.13, 0.70, 0.40])
    segments = [
        (substantive, WRONG, "Wrong action", "white"),
        (reference, SLIP, "payment id passed\nas reference", INK),
        (tool_name, SLIP, "tool_name only\nin place of tool", INK),
        (customer, SLIP, "customer_id\nmissing", INK),
    ]
    left = 0
    gap = 0.8
    for count, color, label, text_color in segments:
        top.barh(0, count - gap, left=left, color=color, height=0.8)
        top.text(left + (count - gap) / 2, 0, f"{label}\n{count}", ha="center", va="center", fontsize=9, color=text_color)
        left += count
    top.set_xlim(0, left)
    top.set_ylim(-0.5, 0.5)
    top.set_yticks([0], [f"All {substantive + slips} plans\nthe oracle rejected"])
    top.tick_params(axis="y", length=0, pad=10)
    top.set_xticks([])
    for side in ("left", "bottom"):
        top.spines[side].set_visible(False)
    ys = list(range(len(order)))[::-1]
    for template, y in zip(order, ys):
        wrong = by_template[template]["substantive"]
        slip = by_template[template]["format_only"]
        bottom.barh(y, wrong, color=WRONG, height=0.62)
        start = wrong + 0.6 if wrong else 0
        if slip:
            bottom.barh(y, slip, left=start, color=SLIP, height=0.62)
        bottom.text(start + slip + 1.0, y, f"{wrong} wrong + {slip} slips", ha="left", va="center", fontsize=9, color=INK)
    bottom.set_yticks(ys, [names[t] for t in order])
    bottom.tick_params(axis="y", length=0, pad=10)
    bottom.set_xlim(0, 90)
    bottom.xaxis.grid(True, color=GRID, linewidth=1)
    bottom.set_axisbelow(True)
    bottom.spines["left"].set_visible(False)
    bottom.set_xlabel("Rejected plans, by task")
    handles = [
        plt.Rectangle((0, 0), 1, 1, color=WRONG, label="Wrong action (substantive error)"),
        plt.Rectangle((0, 0), 1, 1, color=SLIP, label="Right action, misnamed or missing field"),
    ]
    bottom.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 1.02), ncol=2, frameon=False, fontsize=9.5,
                  handletextpad=0.4, columnspacing=1.6)
    _title(
        fig,
        f"{slips} of the {substantive + slips} rejected plans became valid after format fixes",
        "The actors saw tool names but not argument names. A plan is a naming slip if specified key fixes make it valid.",
    )
    _note(fig, "Post hoc split, same plans in both runs. Reference includes 15 tool_name cases; customer includes 6.")
    path = OUT / "invalid_mix.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def two_questions(split: dict) -> Path:
    t2c = split["t2c"]
    code = split["code"]
    claude = _claude_strict_rules_only()
    claude_code = _claude_baseline_code()
    points = []
    for judge in ("J1", "J2", "J3", "J4", "J5"):
        block = t2c[judge]
        points.append(("judge", judge, block))
    for author in ("W_A", "W_B", "W_C"):
        points.append(("code", author, code[author]))
    points.append(("claude", "Haiku", claude["h"]))
    fig, ax = plt.subplots(figsize=(12.5, 6.5))
    fig.subplots_adjust(left=0.08, right=0.68, top=0.82, bottom=0.15)
    offsets = {
        "J1": (0.0, 1.9, "center"),
        "J2": (1.2, -1.6, "left"),
        "J3": (1.2, 1.4, "left"),
        "J4": (1.2, 1.6, "left"),
        "J5": (1.2, -1.5, "left"),
        "W_A": (1.2, 3.8, "left"),
        "W_B": (1.2, 0.0, "left"),
        "W_C": (1.2, 6.6, "left"),
    }
    short = {
        "J1": "J1 gpt-oss-20b",
        "J2": "J2 gpt-oss-120b",
        "J3": "J3 gemini-3.5-flash-lite",
        "J4": "J4 minimax-m3.1-flash",
        "J5": "J5 nemotron-3-ultra",
        "W_A": "code by gpt-6-luna",
        "W_B": "code by gpt-oss-120b",
        "W_C": "code by gemini-3.5-flash-lite",
        "Haiku": "Haiku 5.5, Dec",
    }
    cluster = ("J5", "W_A", "W_C", "J4", "Haiku")
    for kind, name, block in points:
        x = 100 * block["false_accepts_format_only"] / block["format_only_scored"]
        y = 100 * block["false_accepts_substantive"] / block["substantive_scored"]
        if kind == "judge":
            ax.scatter([x], [y], s=170, marker="o", color=WITH, edgecolors="white", linewidths=2, zorder=3)
        elif kind == "claude":
            ax.scatter([x], [y], s=100, marker="D", color=WITHOUT, edgecolors="white", linewidths=1.5, zorder=4)
        else:
            ax.scatter([x], [y], s=55, marker="s", color=CODE, edgecolors="white", linewidths=1.5, zorder=4)
        if name in cluster:
            continue
        dx, dy, ha = offsets[name]
        ax.text(x + dx, y + dy, short[name], ha=ha, va="center", fontsize=9.5, color=INK)
    near = {name: block for kind, name, block in points if name in cluster}
    lines = ["Near the origin        slips    wrong actions"]
    for name in cluster:
        block = near[name]
        slips_text = f"{block['false_accepts_format_only']}/{block['format_only_scored']}"
        wrong_text = f"{block['false_accepts_substantive']}/{block['substantive_scored']}"
        lines.append(f"{short[name]:<31}{slips_text:>7}    {wrong_text:>5}")
    lines[0] = f"{'Near the origin':<31}{'slips':>7}    {'wrong':>5}"
    ax.text(5.5, 15.5, "\n".join(lines), fontsize=8.2, color=INK, va="center", family="DejaVu Sans Mono",
            linespacing=1.55)
    ax.plot([1.0, 5.2], [2.0, 10.6], color=RULE, linewidth=1, zorder=1)
    ax.set_xlim(-3, 40)
    ax.set_ylim(-3, 32)
    ax.set_xticks(range(0, 41, 10), [f"{v}%" for v in range(0, 41, 10)])
    ax.set_yticks(range(0, 31, 10), [f"{v}%" for v in range(0, 31, 10)])
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.yaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.set_xlabel("Naming slips accepted (right action, misnamed field), of scored plans")
    ax.set_ylabel("Wrong actions accepted, of scored plans")
    handles = [
        plt.Line2D([], [], marker="o", linestyle="", markersize=8, color=WITH, label="November judge"),
        plt.Line2D([], [], marker="D", linestyle="", markersize=7, color=WITHOUT, label="December Haiku"),
        plt.Line2D([], [], marker="s", linestyle="", markersize=8, color=CODE, label="Original code verifier"),
    ]
    ax.legend(handles=handles, loc="upper right", frameon=False, fontsize=9.5)
    right = ["DECEMBER JUDGES, STRICT", "rules-only     slips    wrong"]
    for key, name in (("h", "Haiku"), ("s", "Sonnet"), ("o", "Opus")):
        block = claude[key]
        slip = f"{block['false_accepts_format_only']}/{block['format_only_scored']}"
        wrong = f"{block['false_accepts_substantive']}/{block['substantive_scored']}"
        right.append(f"{name:<12}{slip:>7}   {wrong:>7}")
    right.extend(["", "Sonnet and Opus are not plotted:", "too few answers were scorable.", "These zeros are not error rates", "on the full plan set.", "", "DECEMBER BASELINE CODE"])
    for key, name in (("h", "Haiku"), ("s", "Sonnet"), ("o", "Opus")):
        block = claude_code[key]
        slip = f"{block['false_accepts_format_only']}/{block['format_only_scored']}"
        wrong = f"{block['false_accepts_substantive']}/{block['substantive_scored']}"
        right.append(f"{name:<12}{slip:>7}   {wrong:>7}")
    right.append("Not development-screened.")
    fig.text(0.70, 0.72, "\n".join(right), ha="left", va="top", fontsize=8.6,
             family="DejaVu Sans Mono", color=INK, linespacing=1.5)
    _title(
        fig,
        "Rules-only false accepts on naming slips and wrong actions",
        "Points use scored cases. Low-coverage December judges are reported separately at right.",
    )
    _note(fig, "J4: 80 wrong and 134 slips. W_A: 149 slips and one error. December counts are rules-only, not paired counts.")
    path = OUT / "two_questions.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def overlap(t2b: dict, corrected: dict, t2c: dict) -> Path:
    rows = [
        ("t2b, all verifiers, preregistered analysis", t2b["all"]["h3"], "334 plans", True),
        ("t2b, all verifiers, world seeds resampled", corrected["all_verifier_h3"], "333 plans", True),
        ("t2b, screened verifiers", corrected["screened_h3"], "197 plans, minimum not met", False),
        ("t2c, screened, J1 to J5", t2c["A3"]["t2c_panel"]["h3"], "197 plans, exploratory", False),
        ("t2c, screened, J1 to J3", t2c["A3"]["continuity_panel"]["h3"], "197 plans, exploratory", False),
    ]
    fig, ax = plt.subplots(figsize=(10, 4.9))
    fig.subplots_adjust(left=0.37, right=0.80, top=0.76, bottom=0.2)
    ys = list(range(len(rows)))[::-1]
    for (label, h3, note, solid), y in zip(rows, ys):
        lo, hi = h3["interval"]
        point = h3["contrast"]
        ax.plot([lo, hi], [y, y], color=INK if solid else INK_2, linewidth=2, solid_capstyle="round", zorder=2)
        ax.scatter([point], [y], s=70, color=INK if solid else "white", edgecolors=INK if solid else INK_2,
                   linewidths=2, zorder=3)
        ax.text(1.02, y, note, ha="left", va="center", fontsize=9, color=INK_2, transform=ax.get_yaxis_transform())
    ax.axvline(0, color=INK_2, linewidth=1, zorder=1)
    ax.set_yticks(ys, [r[0] for r in rows])
    ax.tick_params(axis="y", length=0, pad=10)
    ax.set_xlim(-0.09, 0.03)
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("Judge-and-code overlap minus judge-and-judge overlap (95% interval)")
    _title(
        fig,
        "Locked t2b: no detected difference in judge and code error overlap",
        "Excess joint false-accept rate. Below 0 would mean errors overlap less across checker kinds. Filled: met its sample minimum.",
    )
    _note(fig, "November only; Claude was not in this contrast. Screened sets omit duplicate and retry tasks, with 54 of 85 wrong actions.")
    path = OUT / "overlap.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def design() -> Path:
    fig = plt.figure(figsize=(10, 7.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 70)
    ax.axis("off")

    def box(x, y, w, h, title, body, edge=RULE):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", linewidth=1.4,
                                    edgecolor=edge, facecolor="white"))
        ax.text(x + 1.5, y + h - 1.8, title, fontsize=10.5, fontweight="bold", color=INK, va="top")
        ax.text(x + 1.5, y + h - 5.2, body, fontsize=9.2, color=INK_2, va="top", linespacing=1.45)

    def arrow(x0, y0, x1, y1):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>", color=INK_2, lw=1.2, shrinkA=0, shrinkB=0))

    ax.text(2, 68, "Study design", fontsize=13.5, fontweight="bold", color=INK, va="top")
    ax.text(2, 64.4, "One plan set, a locked November study, and a later exploratory Claude run.",
            fontsize=10, color=INK_2, va="top")
    box(2, 20, 27, 29, "335 agent plans",
        "Three models propose plans for\nrefund or payment tasks in a\nsimulated company.\n132 worlds, 5 task types.\n\n"
        "A program executes every plan\nand labels it: 100 valid,\n235 invalid.")
    box(41, 48, 44, 10, "November judges, locked study",
        "Five judges score plans without rules (t2b),\nthen with the written rules (t2c).", edge=WITH)
    box(41, 35, 44, 10, "November code verifiers",
        "Three authors each write five checks.\nThe checks are development-screened.", edge=CODE)
    box(41, 22, 44, 10, "December Claude judges, exploratory",
        "Three judges: without/with rules and a tool-key\nsentence. Outcomes also withheld on 60 plans.", edge=WITHOUT)
    box(41, 9, 44, 10, "December Claude verifier drafts",
        "Three authors produce 15 baseline and 15\nsentence-conditioned drafts, without screening.", edge=CODE)
    for y in (53, 40, 27, 14):
        arrow(29.8, 23.5, 40.6, y)
    ax.text(87, 30, "Verdicts\nare scored\nagainst the\nprogram's\nlabel.", fontsize=9.2, color=INK_2, va="center")
    path = OUT / "design.png"
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def main() -> None:
    _style()
    OUT.mkdir(exist_ok=True)
    split = _load("format_split.json")
    written = [
        design(),
        rules_effect(split),
        invalid_mix(split),
        two_questions(split),
        overlap(_load("t2b_primary.json"), _load("t2b_corrected.json"), _load("t2c_primary.json")),
    ]
    for path in written:
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
