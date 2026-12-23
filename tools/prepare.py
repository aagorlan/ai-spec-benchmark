"""Generate a small, auditable experiment matrix. No branch history in snapshots."""

import argparse
import csv
import hashlib
import io
import json
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def git(*args, data=None):
    return (
        subprocess.check_output(["git", *args], input=data, cwd=ROOT).decode().strip()
    )


def subject(task, mode):
    names = {
        "sla": "Срок ответа по SLA",
        "debt": "Долги по срокам",
        "sync": "Синхронизация после сбоя",
    }
    modes = {
        "brief": "краткая постановка",
        "text": "подробное описание",
        "openspec": "OpenSpec",
        "speckit": "Spec Kit",
    }
    return f"{names[task]} — {modes[mode]}"


def inputs():
    methods = json.loads(read("tools/methods.json"))
    for task, brief in json.loads(read("tools/briefs.json")).items():
        full = read(f"tasks/{task}.md")
        minimal, _ = full.split("\nУсловия\n")
        basic = {
            "sla": "Смена с 09:00 до 18:00 по будням. В holidays перечислены выходные сверх обычных.",
            "debt": "Погашай долг клиента начиная с самого раннего срока оплаты. Просрочка в календарных днях. Остаток переплаты — аванс.",
            "sync": "При запуске сверяй локальную очередь с серверным снимком remote. limit ограничивает число отправок. При lose_ack теряется ответ на последнюю отправку. При различии текстов одного id сообщи о конфликте.",
        }[task]
        for mode, instruction in methods.items():
            body = minimal + "\n" + basic + "\n" if mode == "brief" else full
            text = (
                brief + "\n\n" + body + "\n## Выполнение\n\n" + instruction + "\n\n"
                "Создай с нуля приложение на Python 3.12, только стандартная библиотека. "
                "Запуск python /app/main.py из пустого рабочего каталога с правом записи. "
                "Один корректный JSON в stdin, один JSON в stdout, UTF-8. "
                "Составь и выполни собственные тесты. Не запрашивай пояснений, запиши допущения в NOTES.md. "
                "Архитектуру выбери сам. Готовое решение оставь в корне проекта.\n"
            )
            yield task, mode, text.encode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["branches", "export", "schedule", "verify"])
    parser.add_argument("out", nargs="?", type=Path)
    opt = parser.parse_args()
    if opt.action == "export":
        if not opt.out:
            parser.error("specify a new directory")
        opt.out.mkdir(parents=True, exist_ok=False)
    rows = []
    for t, m, b in inputs():
        branch = f"trial/{t}/{m}"
        digest = hashlib.sha256(b).hexdigest()
        if opt.action == "branches":
            blob = git("hash-object", "-w", "--stdin", data=b)
            tree = git("mktree", data=f"100644 blob {blob}\tTASK.md\n".encode())
            commit = git("commit-tree", tree, "-m", subject(t, m))
            git("update-ref", "refs/heads/" + branch, commit, "0" * 40)
        elif opt.action == "verify":
            sha = (
                git("rev-parse", "--verify", "--quiet", branch)
                if subprocess.run(
                    ["git", "show-ref", "--verify", "--quiet", "refs/heads/" + branch],
                    check=False,
                    cwd=ROOT,
                ).returncode
                == 0
                else git("rev-parse", "origin/" + branch)
            )
            if (
                git("ls-tree", "--name-only", sha) != "TASK.md"
                or git("rev-list", "--count", sha) != "1"
                or subprocess.check_output(["git", "show", sha + ":TASK.md"], cwd=ROOT)
                != b
            ):
                raise ValueError(branch)
            print("OK", branch)
        elif opt.action == "export":
            dest = opt.out / t / m
            dest.mkdir(parents=True)
            (dest / "TASK.md").write_bytes(b)
        rows.append((t, m, branch, digest))
    if opt.action == "schedule":
        buf = io.StringIO()
        out = csv.writer(buf, lineterminator="\n")
        out.writerow(["run", "repeat", "task", "method", "branch", "task_sha256"])
        rng = random.Random(202701)
        n = 0
        for rep in range(1, 4):
            rng.shuffle(rows)
            for row in rows:
                n += 1
                out.writerow([f"R{n:02}", rep, *row])
        print(buf.getvalue(), end="")


if __name__ == "__main__":
    main()
