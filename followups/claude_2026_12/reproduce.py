"""Recompute the reported Claude follow-up counts from saved evidence, offline."""

import collections
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from parsing import output_text, single_json_object, strip_fence
from v2.analysis.format_split import normalize_plan
from v2.gen.author_t2 import author_messages, example_for
from v2.gen.pilot_t2 import _parse_verdict
from v2.verifiers.judges.t2c_packet import rules_text
from v2.worlds.t2 import build_world, judge_plan, visible_item

TIERS = ("strict", "normalized", "extracted")
MODELS = ("h", "s", "o")
TEMPLATES = ("duplicate", "policy", "lookalike", "retry", "credit")
CODE_FENCE = re.compile(r"(?ims)^[ \t]*```(?:python|py)?[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*$")


def read_jsonl(name):
    with gzip.open(HERE / "data" / name, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def check_data_hashes():
    protocol = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
    for name, expected in protocol["data_sha256"].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Data hash mismatch: " + name)
    return protocol


def parse(row):
    result = row.get("result") or {}
    message = result.get("message") or {}
    text, _ = output_text(message)
    extracted, _ = single_json_object(text)
    completed = result.get("type") == "succeeded" and message.get("stop_reason") == "end_turn"
    variants = {"strict": text, "normalized": strip_fence(text), "extracted": extracted}
    return {tier: _parse_verdict(value) if completed and value is not None else None for tier, value in variants.items()}


def check_responses(raw, case_ids, expected_count, protocol):
    expected = {m + "_" + cid for m in MODELS for cid in case_ids}
    ids = [r["custom_id"] for r in raw]
    if len(ids) != expected_count or len(ids) != len(set(ids)) or set(ids) != expected:
        raise ValueError("Model responses do not match the frozen cases")
    for row in raw:
        result = row.get("result") or {}
        message = result.get("message") or {}
        model = row["custom_id"].split("_", 1)[0]
        if message.get("model") != protocol["model_ids"][model] or (message.get("usage") or {}).get("service_tier") != "batch":
            raise ValueError("Unexpected returned model or service tier")


def raw_cost(rows, protocol):
    total = collections.defaultdict(float)
    for row in rows:
        model = row["custom_id"].split("_", 1)[0]
        usage = (row["result"].get("message") or {}).get("usage") or {}
        if usage.get("cache_creation_input_tokens", 0) or usage.get("cache_read_input_tokens", 0):
            raise ValueError("Unexpected prompt-caching usage")
        pin, pout = protocol["batch_prices_usd_per_million_input_output"][model]
        total[model] += (usage["input_tokens"] * pin + usage["output_tokens"] * pout) / 1_000_000
    return dict(total)


def transitions(pairs):
    count = collections.Counter((before, after) for before, after in pairs
                                if before in ("valid", "invalid") and after in ("valid", "invalid"))
    return {"matched": sum(count.values()),
            **{a + "_to_" + b: count[(a, b)] for a in ("valid", "invalid") for b in ("valid", "invalid")}}


def require_counts(actual, expected, keys, label):
    for key in keys:
        if actual[key] != expected[key]:
            raise AssertionError((label, key, actual[key], expected[key]))


def judge_counts(inputs, raw, expected, protocol):
    cases = {r["case"]["case_id"]: r for r in inputs}
    check_responses(raw, cases, 2190, protocol)
    for model, cost in raw_cost(raw, protocol).items():
        if abs(cost - protocol["judge_cost_usd_by_model"][model]) > 1e-9:
            raise AssertionError("Original judge cost mismatch")
    values = {(row["custom_id"].split("_", 1)[0], row["custom_id"].split("_", 1)[1]): parse(row) for row in raw}
    grouped = collections.defaultdict(dict)
    for cid, item in cases.items():
        grouped[item["case"]["pair"]][item["case"]["condition"]] = cid
    original_prompt = (ROOT / "v2/verifiers/judges/t2_judge.txt").read_text(encoding="utf-8").strip()
    locked_rules = rules_text(ROOT)
    for group in grouped.values():
        source = cases[group["no_rules"]]
        reference = source["reference"]
        prefix, body = source["case"]["prompt"].split("\n", 1)
        if prefix != original_prompt:
            raise ValueError("Original judge prompt differs")
        packet = json.loads(body)
        world = build_world(reference["world_seed"], reference["template"])
        plan = packet["plan"]
        reconstructed = json.loads(json.dumps(visible_item(world, plan), ensure_ascii=False))
        if packet != reconstructed or (judge_plan(world, plan).label == "valid") != reference["valid"]:
            raise ValueError("Original judge packet or oracle label differs")
        category = ("valid" if reference["valid"] else
                    "format_only" if judge_plan(world, normalize_plan(world, plan)).label == "valid" else "substantive")
        if category != reference["category"]:
            raise ValueError("Original post-hoc category differs")
        full = dict(reconstructed)
        full["rules"] = locked_rules
        rules_prompt = original_prompt + "\n" + json.dumps(full, ensure_ascii=False)
        if cases[group["rules"]]["case"]["prompt"] != rules_prompt:
            raise ValueError("Full-rules judge packet differs")
        if "withheld" in group:
            altered = {key: value for key, value in full.items() if key not in ("final_state", "state_diff")}
            withheld_prompt = original_prompt.replace("and both states", "and the initial state") + "\n" + json.dumps(altered, ensure_ascii=False)
            if original_prompt.count("and both states") != 1 or cases[group["withheld"]]["case"]["prompt"] != withheld_prompt:
                raise ValueError("Withheld-outcome packet differs")
    for model in MODELS:
        for tier in TIERS:
            section = expected[model][tier]["all"]
            for condition in ("no_rules", "rules", "withheld"):
                for category in ("valid", "substantive", "format_only"):
                    selected = [cid for cid, item in cases.items() if item["case"]["condition"] == condition
                                and item["reference"]["category"] == category]
                    scored = [values[(model, cid)][tier] for cid in selected if values[(model, cid)][tier] in ("valid", "invalid")]
                    error = "invalid" if category == "valid" else "valid"
                    actual = {"returned": len(selected), "scorable": len(scored), "errors": scored.count(error)}
                    require_counts(actual, section[condition][category], actual, (model, tier, condition, category))
            for name, before, after in (("rule_flips", "no_rules", "rules"), ("outcome_flips", "rules", "withheld")):
                for category in ("valid", "substantive", "format_only"):
                    pairs = []
                    for group in grouped.values():
                        if before in group and after in group and cases[group[before]]["reference"]["category"] == category:
                            pairs.append((values[(model, group[before])][tier], values[(model, group[after])][tier]))
                    actual = transitions(pairs)
                    require_counts(actual, section[name][category], actual, (model, tier, name, category))
    return cases, values


def schema_counts(inputs, raw, baseline_cases, baseline_values, expected, protocol):
    cases = {r["case"]["case_id"]: r for r in inputs}
    check_responses(raw, cases, 1005, protocol)
    if abs(sum(raw_cost(raw, protocol).values()) - protocol["additional_cost_usd"]["schema"]) > 1e-9:
        raise AssertionError("Schema intervention cost mismatch")
    values = {(r["custom_id"].split("_", 1)[0], r["custom_id"].split("_", 1)[1]): parse(r) for r in raw}
    for cid, item in cases.items():
        source = item["reference"]["source_case_id"]
        if item["case"]["prompt"] != baseline_cases[source]["case"]["prompt"] + "\n\n" + protocol["schema_sentence"]:
            raise AssertionError("Schema prompt differs by more than the one sentence")
        for model in MODELS:
            if item["reference"]["baseline"][model] != baseline_values[(model, source)]:
                raise AssertionError("Saved baseline verdict differs from the raw baseline")
    for model in MODELS:
        for tier in TIERS:
            for category in ("tool_name", "tool_name_format_only", "substantive", "valid", "other_format"):
                def matches(ref):
                    if category == "tool_name":
                        return ref["tool_name_only"]
                    if category == "tool_name_format_only":
                        return ref["tool_name_only"] and ref["category"] == "format_only"
                    if category == "other_format":
                        return not ref["tool_name_only"] and ref["category"] == "format_only"
                    return ref["category"] == category
                selected = [(cid, x) for cid, x in cases.items() if matches(x["reference"])]
                pairs = [(baseline_values[(model, x["reference"]["source_case_id"])][tier], values[(model, cid)][tier])
                         for cid, x in selected]
                actual = {"planned": len(selected), "returned": len(selected), **transitions(pairs)}
                require_counts(actual, expected[model][tier][category], actual, (model, tier, category))


def author_prompts(protocol):
    inputs = read_jsonl("author_inputs.jsonl.gz")
    results = read_jsonl("author_results.jsonl.gz")
    original = {x["case"]["template"]: x["case"] for x in inputs if x["arm"] == "original"}
    if len(original) != 5 or len(results) != 35:
        raise ValueError("Authoring evidence is incomplete")
    dev = [json.loads(line) for line in (ROOT / "v2/data/dev/t2b_pilot.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    for template, case in original.items():
        example = example_for(dev, template, seeds={20261124, 20261125})
        if case["prompt"] != author_messages(ROOT, template, example)[0]["content"]:
            raise AssertionError("Authoring prompt does not match the pinned original")
    for item in inputs:
        if item["arm"] != "retry_or_schema":
            continue
        case = item["case"]
        original_prompt = original[case["template"]]["prompt"]
        expected = original_prompt if case["arm"] == "retry" else original_prompt + "\n\n" + protocol["schema_sentence"]
        if case["prompt"] != expected:
            raise AssertionError("A retry or schema author prompt changed unexpectedly")
    counts = collections.Counter(x["arm"] for x in results)
    if counts != {"original": 15, "retry_or_schema": 20}:
        raise AssertionError("Unexpected author response counts")
    requests = json.loads((HERE / "data/author_requests.json").read_text(encoding="utf-8"))
    expected_old = {model + "_" + case["case_id"] for model in MODELS for case in original.values()}
    expected_new = {r["custom_id"] for r in requests["retry_requests"]}
    old = [x["response"] for x in results if x["arm"] == "original"]
    new = [x["response"] for x in results if x["arm"] == "retry_or_schema"]
    for rows, ids in ((old, expected_old), (new, expected_new)):
        actual = [r["custom_id"] for r in rows]
        if len(actual) != len(set(actual)) or set(actual) != ids:
            raise ValueError("Authoring response IDs do not match their requests")
        for row in rows:
            model = row["custom_id"].split("_", 1)[0]
            message = row["result"].get("message") or {}
            if message.get("model") != protocol["model_ids"][model] or (message.get("usage") or {}).get("service_tier") != "batch":
                raise ValueError("Unexpected authoring model or service tier")
    if sum((r["result"].get("message") or {}).get("stop_reason") == "max_tokens" for r in old) != 5:
        raise AssertionError("Unexpected original truncation count")
    if any((r["result"].get("message") or {}).get("stop_reason") != "end_turn" for r in new):
        raise AssertionError("Unexpected retry or schema truncation")
    for name, rows in (("verifiers", old), ("verifier_retries", new)):
        if abs(sum(raw_cost(rows, protocol).values()) - protocol["additional_cost_usd"][name]) > 1e-9:
            raise AssertionError("Authoring cost mismatch")
    return {x["response"]["custom_id"]: x["response"] for x in results}


def verifier_counts(drafts, cases, results, expected, author_responses):
    environment = json.loads((HERE / "data/verifier_environment.json").read_text(encoding="utf-8"))
    for name, key in (("verifier_runner_source.txt", "runner_sha256"), ("verifier_audit_source.txt", "audit_builder_sha256")):
        if hashlib.sha256((HERE / "data" / name).read_bytes()).hexdigest() != environment[key]:
            raise ValueError("Saved Docker evaluation source hash mismatch")
    by_draft = {d["id"]: d for d in drafts}
    by_case = {c["id"]: c for c in cases}
    if len(by_draft) != 30 or len(by_case) != 387:
        raise ValueError("Unexpected draft or verifier case count")
    for d in drafts:
        if hashlib.sha256(d["source"].encode("utf-8")).hexdigest() != d["sha256"]:
            raise ValueError("Saved verifier source hash mismatch")
        target = d["model"] + "_" + (("s_" if d["arm"] == "schema" else "r_") if d["max_tokens"] == 12000 else "") + "v" + d["template"]
        response = author_responses.get(target)
        if response is None:
            raise ValueError("A draft has no saved author response")
        message = response["result"].get("message") or {}
        text, _ = output_text(message)
        parts = CODE_FENCE.findall(text) or [text]
        if message.get("stop_reason") != "end_turn" or len(parts) != 1 or parts[0] != d["source"]:
            raise ValueError("A verifier draft differs from its saved author response")
    expected_ids = {(d["id"], c["id"]) for d in drafts for c in cases if d["template"] == c["template"]}
    result_ids = [(r["draft_id"], r["id"]) for r in results]
    if len(result_ids) != 2322 or len(set(result_ids)) != len(result_ids) or set(result_ids) != expected_ids:
        raise ValueError("Docker result IDs do not match the draft and case manifest")
    wanted = {(r["draft"], r["group"]): r for r in expected["rows"]}
    grouped = collections.defaultdict(list)
    for r in results:
        if r["status"] == "ok" and type(r["value"]) is not bool:
            raise ValueError("A successful verifier result is not boolean")
        if r["status"] != "ok" and r["value"] is not None:
            raise ValueError("An unsuccessful verifier result contains a verdict")
        grouped[(r["draft_id"], by_case[r["id"]]["group"])].append(r)
    for draft in drafts:
        for group in ("test", "hand_audit", "focused"):
            selected = grouped[(draft["id"], group)]
            valid = [r for r in selected if by_case[r["id"]]["label"] == "valid"]
            invalid = [r for r in selected if by_case[r["id"]]["label"] == "invalid"]
            valid_ok = [r for r in valid if r["status"] == "ok"]
            invalid_ok = [r for r in invalid if r["status"] == "ok"]
            actual = {"valid_total": len(valid), "valid_scored": len(valid_ok),
                      "false_rejects": sum(r["value"] is False for r in valid_ok),
                      "invalid_total": len(invalid), "invalid_scored": len(invalid_ok),
                      "false_accepts": sum(r["value"] is True for r in invalid_ok),
                      "errors": sum(r["status"] != "ok" for r in selected)}
            require_counts(actual, wanted[(draft["id"], group)], actual, (draft["id"], group))
    by_identity = {(d["arm"], d["model"], d["template"]): d for d in drafts}
    by_result = {(r["draft_id"], r["id"]): r for r in results}
    expected_pairs = {(p["model"], p["template"]): p for p in expected["paired_test_results"]}
    for model in MODELS:
        for template in TEMPLATES:
            before = by_identity[("baseline", model, template)]
            after = by_identity[("schema", model, template)]
            wanted_pair = expected_pairs[(model, template)]
            if wanted_pair["same_cap"] != (before["max_tokens"] == after["max_tokens"]):
                raise AssertionError("Verifier pair cap mismatch")
            for label in ("valid", "invalid"):
                matched = [(by_result[(before["id"], c["id"])], by_result[(after["id"], c["id"])])
                           for c in cases if c["group"] == "test" and c["template"] == template and c["label"] == label
                           and by_result[(before["id"], c["id"])]["status"] == by_result[(after["id"], c["id"])]["status"] == "ok"]
                actual = {"matched": len(matched),
                          "accept_to_reject": sum(a["value"] and not b["value"] for a, b in matched),
                          "reject_to_accept": sum(not a["value"] and b["value"] for a, b in matched)}
                require_counts(actual, wanted_pair[label], actual, (model, template, label))


def rule_pairs(tier, category):
    """Matched before/after accepts for one parser and one plan class.

    before is the no-rules response and after is the rules response.
    A pair counts only when both verdicts are valid or invalid.
    planned is every saved pair of that class, including unscored ones.
    """
    inputs = {row["case"]["case_id"]: row for row in read_jsonl("judge_inputs.jsonl.gz")}
    values = {}
    for row in read_jsonl("judge_results.jsonl.gz"):
        model, case_id = row["custom_id"].split("_", 1)
        values[(model, case_id)] = parse(row)
    grouped = collections.defaultdict(dict)
    for case_id, item in inputs.items():
        grouped[item["case"]["pair"]][item["case"]["condition"]] = case_id
    report = {}
    for model in MODELS:
        pairs = []
        planned = 0
        for group in grouped.values():
            if "no_rules" not in group or "rules" not in group:
                continue
            if inputs[group["no_rules"]]["reference"]["category"] != category:
                continue
            planned += 1
            pairs.append((values[(model, group["no_rules"])][tier], values[(model, group["rules"])][tier]))
        got = transitions(pairs)
        report[model] = {
            "planned": planned,
            "matched": got["matched"],
            "before": got["valid_to_invalid"] + got["valid_to_valid"],
            "after": got["invalid_to_valid"] + got["valid_to_valid"],
        }
    return report


def verify():
    protocol = check_data_hashes()
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    baseline, values = judge_counts(read_jsonl("judge_inputs.jsonl.gz"), read_jsonl("judge_results.jsonl.gz"), expected["judges"], protocol)
    schema_counts(read_jsonl("schema_inputs.jsonl.gz"), read_jsonl("schema_results.jsonl.gz"),
                  baseline, values, expected["schema"], protocol)
    author_responses = author_prompts(protocol)
    verifier_counts(read_jsonl("verifier_drafts.jsonl.gz"), read_jsonl("verifier_cases.jsonl.gz"),
                    read_jsonl("verifier_results.jsonl.gz"), expected["verifiers"], author_responses)
    return expected


if __name__ == "__main__":
    verify()
    print("Verified 2,190 judge responses, 1,005 schema responses, 35 author responses, and 2,322 Docker checks.")
