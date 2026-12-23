"""Orchestrate independent first submissions. Offline by default."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import isolated
from evaluate import IMAGE as EVAL_IMAGE
from prepare import ROOT, git, inputs

FIELDS = [
    "run",
    "task",
    "method",
    "repeat",
    "status",
    "wall_seconds",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "usage_complete",
    "requests",
    "tool_calls",
    "passed",
    "total",
    "core_passed",
    "core_total",
    "critical_failures",
    "artifact_check",
    "python_lines",
    "doc_lines",
    "setup_seconds",
    "check_seconds",
]


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def select(args):
    with (ROOT / "schedule.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    tasks = {(t, m): b for t, m, b in inputs()}
    if len(rows) != 36 or len({r["run"] for r in rows}) != 36:
        raise ValueError("unexpected schedule")
    for number in range(1, 4):
        pairs = [(r["task"], r["method"]) for r in rows if r["repeat"] == str(number)]
        if len(pairs) != len(tasks) or set(pairs) != set(tasks):
            raise ValueError("incomplete block")
    selected = []
    for i, r in enumerate(rows, 1):
        key = (r["task"], r["method"])
        if (
            r["run"] != f"R{i:02}"
            or r["branch"] != "trial/" + "/".join(key)
            or sha(tasks[key]) != r["task_sha256"]
        ):
            raise ValueError("task or schedule modified")
        if args.task not in ("all", r["task"]) or args.repeat not in (
            "all",
            r["repeat"],
        ):
            continue
        if args.method and args.method != r["method"]:
            continue
        selected.append((r, tasks[key]))
    if not selected:
        raise ValueError("empty selection")
    return selected


def artifact_check(app, method):
    def nonempty(path):
        return path.is_file() and bool(path.read_bytes().strip())

    if method == "openspec":
        valid = any(
            all(nonempty(folder / f) for f in ("proposal.md", "tasks.md", "design.md"))
            and any(nonempty(p) for p in folder.glob("specs/*/spec.md"))
            for folder in (app / "openspec/changes").glob("*")
            if folder.is_dir()
        )
    elif method == "speckit":
        valid = any(
            all(nonempty(p / f) for f in ("spec.md", "plan.md", "tasks.md"))
            for p in (app / "specs").glob("*")
            if p.is_dir()
        )
    else:
        return "n/a"
    return "present" if valid else "review"


def check_solution(task, app, cases):
    answer = isolated.checked(
        [sys.executable, str(ROOT / "tools/evaluate.py"), task, str(app), str(cases)],
        timeout=150,
    )
    return json.loads(answer)


def trial(args, row, task, folder, image):
    folder.mkdir()
    metadata = dict(row)
    metadata["status"] = "started"
    write(folder / "result.json", metadata)
    start = time.monotonic()
    try:
        with isolated.container(image, row["method"], task, folder) as (name, sock):
            metadata["setup_seconds"] = round(time.monotonic() - start, 3)
            if getattr(args, "mode", None) == "subscription":
                import subscription

                metrics = subscription.execute(name, folder, args)
            else:
                metrics = isolated.execute(name, sock, folder, args)
            metadata.update(metrics)
            if metrics["status"] in ("timeout", "gateway_error", "cli_error", "limit"):
                return metadata
            app = isolated.snapshot(name, folder, task)
        if args.offline and (app / "main.py").read_text().strip() != "print('{}')":
            raise ValueError("offline transport didn't write the control program")
        manifest = {
            p.relative_to(app).as_posix(): sha(p.read_bytes())
            for p in sorted(app.rglob("*"))
            if p.is_file()
        }
        write(folder / "files.json", manifest)
        metadata["artifact_check"] = (
            "n/a" if args.offline else artifact_check(app, row["method"])
        )
        for k, suffix in (("python_lines", ".py"), ("doc_lines", ".md")):
            metadata[k] = sum(
                len((app / f).read_bytes().splitlines())
                for f in manifest
                if f.endswith(suffix) and f != "TASK.md"
            )
        if "main.py" not in manifest:
            if metadata["status"] != "usage_error":
                metadata["status"] = "no_solution"
                metadata.update(passed=0, total=8)
            return metadata
        check_start = time.monotonic()
        result = check_solution(row["task"], app, args.cases)
        metadata["check_seconds"] = round(time.monotonic() - check_start, 3)
        if args.offline:
            if result["passed"] != 0 or result["total"] != 8:
                raise RuntimeError("negative control was not rejected")
            metadata["status"] = "offline_verified"
        else:
            metadata.update({k: v for k, v in result.items() if k != "cases"})
            if metadata["status"] == "ok":
                if result["passed"] != result["total"]:
                    metadata["status"] = "failed_tests"
                elif metadata["artifact_check"] == "review":
                    metadata["status"] = "review"
        write(folder / "acceptance.json", result)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        metadata["status"] = "infrastructure_error"
        (folder / "error.log").write_text(str(exc), encoding="utf-8")
    finally:
        if metadata["status"] == "started":
            metadata["status"] = "interrupted"
        write(folder / "result.json", metadata)
    return metadata


def report(out, rows):
    with (out / "report.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {**row, "critical_failures": ",".join(row.get("critical_failures", []))}
            )


def positive(n):
    n = int(n)
    if n < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return n


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "smoke", "live", "subscription"])
    parser.add_argument("--task", choices=["sla", "debt", "sync", "all"], default="sla")
    parser.add_argument("--method", choices=["brief", "text", "openspec", "speckit"])
    parser.add_argument("--repeat", choices=["1", "2", "3", "all"], default="1")
    parser.add_argument("--results", type=Path)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--image", default=isolated.IMAGE)
    parser.add_argument("--model")
    parser.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    parser.add_argument("--max-requests", type=positive, default=60)
    parser.add_argument("--max-tokens", type=positive, default=500000)
    parser.add_argument("--timeout", type=positive, default=1200)
    parser.add_argument(
        "--confirm-quota",
        action="store_true",
        help="I checked the included ChatGPT allowance manually",
    )
    args = parser.parse_args()
    args.offline = args.mode in ("plan", "smoke")
    runs = select(args)
    for row, _ in runs:
        print(row["run"], row["branch"], row["task_sha256"][:12], flush=True)
    if args.mode == "plan":
        return 0
    if not args.cases or not args.results:
        parser.error("--cases and --results required")
    if args.results.resolve().is_relative_to(
        ROOT
    ) or args.cases.resolve().is_relative_to(ROOT):
        parser.error("keep results and acceptance data outside the repository")
    if args.offline:
        args.model = "gpt-5.5"
    elif args.mode == "subscription":
        if len(runs) != 1 or not args.model:
            parser.error("subscription requires exactly one trial and --model")
    elif not args.model or not os.environ.get("OPENAI_API_KEY"):
        parser.error("live requires --model and OPENAI_API_KEY on the controller")
    digest = sha(args.cases.read_bytes())
    if digest != (ROOT / "cases.sha256").read_text().split()[0]:
        parser.error("wrong acceptance data")
    image = (
        isolated.checked(
            ["docker", "image", "inspect", args.image, "--format", "{{.Id}}"]
        )
        .decode()
        .strip()
    )
    isolated.checked(["docker", "image", "inspect", EVAL_IMAGE])
    out = args.results.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    settings = {k: v for k, v in vars(args).items() if k not in ("cases", "results")}
    settings.update(
        dev_image=image,
        eval_image=EVAL_IMAGE,
        cases_sha256=digest,
        prompt=isolated.PROMPT,
        order=[r["run"] for r, _ in runs],
        schedule_sha256=sha((ROOT / "schedule.csv").read_bytes()),
    )
    if (ROOT / ".git").exists():
        settings.update(
            commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain"))
        )
    if args.mode == "subscription":
        settings["codex_version"] = (
            isolated.checked(["codex", "--version"]).decode().strip()
        )
    write(out / "series.json", settings)
    rows = []
    for row, task in runs:
        result = trial(args, row, task, out / row["run"], image)
        rows.append(result)
        report(out, rows)
        print(row["run"], result["status"], flush=True)
        if result["status"] in (
            "infrastructure_error",
            "usage_error",
            "gateway_error",
            "cli_error",
        ):
            print(
                "Series stopped. See private logs in", out / row["run"], file=sys.stderr
            )
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
