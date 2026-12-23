"""Runs only inside the replay container. No reference answers are mounted."""

import json
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576))


def invoke(app, work, x):
    with tempfile.TemporaryFile() as output:
        subprocess.run(
            [sys.executable, "-B", str(app / "main.py")],
            cwd=work,
            input=json.dumps(x).encode(),
            timeout=30,
            stdout=output,
            check=True,
        )
        output.seek(0)
        return json.load(output)


def scenario(stage, steps, legacy):
    outputs = []
    with tempfile.TemporaryDirectory() as work:
        for i, x in enumerate(steps):
            folder = Path(work)
            app = Path("/app")
            if i < legacy:
                app = Path(
                    "/v3" if stage == 4 else "/v2" if x.get("version") == 2 else "/v1"
                )
            if stage == 4 and ("node" in x or i < legacy):
                folder = folder / x.get("node", "A")
                folder.mkdir(exist_ok=True)
            if stage == 4 and "node" in x:
                messages = []
                for h in x["receive"]:
                    if isinstance(h, str):
                        messages.extend(outputs[int(h[1:])]["send"])
                    else:
                        messages.append(h)
                x["receive"] = messages
            reply = invoke(app, folder, x)
            if reply is None:
                raise ValueError("empty response")
            outputs.append(None if i < legacy else reply)
    return outputs


def suite(app, stage, base, internal):
    args = ["discover"]
    names = sorted(p.stem for p in app.glob("test*.py"))
    if not list(app.glob("*/test*.py")):
        if stage == 3 and not base and not internal and any("v3" in n for n in names):
            args = sorted(names, key=lambda n: "v3" not in n and "events" not in n)
        if stage == 4:
            first = [
                "life",
                "ledger",
                "peer",
                "ticket",
                "v4",
                "period",
                "mutual",
                "replica",
                "mesh",
                "balance",
                "event4",
            ]
            args = sorted(names, key=lambda n: (not any(q in n for q in first), n))
    cmd = [sys.executable, "-B", "-m", "unittest", *args, "-v"]
    if not base:
        cmd.append("-f")
    p = subprocess.run(
        cmd,
        check=False,
        cwd=app,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=600,
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
            "PYTHONHASHSEED": "0",
        },
    )
    text = p.stdout.decode(errors="replace")
    count = re.search(r"Ran (\d+) tests?", text)
    if (
        not count
        or not int(count[1])
        or (
            p.returncode
            and (base or not re.search(r"^(?:FAIL|ERROR):", text, re.MULTILINE))
        )
    ):
        raise RuntimeError(text[-1200:])
    return int(count[1]), bool(p.returncode)


def mutations(stage, changes, probes, internal):
    result = {}
    for key, files in {"base": {}, **changes}.items():
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            shutil.copytree("/app", app)
            for path, body in files.items():
                (app / path).write_text(body)
            answers = {}
            for name, steps in probes.items():
                if key not in ("base", name):
                    continue
                with tempfile.TemporaryDirectory() as work:
                    for step in steps:
                        answers[name] = invoke(app, work, step)
            tests, failed = suite(app, stage, key == "base", internal)
            result[key] = [tests, failed, answers]
    return result


mode, payload = json.load(sys.stdin)
if mode == "acceptance":
    print(json.dumps([scenario(*entry) for entry in payload]))
else:
    print(json.dumps(mutations(*payload)))
