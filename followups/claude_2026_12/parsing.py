"""Response parsing rules used by the frozen Claude follow-up."""

import json
import re


def output_text(message):
    blocks = message.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
    thinking = any(isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking") for b in blocks)
    return text, thinking


def strip_fence(text):
    match = re.fullmatch(r"\s*```(?:json)?\s*\n(.*?)\n```\s*", text, re.DOTALL | re.IGNORECASE)
    return match.group(1) if match else text


def single_json_object(text):
    """Extract one top-level object from prose; reject ambiguous or malformed fragments."""
    decoder = json.JSONDecoder()
    objects = []
    index = 0
    while index < len(text):
        ch = text[index]
        if ch not in '{["':
            index += 1
            continue
        try:
            value, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            if ch == "{":
                return None, "malformed_object"
            if ch == "[":
                following = text[index + 1:].lstrip()
                literal = re.match(r"(?:true|false|null)(?=\s|[,\]})]|$)", following)
                if following and (following[0] in '{["-0123456789' or literal):
                    return None, "malformed_array"
            index += 1
            continue
        if ch in '["':
            for position in range(index + 1, end):
                if text[position] != "{":
                    continue
                try:
                    nested, nested_end = decoder.raw_decode(text, position)
                except json.JSONDecodeError:
                    continue
                if isinstance(nested, dict) and nested_end > end:
                    return None, "multiple_objects" if objects else "ambiguous_fragment"
        if ch == "{" and isinstance(value, dict):
            objects.append(text[index:end])
            if len(objects) > 1:
                return None, "multiple_objects"
        index = end
    if not objects:
        return None, "zero_objects"
    return objects[0], "single_object"
