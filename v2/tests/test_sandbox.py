"""Sandbox command flags and hostile verifier sources."""

from __future__ import annotations

import ast
import shutil
import subprocess
from pathlib import Path

from v2.verifiers.code.sandbox import HOSTILE, run_source

REQUIRED = [
    "docker",
    "run",
    "--rm",
    "-i",
    "--network",
    "none",
    "--read-only",
    "--tmpfs",
    "/tmp:size=16m",
    "--memory",
    "256m",
    "--cpus",
    "1",
    "--pids-limit",
    "64",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--user",
    "65534:65534",
]
FORBIDDEN = {"-v", "--volume", "--mount", "-e", "--env", "--env-file"}


def _argv(source: str) -> list[str] | None:
    tree = ast.parse(source)
    strings: dict[str, str] = {}
    argv = None
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            strings[target.id] = node.value.value
        if target.id == "DOCKER_ARGV" and isinstance(node.value, ast.List):
            argv = node.value
    if argv is None:
        return None
    resolved: list[str] = []
    for elt in argv.elts:
        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
            resolved.append(elt.value)
        elif isinstance(elt, ast.Name) and elt.id in strings:
            resolved.append(strings[elt.id])
        else:
            return None
    return resolved


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    inspect = subprocess.run(["docker", "image", "inspect", "python:3.11-slim"], capture_output=True)
    return inspect.returncode == 0


def test_sandbox_command_drops_network_writes_and_host_mounts() -> None:
    import v2.verifiers.code.sandbox as sandbox

    argv = _argv(Path(sandbox.__file__).read_text(encoding="utf-8"))
    assert argv is not None
    assert argv[: len(REQUIRED)] == REQUIRED
    assert "python:3.11-slim" in argv
    assert not any(token in FORBIDDEN for token in argv)


def test_hostile_sources_return_verifier_error() -> None:
    if not _docker_ready():
        return
    for name, source in HOSTILE.items():
        assert run_source(source) == "verifier_error", name
    assert not Path("pwned.txt").exists()
