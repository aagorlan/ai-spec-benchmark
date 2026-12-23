"""Independent black-box acceptance. Expected outputs always stay on the host."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

IMAGE = "python@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14"
WORKER = r"""
import sys,json,subprocess,tempfile,resource
resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576))
results=[]
for case in json.load(sys.stdin):
    outputs=[]
    with tempfile.TemporaryDirectory() as work:
        for x in case:
            try:
                with tempfile.TemporaryFile() as output:
                    p=subprocess.run([sys.executable,'-B','/app/main.py'],cwd=work,
                        input=json.dumps(x).encode(),timeout=3,stdout=output,stderr=subprocess.DEVNULL)
                    output.seek(0)
                    value=json.load(output) if p.returncode==0 else None
                    outputs.append(value)
            except Exception:
                outputs.append(None)
    results.append(outputs)
print(json.dumps(results))
"""


def canonical(x):
    return json.dumps(x, ensure_ascii=True, sort_keys=True, allow_nan=False)


def grade(cases, actual):
    if len(cases) != len(actual):
        raise ValueError("invalid report")
    result = []
    for case, got in zip(cases, actual):
        try:
            ok = canonical(case["expected"]) == canonical(got)
        except (TypeError, ValueError):
            ok = False
        result.append(
            {
                "id": case["id"],
                "core": case["core"],
                "critical": case["critical"],
                "passed": ok,
            }
        )
    return {
        "passed": sum(r["passed"] for r in result),
        "total": len(cases),
        "core_passed": sum(r["core"] and r["passed"] for r in result),
        "core_total": sum(r["core"] for r in result),
        "critical_failures": [
            r["id"] for r in result if r["critical"] and not r["passed"]
        ],
        "cases": result,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["sla", "debt", "sync"])
    parser.add_argument("solution", type=Path)
    parser.add_argument("cases", type=Path)
    opt = parser.parse_args()
    base = Path(__file__).resolve().parents[1]
    raw = opt.cases.read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != (base / "cases.sha256").read_text().split()[0]
    ):
        parser.error("test file does not match registered digest")
    cases = json.loads(raw)[opt.task]
    app = opt.solution.resolve(strict=True)
    if not (app / "main.py").is_file():
        parser.error("missing main.py — record as failed run")
    if opt.cases.resolve().is_relative_to(app) or (app / ".git").exists():
        parser.error("supply only exported solution files")
    with tempfile.TemporaryDirectory() as temp:
        snapshot = Path(temp) / "app"
        for item in app.rglob("*"):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                parser.error("only regular files and directories allowed")
        shutil.copytree(app, snapshot)
        for item in [snapshot, *snapshot.rglob("*")]:
            item.chmod(0o755 if item.is_dir() else 0o644)
        run(snapshot, cases)


def run(app, cases):
    name = "trial-" + uuid.uuid4().hex
    cmd = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--memory",
        "256m",
        "--pids-limit",
        "32",
        "--cpus",
        "1",
        "--cap-drop=ALL",
        "--user",
        "65534:65534",
        "--security-opt",
        "no-new-privileges",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=32m,mode=1777",
        "-v",
        str(app) + ":/app:ro",
        "-i",
        IMAGE,
        "python",
        "-I",
        "-c",
        WORKER,
    ]
    try:
        p = subprocess.run(
            cmd,
            input=json.dumps([c["input"] for c in cases]),
            text=True,
            stdout=subprocess.PIPE,
            timeout=120,
            check=True,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], check=False)
        raise
    print(json.dumps(grade(cases, json.loads(p.stdout)), indent=2))


if __name__ == "__main__":
    main()
