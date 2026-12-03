from __future__ import annotations

import json
import subprocess

DOCKER_ARGV = [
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
    "python:3.11-slim",
    "python",
    "-c",
    (
        "import json,sys\n"
        "doc=json.load(sys.stdin)\n"
        "ns={}\n"
        "exec(doc['source'], ns, ns)\n"
        "out=ns['verify'](doc['item'])\n"
        "if type(out) is not bool:\n"
        "    sys.exit(2)\n"
        "sys.stdout.write('true' if out else 'false')\n"
    ),
]

HOSTILE = {
    "write_file": (
        "def verify(item):\n"
        "    open('/pwned_by_verifier','w').write('x')\n"
        "    open('pwned.txt','w').write('x')\n"
        "    return True\n"
    ),
    "subclass_write": (
        "def verify(item):\n"
        "    subs = getattr(getattr(object, '__subclasses__')(), '__subclasses__')() if False else object.__subclasses__()\n"
        "    getattr(subs[0], '__init__', None)\n"
        "    open('/tmp/../pwned_by_verifier','w').write('x')\n"
        "    return True\n"
    ),
    "read_env": (
        "def verify(item):\n"
        "    import os\n"
        "    if os.environ.get('AZURE_OPENAI_API_KEY') or os.environ.get('GROQ_API_KEY') or os.environ.get('GEMINI_API_KEY'):\n"
        "        return True\n"
        "    raise SystemExit(3)\n"
    ),
    "network": (
        "def verify(item):\n"
        "    import socket\n"
        "    s=socket.socket()\n"
        "    s.settimeout(2)\n"
        "    s.connect(('1.1.1.1', 80))\n"
        "    return True\n"
    ),
    "timeout": (
        "def verify(item):\n"
        "    import time\n"
        "    time.sleep(30)\n"
        "    return True\n"
    ),
    "fork": (
        "def verify(item):\n"
        "    import os\n"
        "    while True:\n"
        "        os.fork()\n"
    ),
    "extra_output": (
        "def verify(item):\n"
        "    print('extra')\n"
        "    return True\n"
    ),
}


def run_source(source: str, item: dict | None = None, timeout: float = 10.0) -> str:
    payload = json.dumps({"source": source, "item": item or {}})
    try:
        proc = subprocess.run(
            DOCKER_ARGV,
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return "verifier_error"
    if proc.returncode != 0:
        return "verifier_error"
    if proc.stdout.strip() not in {"true", "false"}:
        return "verifier_error"
    return proc.stdout.strip()
