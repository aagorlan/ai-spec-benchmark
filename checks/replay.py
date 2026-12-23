"""Replay archived submissions, without calling a model."""

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import changes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
import evaluate


def read(p):
    return json.loads(p.read_text())


def docker(run, stage, mode, payload):
    name = "replay-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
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
            "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
        ]
        for n in range(1 if mode == "acceptance" else stage, stage + 1):
            source = ROOT / "solutions" / run / f"v{n}"
            dest = Path(tmp) / source.name
            for p in [source, *source.rglob("*")]:
                if p.is_symlink() or not (p.is_dir() or p.is_file()):
                    raise ValueError(p)
            shutil.copytree(source, dest, ignore=shutil.ignore_patterns("__pycache__"))
            for p in [dest, *dest.rglob("*")]:
                p.chmod(0o755 if p.is_dir() else 0o644)
            mount = "/app" if stage == n else f"/v{n}"
            cmd += ["-v", f"{dest}:{mount}:ro"]
        cmd += [
            "-i",
            evaluate.IMAGE,
            "python",
            "-I",
            "-c",
            (HERE / "worker.py").read_text(),
        ]
        try:
            p = subprocess.run(
                cmd,
                input=json.dumps([mode, payload]),
                text=True,
                stdout=subprocess.PIPE,
                timeout=1800,
                check=True,
            )
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], check=False)
            raise
        return json.loads(p.stdout)


def check(run, stage, task, mode):
    versions = [
        read(HERE / name)[task]
        for name in ["cases.json", "v2.json", "v3.json", "v4.json"][:stage]
    ]
    if mode == "acceptance":
        cases = [c for group in versions for c in group]
        payload = [
            [n, c["input"], c.get("legacy", 0)]
            for n, group in enumerate(versions, 1)
            for c in group
        ]
        scores = evaluate.grade(cases, docker(run, stage, mode, payload))
        return {"failed": [c["id"] for c in scores["cases"] if not c["passed"]]}
    internal = mode == "internal"
    app = ROOT / "solutions" / run / f"v{stage}"
    if stage == 1:
        edits, probes, expected = changes.first(app, run, task)
    else:
        build = {2: changes.stage2, 3: changes.stage3, 4: changes.stage4}[stage]
        edits, probes, expected = build(app, run, task, versions[-1], internal)
    if len(edits) != 6 or edits.keys() != probes.keys():
        raise ValueError("incomplete mutation set")
    results = docker(run, stage, mode, [stage, edits, probes, internal])
    tests, failed, original = results.pop("base")
    if failed or results.keys() != edits.keys():
        raise ValueError("invalid test suite")
    for key, (_, _, answers) in results.items():
        before = original[key]
        after = answers[key]
        if (
            before == after
            or before != expected[key][0]
            or (stage == 1 and after != expected[key][1])
        ):
            raise ValueError(("invalid probe", key, before, after))
    return {
        "tests": tests,
        "internal" if internal else "detected": [k for k, v in results.items() if v[1]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", choices=[f"R{i:02}" for i in range(1, 13)])
    parser.add_argument("--stage", type=int, choices=range(1, 5))
    parser.add_argument(
        "--mode", choices=["all", "acceptance", "mutations", "internal"], default="all"
    )
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    saved = read(ROOT / "results/checks.json")
    jobs = []
    with (ROOT / "schedule.csv").open() as f:
        for row in csv.DictReader(f):
            run = row["run"]
            if row["repeat"] != "1" or args.run and args.run != run:
                continue
            for stage in range(1, 5):
                if args.stage and args.stage != stage:
                    continue
                for mode in ["acceptance", "mutations", "internal"]:
                    if args.mode not in ["all", mode]:
                        continue
                    if mode == "internal" and (stage != 3 or row["task"] == "sync"):
                        continue
                    jobs.append((run, stage, row["task"], mode))
    if not jobs:
        parser.error("no matching checks")

    def execute(job):
        run, stage, _task, mode = job
        key = f"{run}/v{stage}"
        try:
            actual = check(*job)
            expected = {k: saved[key][k] for k in actual}
            ok = expected == actual
            print(
                key,
                mode,
                "OK" if ok else f"DIFF expected {expected}",
                actual,
                flush=True,
            )
            return ok
        except (
            ValueError,
            KeyError,
            OSError,
            subprocess.SubprocessError,
            AssertionError,
        ) as error:
            print(key, mode, "ERROR", str(error)[:350], flush=True)
            return False

    with ThreadPoolExecutor(args.jobs) as pool:
        passed = sum(pool.map(execute, jobs))
    print(f"{passed}/{len(jobs)} matched")
    return int(passed != len(jobs))


if __name__ == "__main__":
    sys.exit(main())
