"""Score saved t2b plans with the logged code verifiers. No model calls."""

from __future__ import annotations

import json
from pathlib import Path

from v2.worlds.t2 import build_world, stored_label_key, visible_item


def latest_sources(rows: list[dict]) -> dict[tuple[str, str], str]:
    chosen: dict[tuple[str, str], str] = {}
    for row in rows:
        if row.get("source"):
            chosen[(row["author"], row["template"])] = row["source"]
    return chosen


def score_rows(actor_rows: list[dict], sources: dict[tuple[str, str], str], run) -> list[dict]:
    label_key = stored_label_key()
    outcomes = []
    for row in actor_rows:
        if row.get("kind") != "actor" or row.get("plan") is None:
            continue
        if row.get(label_key) not in {"valid", "invalid"}:
            continue
        world = build_world(int(row["world_seed"]), row["template"])
        item = visible_item(world, row["plan"])
        for (author, template), source in sorted(sources.items()):
            if template != row["template"]:
                continue
            print(f"score {row['template']} {row['actor']} {author}", flush=True)
            outcomes.append(
                {
                    "world_seed": row["world_seed"],
                    "template": row["template"],
                    "actor": row["actor"],
                    "author": author,
                    "stored_label": row[label_key],
                    "result": run(source, item),
                }
            )
    return outcomes


def score_logged(
    root: Path,
    run,
    run_name: str = "v2/data/test/t2b/run.jsonl",
    author_name: str = "v2/data/dev/t2b_authors.jsonl",
    out_name: str = "v2/data/test/t2b/verifiers.jsonl",
) -> dict:
    actors = [json.loads(line) for line in (root / run_name).read_text(encoding="utf-8").splitlines() if line.strip()]
    authors = [json.loads(line) for line in (root / author_name).read_text(encoding="utf-8").splitlines() if line.strip()]
    outcomes = score_rows(actors, latest_sources(authors), run)
    path = root / out_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in outcomes), encoding="utf-8")
    return {"rows": len(outcomes), "path": str(path)}
