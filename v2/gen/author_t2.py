"""Ask three author models for one verifier function per template. A rerun skips logged pairs."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from study.clients import TransportError

from v2.checks.g9_label_blind import WORDS
from v2.gen.paid import PaidBudget, PaidKeysExhausted, open_paid
from v2.verifiers.code.screen import dev_items
from v2.worlds.t2 import TEMPLATES

AUTHORS = ("W_A", "W_B", "W_C")
GEMINI_PAUSE_S = 4.5


def author_path(root: Path) -> Path:
    return root / "v2" / "data" / "dev" / "t2_authors.jsonl"


def rules_text(root: Path) -> str:
    source = (root / "v2" / "worlds" / "t2_rules.md").read_text(encoding="utf-8")
    kept = [line for line in source.splitlines() if not WORDS.search(line)]
    return "\n".join(kept).strip()


def example_for(rows: list[dict], template: str, seed: int = 20261123, seeds: set[int] | None = None) -> dict:
    matches = [row for row in dev_items(rows, seed, seeds) if row["template"] == template]
    if not matches:
        raise RuntimeError(template)
    return matches[0]["item"]


def author_messages(root: Path, template: str, example: dict) -> list[dict[str, str]]:
    prompt = (root / "v2" / "verifiers" / "code" / "prompts" / "t2_author.txt").read_text(encoding="utf-8").strip()
    body = "\n\n".join(
        [
            prompt,
            "Rules:",
            rules_text(root),
            f"Write the function for the {template} template only.",
            "Example item:",
            json.dumps(example, ensure_ascii=False),
        ]
    )
    return [{"role": "user", "content": body}]


def extract_source(text: str) -> str | None:
    fences = re.findall(r"```(?:python)?\s*(.*?)```", text, re.S)
    chosen = None
    for body in fences or [text]:
        start = body.find("def verify")
        if start >= 0:
            chosen = body[start:].strip()
    return chosen


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _done(path: Path) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    done = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("source"):
            done.add((row["author"], row["template"]))
    return done


def _call(paid, key: str, messages: list[dict]) -> dict:
    provider = paid.caller.config.role(key).provider
    try:
        result = paid.call("writer", key, messages, False, "t2-author", "author")
    except (PaidBudget, PaidKeysExhausted, TransportError) as exc:
        return {"error": type(exc).__name__, "text": "", "call_id": "", "model_returned": None, "cost_usd": 0.0}
    if provider == "gemini":
        time.sleep(GEMINI_PAUSE_S)
    return {
        "error": result.error,
        "text": result.text,
        "call_id": result.call_id,
        "model_returned": result.model_returned,
        "cost_usd": result.cost_usd,
    }


def failure_notes(rows: list[dict], limit: int = 3) -> list[str]:
    notes = []
    for row in rows:
        result = row.get("result")
        item = json.dumps(row.get("item"), ensure_ascii=False)
        if result == "verifier_error":
            notes.append("The function did not return a single boolean.\n" + item)
        elif row.get("planted") and result != "false":
            notes.append(f"The function returned {result}. It must return false.\n" + item)
        elif row.get("stored_label") == "valid" and not row.get("planted") and result != "true":
            notes.append(f"The function returned {result}. It must return true.\n" + item)
        if len(notes) >= limit:
            break
    return notes


def repair_messages(source: str, notes: list[str]) -> list[dict[str, str]]:
    body = "\n\n".join(
        [
            "The function failed its screen. Return one corrected Python function named verify. It takes one dict named item and returns true or false. Use only the item fields. Do not read files or the network.",
            "Current function:",
            source,
            "Screen results:",
            "\n".join(notes),
        ]
    )
    return [{"role": "user", "content": body}]


def _repairs_done(path: Path) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    done = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("attempt") == "repair":
            done.add((row["author"], row["template"]))
    return done


def repair(root: Path) -> dict:
    from v2.tests.oracle_audit.cases import CASES
    from v2.verifiers.code.sandbox import run_source
    from v2.verifiers.code.screen import dev_items, execute, planted_invalid_items

    path = author_path(root)
    done = _repairs_done(path)
    report = json.loads((root / "v2" / "results" / "t2_screen.json").read_text(encoding="utf-8"))
    failed = {(row["author"], row["template"]) for row in report["reports"] if not row["passed"]}
    latest: dict[tuple[str, str], dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("source") and row.get("attempt") != "repair":
            latest[(row["author"], row["template"])] = row
    pilot_rows = [json.loads(line) for line in (root / "v2" / "data" / "dev" / "t2_pilot.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    items = [*dev_items(pilot_rows), *planted_invalid_items(CASES)]
    paid = open_paid(root)
    wrote = 0
    groq_sent = False
    try:
        for author in AUTHORS:
            for template in TEMPLATES:
                pair = (author, template)
                if pair not in failed or pair in done or pair not in latest:
                    continue
                if author == "W_B" and groq_sent:
                    time.sleep(45)
                matched = [item for item in items if item["template"] == template]
                outcomes = execute(latest[pair]["source"], matched, run_source)
                for outcome, item in zip(outcomes, matched):
                    outcome["item"] = item["item"]
                print(f"call repair {author} {template}", flush=True)
                called = _call(paid, author, repair_messages(latest[pair]["source"], failure_notes(outcomes)))
                if called["error"] and "429" in str(called["error"]):
                    time.sleep(45)
                    called = _call(paid, author, repair_messages(latest[pair]["source"], failure_notes(outcomes)))
                source = extract_source(called["text"]) if not called["error"] else None
                _append(
                    path,
                    {
                        "author": author,
                        "template": template,
                        "attempt": "repair",
                        "source": source,
                        "call_id": called["call_id"],
                        "model_returned": called["model_returned"],
                        "cost_usd": called["cost_usd"],
                        "error": called["error"],
                    },
                )
                wrote += 1
                if author == "W_B":
                    groq_sent = True
                print(f"repair {author} {template} {called['model_returned']}", flush=True)
    finally:
        paid.close()
    return {"wrote": wrote, "path": str(path)}


def run(root: Path, filename: str = "t2_authors.jsonl", pilot_name: str = "t2_pilot.jsonl", seed: int = 20261123, seeds: set[int] | None = None) -> dict:
    path = root / "v2" / "data" / "dev" / filename
    done = _done(path)
    pilot = root / "v2" / "data" / "dev" / pilot_name
    rows = [json.loads(line) for line in pilot.read_text(encoding="utf-8").splitlines() if line.strip()]
    paid = open_paid(root)
    wrote = 0
    try:
        for author in AUTHORS:
            for template in TEMPLATES:
                if (author, template) in done:
                    continue
                print(f"call author {author} {template}", flush=True)
                called = _call(paid, author, author_messages(root, template, example_for(rows, template, seed, seeds)))
                source = extract_source(called["text"]) if not called["error"] else None
                _append(
                    path,
                    {
                        "author": author,
                        "template": template,
                        "source": source,
                        "call_id": called["call_id"],
                        "model_returned": called["model_returned"],
                        "cost_usd": called["cost_usd"],
                        "error": called["error"],
                    },
                )
                wrote += 1
                print(f"author {author} {template} {called['model_returned']}", flush=True)
    finally:
        paid.close()
    return {"wrote": wrote, "path": str(path)}
