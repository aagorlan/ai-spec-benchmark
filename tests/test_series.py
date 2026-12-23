"""Integrity checks for the four-stage series. No archived code is imported."""

import csv
import hashlib
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "checks"))
import changes


def read(path):
    return json.loads((ROOT / path).read_text())


def table(path):
    with (ROOT / path).open() as source:
        return list(csv.DictReader(source))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Series(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = table("results/results.csv")
        cls.tasks = {r["run"]: r for r in table("schedule.csv") if r["repeat"] == "1"}
        cls.archive = read("results/checks.json")
        cls.groups = [
            read("checks/" + p) for p in ("cases.json", "v2.json", "v3.json", "v4.json")
        ]

    def test_submissions(self):
        manifest = (ROOT / "results/solutions.sha256").read_text().splitlines()
        expected = {file: h for h, file in (line.split("  ", 1) for line in manifest)}
        found = {
            p.relative_to(ROOT).as_posix(): digest(p)
            for p in (ROOT / "solutions").glob("R*/v*/**/*")
            if p.is_file() and "__pycache__" not in p.parts
        }
        self.assertEqual(expected, found)
        keys = {f"{run}/v{stage}" for run in self.tasks for stage in range(1, 5)}
        self.assertEqual(keys, self.archive.keys())
        self.assertEqual(len(keys), len(self.rows))
        self.assertEqual(keys, {r["run"] + "/v" + r["stage"] for r in self.rows})

    def test_cases(self):
        self.assertEqual(
            digest(ROOT / "checks/cases.json"),
            (ROOT / "cases.sha256").read_text().split()[0],
        )
        for task in ("sla", "debt", "sync"):
            self.assertEqual([len(g[task]) for g in self.groups], [8, 12, 16, 16])
            cases = [c for g in self.groups for c in g[task]]
            self.assertEqual(len({c["id"] for c in cases}), 52)
            for c in cases:
                self.assertEqual(len(c["input"]), len(c["expected"]))
                self.assertTrue(c["input"])

    def test_results(self):
        for r in self.rows:
            run, stage, task = r["run"], int(r["stage"]), r["task"]
            with self.subTest(run=run, stage=stage):
                key = f"{run}/v{stage}"
                app = ROOT / "solutions" / key
                scheduled = self.tasks[run]
                for k in ("task", "method"):
                    self.assertEqual(r[k], scheduled[k])
                self.assertEqual(digest(app / "TASK.md"), scheduled["task_sha256"])
                for n, name in enumerate(("CHANGE.md", "NEXT.md", "FOUR.md"), 2):
                    if n <= stage:
                        change = ROOT / f"tasks/stage{n}/{task}.md"
                        self.assertIn(
                            change.read_bytes().strip(), (app / name).read_bytes()
                        )
                sizes = Counter()
                for p in app.rglob("*"):
                    rel = str(p.relative_to(app))
                    if rel in (
                        "TASK.md",
                        "CHANGE.md",
                        "NEXT.md",
                        "FOUR.md",
                    ) or p.suffix not in (".md", ".py"):
                        continue
                    kind = (
                        "doc"
                        if p.suffix == ".md"
                        else "test"
                        if "test" in rel
                        else "app"
                    )
                    sizes[kind] += len(p.read_bytes().splitlines())
                for kind in ("doc", "test", "app"):
                    self.assertEqual(int(r[kind + "_lines"]), sizes[kind])
                self.assertEqual(
                    int(r["file_tokens"]),
                    sum(int(r[k + "_tokens"]) for k in ("doc", "test", "app")),
                )
                rec = self.archive[key]
                ids = {c["id"] for g in self.groups[:stage] for c in g[task]}
                self.assertTrue(set(rec["failed"]) <= ids)
                self.assertEqual(int(r["total"]), len(ids))
                self.assertEqual(int(r["passed"]), len(ids) - len(rec["failed"]))
                self.assertEqual(int(r["tests"]), rec["tests"])
                self.assertEqual(int(r["detected"]), len(rec["detected"]))
                self.assertEqual(
                    r["internal_detected"],
                    str(len(rec["internal"])) if "internal" in rec else "",
                )

    def test_mutation_inputs(self):
        for r in self.rows:
            stage, task, run = int(r["stage"]), r["task"], r["run"]
            key = f"{run}/v{stage}"
            app = ROOT / "solutions" / key
            for field in ("detected", "internal"):
                if field not in self.archive[key]:
                    continue
                with self.subTest(key=key, field=field):
                    if stage == 1:
                        patches, probes, expected = changes.first(app, run, task)
                    else:
                        build = {
                            2: changes.stage2,
                            3: changes.stage3,
                            4: changes.stage4,
                        }[stage]
                        patches, probes, expected = build(
                            app,
                            run,
                            task,
                            self.groups[stage - 1][task],
                            field == "internal",
                        )
                    self.assertEqual(len(patches), 6)
                    self.assertEqual(probes.keys(), patches.keys())
                    self.assertEqual(expected.keys(), patches.keys())
                    self.assertTrue(set(self.archive[key][field]) <= patches.keys())
                    for files in patches.values():
                        self.assertTrue(files)
                        for name, text in files.items():
                            self.assertNotEqual(text, (app / name).read_text())
                            compile(text, name, "exec")

    def test_trace_references(self):
        traces = read("results/shared-lines.json")
        self.assertEqual(self.tasks.keys(), traces.keys())
        for run, trace in traces.items():
            shared = trace["lines"]
            self.assertEqual(len(shared), trace["both"])
            self.assertLessEqual(len(shared), min(trace["old"], trace["new"]))
            for filename, line, _fn in shared:
                source = ROOT / "solutions" / run / "v4" / filename
                self.assertIn(line, range(1, len(source.read_bytes().splitlines()) + 1))
