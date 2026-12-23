"""One Codex ChatGPT turn. Only the container executes model commands."""

import json
import os
import re
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager

from isolated import BASE, PROMPT

TOOL = {
    "type": "function",
    "name": "project_shell",
    "description": "Run a shell command inside the isolated project at /app. Read TASK.md here. Files persist across calls, shell state does not. Use heredocs to write files.",
    "inputSchema": {
        "type": "object",
        "properties": {"cmd": {"type": "string"}},
        "required": ["cmd"],
        "additionalProperties": False,
    },
}


def remaining(raw):
    return {
        k: {
            "remaining_percent": 100 - v["usedPercent"],
            "minutes": v["windowDurationMins"],
            "reset": v.get("resetsAt"),
        }
        for k in ("primary", "secondary")
        if (v := raw.get(k)) and v.get("usedPercent") is not None
    }


def message(error):
    return re.sub(
        r"https?://\S+|[\w.-]{24,}",
        "[redacted]",
        error.get("message", "unknown").split("body=")[0][:200],
    )


class Client:
    def __init__(self, process):
        self.p = process
        self.counter = 0

    def send(self, data):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", **data}) + "\n")
        self.p.stdin.flush()

    def read(self):
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("Codex App Server stopped")
        return json.loads(line)

    def call(self, method, params):
        self.counter += 1
        self.send({"method": method, "params": params, "id": self.counter})
        while True:
            event = self.read()
            if "method" in event:
                if "id" in event:
                    raise RuntimeError("unexpected tool request")
                continue
            if event.get("id") == self.counter:
                if "error" in event:
                    raise RuntimeError(method + ": " + message(event["error"]))
                return event["result"]

    def quota(self):
        try:
            return remaining(self.call("account/rateLimits/read", {})["rateLimits"])
        except RuntimeError as err:
            if "401" in str(err) or "403" in str(err):
                raise RuntimeError(
                    "ChatGPT authorization failed during quota check"
                ) from err
            print(err, flush=True)
            return {}

    def prepare(self, model, effort):
        self.call(
            "initialize",
            {
                "clientInfo": {"name": "sla_bench", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized", "params": {}})
        account = (
            self.call("account/read", {"refreshToken": False}).get("account") or {}
        )
        if account.get("type") != "chatgpt":
            raise RuntimeError("Sign in with ChatGPT in Codex")
        settings = self.call("config/read", {})["config"]
        if (
            settings.get("mcp_servers")
            or settings.get("openai_api_key")
            or settings.get("model_provider") not in (None, "openai")
        ):
            raise RuntimeError("Use a clean Codex profile")
        result = self.call(
            "thread/start",
            {
                "model": model,
                "modelProvider": "openai",
                "allowProviderModelFallback": False,
                "ephemeral": True,
                "approvalPolicy": "never",
                "sandbox": "read-only",
                "environments": [],
                "selectedCapabilityRoots": [],
                "dynamicTools": [TOOL],
                "config": {
                    "model_reasoning_effort": effort,
                    "web_search": "disabled",
                    "project_doc_max_bytes": 0,
                },
                "developerInstructions": "Use only project_shell for all filesystem operations, commands and tests. The project is in /app inside the container.",
            },
        )
        if (
            result["model"] != model
            or result["modelProvider"] != "openai"
            or result["instructionSources"]
            or result["sandbox"]["type"] != "readOnly"
        ):
            raise RuntimeError("Unexpected thread configuration")
        return result["thread"]["id"]


@contextmanager
def client():
    with tempfile.TemporaryDirectory(prefix="bench-client-") as tmp:
        cfg = {
            "analytics.enabled": False,
            "features.apps": False,
            "features.plugins": False,
            "features.shell_tool": False,
            "features.multi_agent": False,
            "features.skip_host_skill_discovery": True,
            "web_search": "disabled",
            "forced_login_method": "chatgpt",
            "sqlite_home": tmp,
            "log_dir": tmp,
            "model_provider": "openai",
            "model_request_max_retries": 0,
            "model_stream_max_retries": 0,
        }
        cmd = ["codex", "app-server", "--listen", "stdio://"]
        for k, v in cfg.items():
            cmd += ["-c", k + "=" + json.dumps(v)]
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                ("OPENAI_", "CODEX_API_", "CODEX_ACCESS_", "GH_", "GITHUB_")
            )
        }
        with subprocess.Popen(
            cmd,
            cwd=tmp,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        ) as p:
            try:
                yield Client(p)
            finally:
                p.terminate()
                try:
                    p.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    p.kill()


def command(name, params):
    if params.get("tool") != "project_shell" or params.get("namespace"):
        raise RuntimeError("Unexpected tool")
    script = params["arguments"].get("cmd")
    if not isinstance(script, str) or len(script) > 100000 or "\0" in script:
        raise RuntimeError("Invalid command")
    proc = subprocess.run(
        BASE + [name, "/bin/sh", "-c", script],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
        check=False,
    )
    text = f"exit={proc.returncode}\n" + proc.stdout[:24000].decode(errors="replace")
    return {
        "success": proc.returncode == 0,
        "contentItems": [{"type": "inputText", "text": text}],
    }


def turn(c, tid, name, opts, log):
    usage = {}
    calls = 0
    start = time.monotonic()
    run = c.call(
        "turn/start",
        {
            "threadId": tid,
            "environments": [],
            "effort": opts.effort,
            "input": [{"type": "text", "text": PROMPT, "text_elements": []}],
        },
    )
    turn_id = run["turn"]["id"]
    latest = {}
    while True:
        event = c.read()
        kind = event.get("method")
        p = event.get("params", {})
        if kind == "account/rateLimits/updated":
            latest.update(remaining(p["rateLimits"]))
        if p.get("threadId") != tid:
            if "id" in event:
                raise RuntimeError("foreign request")
            continue
        if kind == "item/tool/call" and p["turnId"] == turn_id:
            calls += 1
            if calls > opts.max_requests:
                raise RuntimeError("tool limit")
            answer = command(name, p)
            log.write(
                json.dumps(
                    {
                        "tool": p["tool"],
                        "cmd": p["arguments"]["cmd"],
                        "ok": answer["success"],
                    }
                )
                + "\n"
            )
            log.flush()
            c.send({"id": event["id"], "result": answer})
        elif "id" in event:
            raise RuntimeError("Unexpected client request")
        elif kind == "thread/tokenUsage/updated" and p.get("turnId") == turn_id:
            usage = p["tokenUsage"]["total"]
            if usage["totalTokens"] >= opts.max_tokens:
                raise RuntimeError("token limit")
        elif kind == "turn/completed" and p["turn"]["id"] == turn_id:
            status = p["turn"]["status"]
            if status != "completed":
                raise RuntimeError(
                    "turn " + status + ": " + message(p["turn"].get("error") or {})
                )
            break
    if not calls:
        raise RuntimeError("no container commands")
    complete = (
        usage.get("inputTokens", 0) > 0
        and usage.get("outputTokens", 0) > 0
        and usage.get("cachedInputTokens") is not None
    )
    return {
        "status": "ok" if complete else "usage_error",
        "wall_seconds": round(time.monotonic() - start, 3),
        "tool_calls": calls,
        "usage_complete": complete,
        "input_tokens": usage.get("inputTokens"),
        "cached_input_tokens": usage.get("cachedInputTokens"),
        "output_tokens": usage.get("outputTokens"),
        "quota_last_event": latest,
    }


def execute(name, folder, opts):
    def expire(*_):
        raise TimeoutError("subscription time limit")

    prev = signal.signal(signal.SIGALRM, expire)
    signal.alarm(opts.timeout)
    try:
        with client() as c, (folder / "events.jsonl").open("x") as log:
            tid = c.prepare(opts.model, opts.effort)
            before = c.quota()
            if before and min(x["remaining_percent"] for x in before.values()) < 10:
                raise RuntimeError("insufficient quota")
            if not before and not opts.confirm_quota:
                raise RuntimeError("check included quota manually")
            print("Starting one ChatGPT turn", flush=True)
            data = turn(c, tid, name, opts, log)
            signal.alarm(15)
            try:
                after = c.quota()
            except (TimeoutError, RuntimeError, OSError):
                after = {}
            data.update(quota_before=before, quota_after=after)
            return data
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, prev)
