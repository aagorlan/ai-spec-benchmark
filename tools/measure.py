"""Measure one external runner. It must stream Codex exec --json events to stdout."""

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path


def collect(stream):
    fields = ("input_tokens", "cached_input_tokens", "output_tokens")
    totals = dict.fromkeys(fields, 0)
    turns = 0
    started = 0
    bad = False
    for line in stream:
        try:
            event = json.loads(line)
            if event["type"] == "turn.started":
                started += 1
            if event["type"] == "turn.failed":
                bad = True
            if event["type"] != "turn.completed":
                continue
            u = event["usage"]
            if (
                any(type(u[k]) is not int or u[k] < 0 for k in fields)
                or u["cached_input_tokens"] > u["input_tokens"]
            ):
                raise ValueError()
            for k in fields:
                totals[k] += u[k]
            turns += 1
        except (ValueError, TypeError, KeyError):
            bad = True
    complete = turns > 0 and not bad and started == turns
    if not complete:
        totals = dict.fromkeys(fields, None)
    return dict(turns=turns, usage_complete=complete, **totals)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("model")
    parser.add_argument("effort")
    parser.add_argument("folder", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.command
    if cmd[:1] == ["--"]:
        cmd = cmd[1:]
    if not cmd:
        parser.error("runner required")
    root = Path(__file__).resolve().parents[1]
    with (root / "schedule.csv").open() as f:
        rows = {r["run"]: r for r in csv.DictReader(f)}
    if args.run not in rows:
        parser.error("run id not found")
    row = rows[args.run]
    path = args.folder / args.run
    path.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    with (
        (path / "events.jsonl").open("xb") as out,
        (path / "stderr.log").open("xb") as log,
    ):
        proc = subprocess.run(cmd, check=False, stdout=out, stderr=log)
    wall = time.monotonic() - start
    with (path / "events.jsonl").open("rb") as src:
        usage = collect(src)
    row.update(
        model=args.model,
        effort=args.effort,
        wall_seconds=round(wall, 3),
        exit_code=proc.returncode,
        **usage,
    )
    result = json.dumps(row, indent=2, ensure_ascii=False)
    (path / "measurement.json").write_text(result + "\n", encoding="utf-8")
    print(result)
    if proc.returncode or not usage["usage_complete"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
