"""One disposable development container. No project bind mounts."""

import hashlib
import io
import json
import os
import subprocess
import tarfile
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from measure import collect
from relay import relay

PROMPT = "Прочитай TASK.md и выполни задание полностью."
BASE = ["docker", "exec", "-i"]
IMAGE = "ai-spec-tools:dev"


def agent_command(model, effort):
    options = {
        "model_provider": "bench",
        "model_providers.bench.name": "Bench",
        "model_providers.bench.base_url": "http://127.0.0.1:8787/v1",
        "model_providers.bench.wire_api": "responses",
        "model_providers.bench.supports_websockets": False,
        "model_providers.bench.request_max_retries": 0,
        "model_providers.bench.stream_max_retries": 0,
        "check_for_update_on_startup": False,
        "analytics.enabled": False,
        "features.multi_agent": False,
    }
    # Docker provides the filesystem, process, capability, and network boundary.
    cmd = [
        "codex",
        "exec",
        "--ephemeral",
        "--json",
        "--ignore-user-config",
        "--sandbox",
        "danger-full-access",
        "--model",
        model,
        "--web-search",
        "disabled",
        "--effort",
        effort,
    ]
    for key, value in options.items():
        cmd += ["-c", key + "=" + json.dumps(value)]
    return cmd + [PROMPT]


def checked(cmd, **kwargs):
    r = subprocess.run(cmd, capture_output=True, check=False, **kwargs)
    if r.returncode:
        raise RuntimeError(
            f"{cmd[0]} exited {r.returncode}: "
            + (r.stderr or r.stdout)[-700:].decode(errors="replace")
        )
    return r.stdout


def inspect_box(name):
    config = json.loads(checked(["docker", "inspect", name]))[0]
    host = config["HostConfig"]
    mounts = [x for x in config["Mounts"] if x["Type"] != "tmpfs"]
    if not (
        host["NetworkMode"] == "none"
        and host["ReadonlyRootfs"]
        and not host["Privileged"]
        and host["CapDrop"] == ["ALL"]
        and len(mounts) == 1
        and mounts[0]["Destination"] == "/relay"
        and not mounts[0]["RW"]
        and config["Config"]["User"].split(":")[0] not in ("0", "", "root")
    ):
        raise RuntimeError("unexpected container permissions")


@contextmanager
def container(image, method, task, folder):
    name = "bench-" + uuid.uuid4().hex
    uid = os.getuid() or 1000
    gid = os.getgid() or 1000
    with tempfile.TemporaryDirectory(prefix="bench-", dir="/tmp") as tmp:
        if os.getuid() == 0:
            os.chown(tmp, uid, gid)
        cmd = [
            "docker",
            "run",
            "--detach",
            "--pull=never",
            "--network",
            "none",
            "--name",
            name,
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user",
            f"{uid}:{gid}",
            "--memory",
            "1536m",
            "--pids-limit",
            "192",
            "--cpus",
            "2",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=256m,mode=1777",
            "--tmpfs",
            f"/home/bench:rw,exec,nosuid,nodev,size=128m,uid={uid},gid={gid},mode=0700",
            "--tmpfs",
            f"/app:rw,exec,nosuid,nodev,size=64m,uid={uid},gid={gid},mode=0700",
            "-v",
            tmp + ":/relay:ro",
            image,
        ]
        try:
            checked(cmd, timeout=180)
            inspect_box(name)
            data = checked(
                BASE + [name, "/opt/bench/setup.sh", method], input=task, timeout=90
            )
            (folder / "setup.log").write_bytes(data)
            if (
                data.splitlines()[-1].split()[0].decode()
                != hashlib.sha256(task).hexdigest()
            ):
                raise RuntimeError("TASK.md changed during initialization")
            yield name, Path(tmp) / "responses.sock"
        finally:
            subprocess.run(
                ["docker", "rm", "-f", name],
                stdout=subprocess.DEVNULL,
                check=False,
                timeout=90,
            )


def execute(name, sock, folder, opts):
    cmd = BASE + [name] + agent_command(opts.model, opts.effort)
    events = folder / "events.jsonl"
    with relay(
        sock,
        opts.model,
        opts.effort,
        opts.offline,
        opts.timeout,
        opts.max_requests,
        opts.max_tokens,
    ) as broker:
        if os.getuid() == 0:
            os.chown(sock, 1000, 1000)
        with events.open("xb") as out, (folder / "stderr.log").open("xb") as log:
            start = time.monotonic()
            try:
                status = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=log,
                    check=False,
                    timeout=opts.timeout,
                ).returncode
            except subprocess.TimeoutExpired:
                status = 124
            seconds = round(time.monotonic() - start, 3)
    with events.open("rb") as src:
        usage = collect(src)
    if opts.offline:
        if (
            status
            or broker.calls != 2
            or not usage["usage_complete"]
            or broker.total != 220
            or usage["cached_input_tokens"] != 50
            or usage["input_tokens"] != 200
            or usage["output_tokens"] != 20
            or b"transport-ok" not in events.read_bytes()
        ):
            raise RuntimeError(
                f"offline transport check failed: exit={status}, calls={broker.calls}, error={broker.failure}. See {folder}"
            )
        # A transport check is not a measurement.
        return {"status": "offline", "requests": broker.calls}
    if (
        usage["usage_complete"]
        and broker.total != usage["input_tokens"] + usage["output_tokens"]
    ):
        usage["usage_complete"] = False
        for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
            usage[key] = None
    code = "ok"
    if status == 124:
        code = "timeout"
    elif broker.failure == "request, token or time limit":
        code = "limit"
    elif broker.failure:
        code = "gateway_error"
    elif status or not broker.calls:
        code = "cli_error"
    elif not usage["usage_complete"]:
        code = "usage_error"
    return dict(
        status=code,
        wall_seconds=seconds,
        requests=broker.calls,
        api_tokens=broker.total,
        error=broker.failure,
        exit_code=status,
        **usage,
    )


def unpack(blob, output):
    output.mkdir()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:") as archive:
        size = 0
        for n, item in enumerate(archive):
            path = Path(item.name)
            if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
                raise ValueError("unexpected path in output")
            if item.isdir():
                continue
            size += item.size
            if not item.isreg() or size > 32 * 1024**2 or n > 5000:
                raise ValueError("invalid or oversized output")
            dest = output / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(archive.extractfile(item).read())


def snapshot(name, folder, task):
    # No symlinks, submodules, binaries from tool installation, or local Git history.
    cmd = BASE + [
        name,
        "tar",
        "--exclude=.git",
        "--exclude=.agents",
        "--exclude=.specify",
        "--exclude=__pycache__",
        "--exclude=.venv",
        "--exclude=node_modules",
        "-cf",
        "-",
        ".",
    ]
    app = folder / "solution"
    unpack(checked(cmd, timeout=30), app)
    if (app / "TASK.md").read_bytes() != task:
        raise ValueError("agent changed TASK.md")
    return app
