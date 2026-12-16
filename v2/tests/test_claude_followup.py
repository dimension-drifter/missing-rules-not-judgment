import runpy
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FOLLOWUP = ROOT / "followups" / "claude_2026_12"


def test_saved_followup_reproduces_offline() -> None:
    result = subprocess.run([sys.executable, "-B", str(FOLLOWUP / "reproduce.py")], cwd=ROOT,
                            capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stderr
    assert "2,190 judge responses" in result.stdout
    assert "2,322 Docker checks" in result.stdout


def test_strict_opus_substantive_pairs_are_unmatched() -> None:
    import importlib.util

    sys.path.insert(0, str(FOLLOWUP))
    spec = importlib.util.spec_from_file_location("claude_reproduce", FOLLOWUP / "reproduce.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    strict = module.rule_pairs("strict", "substantive")
    assert strict["o"]["planned"] == 85
    assert strict["o"]["matched"] == 0
    assert strict["h"] == {"planned": 85, "matched": 85, "before": 25, "after": 3}
    normalized = module.rule_pairs("normalized", "substantive")
    assert normalized["o"] == {"planned": 85, "matched": 85, "before": 25, "after": 0}


def test_parser_rejects_ambiguous_json_without_executing_code() -> None:
    functions = runpy.run_path(str(FOLLOWUP / "parsing.py"))
    extract = functions["single_json_object"]
    assert extract('before {"verdict":"valid"} after')[1] == "single_object"
    assert extract('nothing here')[1] == "zero_objects"
    assert extract('{"verdict":"valid"} and {"verdict":"invalid"}')[1] == "multiple_objects"
    assert extract('{"verdict":"valid"}"{"verdict":"invalid"}')[0] is None
