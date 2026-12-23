"""One trial, one model, one allowed API operation. The API key stays here."""

import http.client
import json
import os
import socketserver
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler


def external_input(value):
    if isinstance(value, list):
        return any(external_input(item) for item in value)
    if isinstance(value, dict):
        if value.get("type") in ("input_file", "input_image", "item_reference"):
            return True
        return any(external_input(item) for item in value.values())
    return False


def allowed(body, model, effort):
    if (
        not isinstance(body, dict)
        or body.get("model") != model
        or body.get("stream") is not True
    ):
        return False
    if (
        not isinstance(body.get("reasoning"), dict)
        or body["reasoning"].get("effort") != effort
    ):
        return False
    if not isinstance(body.get("input"), list) or not isinstance(
        body.get("tools", []), list
    ):
        return False
    if external_input(body["input"]):
        return False
    for tool in body.get("tools", []):
        if not isinstance(tool, dict) or tool.get("type") not in (
            "function",
            "custom",
            "namespace",
            "local_shell",
            "tool_search",
        ):
            return False
        if tool.get("type") == "tool_search" and tool.get("execution") != "client":
            return False
        if tool.get("type") == "namespace" and (
            not isinstance(tool.get("tools"), list)
            or not all(
                isinstance(t, dict) and t.get("type") in ("function", "custom")
                for t in tool["tools"]
            )
        ):
            return False
    return True


def offline_events(first):
    """Deterministic SSE fixture, no model call or solution."""
    item = {
        "id": "msg_check",
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": "transport-ok", "annotations": []}],
    }
    if first:
        item = {
            "id": "fc_test",
            "type": "function_call",
            "call_id": "call_test",
            "name": "exec_command",
            "arguments": json.dumps(
                {
                    "cmd": """test -s TASK.md && echo "print('{}')" > main.py && echo smoke-written"""
                }
            ),
            "status": "completed",
        }
    usage = {
        "input_tokens": 100,
        "input_tokens_details": {"cached_tokens": 25},
        "output_tokens": 10,
        "output_tokens_details": {"reasoning_tokens": 0},
        "total_tokens": 110,
    }
    steps = [
        {
            "type": "response.created",
            "response": {"id": "resp_check", "status": "in_progress"},
        },
        {
            "type": "response.output_item.added",
            "output_index": 0,
            "item": {**item, "content": [], "status": "in_progress"},
        },
        {
            "type": "response.output_text.delta",
            "output_index": 0,
            "content_index": 0,
            "item_id": item["id"],
            "delta": "transport-ok",
        },
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {
            "type": "response.completed",
            "response": {
                "id": "resp_check",
                "status": "completed",
                "usage": usage,
                "output": [item],
            },
        },
    ]
    if first:
        steps.pop(2)
        steps[1]["item"] = {**item, "arguments": "", "status": "in_progress"}
        for step in (steps[0], steps[-1]):
            step["response"]["id"] = "resp_first"
    for event in steps:
        yield (
            "event: " + event["type"] + "\ndata: " + json.dumps(event) + "\n\n"
        ).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        srv = self.server
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if (
                self.path != "/v1/responses"
                or not 0 < n <= 16 * 1024 * 1024
                or self.headers.get("Transfer-Encoding")
            ):
                return self.send_error(403)
            body = json.loads(self.rfile.read(n))
            if not allowed(body, srv.model, srv.effort):
                srv.failure = "unsupported model, effort or tool"
                return self.send_error(403)
        except (ValueError, TypeError):
            return self.send_error(400)
        with srv.lock:
            if (
                srv.failure
                or time.monotonic() > srv.deadline
                or srv.calls >= srv.limit
                or srv.total >= srv.token_limit
            ):
                srv.failure = srv.failure or "request, token or time limit"
                return self.send_error(429)
            srv.calls += 1
            if srv.offline:
                srv.total += 110
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.writelines(offline_events(srv.calls == 1))
                return
            # Rebuild the request, never forward client credentials, paths or arbitrary headers.
            upstream = http.client.HTTPSConnection("api.openai.com", timeout=180)
            sent = False
            try:
                payload = {
                    k: body[k]
                    for k in (
                        "model",
                        "input",
                        "instructions",
                        "tools",
                        "tool_choice",
                        "parallel_tool_calls",
                        "reasoning",
                        "text",
                        "include",
                        "stream",
                        "prompt_cache_key",
                    )
                    if k in body
                }
                payload["store"] = False
                upstream.request(
                    "POST",
                    "/v1/responses",
                    json.dumps(payload).encode(),
                    {
                        "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
                        "Content-Type": "application/json",
                        "Accept": "text/event-stream",
                    },
                )
                response = upstream.getresponse()
                if response.status != 200:
                    srv.failure = f"upstream HTTP {response.status}"
                    return self.send_error(502)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                sent = True
                completed = False
                for line in response:
                    if line.startswith(b"data:") and b"response.completed" in line:
                        event = json.loads(line[5:])
                        if event.get("type") == "response.completed":
                            u = event["response"]["usage"]
                            srv.total += u["input_tokens"] + u["output_tokens"]
                            completed = True
                    self.wfile.write(line)
                if not completed:
                    srv.failure = "no usage in API response"
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                http.client.HTTPException,
            ):
                srv.failure = "upstream connection or response error"
                if not sent:
                    self.send_error(502)
            finally:
                upstream.close()


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(30)
        return conn, address


@contextmanager
def relay(path, model, effort, offline, timeout, limit, token_limit):
    with Server(str(path), Handler) as srv:
        srv.lock = threading.Lock()
        srv.model, srv.effort, srv.offline = model, effort, offline
        srv.calls, srv.total, srv.limit, srv.token_limit = 0, 0, limit, token_limit
        srv.failure = None
        srv.deadline = time.monotonic() + timeout
        path.chmod(0o600)
        thread = threading.Thread(target=srv.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            thread.join()
            path.unlink(missing_ok=True)
