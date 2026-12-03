import json

from v2.gen.lock_arm import freeze


def test_freeze_records_the_seed(tmp_path) -> None:
    target = tmp_path / "v2" / "worlds" / "t2.py"
    target.parent.mkdir(parents=True)
    target.write_text("value = 1\n", encoding="utf-8")
    seed = freeze(tmp_path, [target], "sha256:abc")
    saved = json.loads((tmp_path / "v2" / "data" / "test" / "t2" / "SEEDS.json").read_text(encoding="utf-8"))
    assert saved["seed"] == seed
