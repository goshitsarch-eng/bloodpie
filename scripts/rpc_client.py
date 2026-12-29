#!/usr/bin/env python3
"""A small reference client for `bloodpie --mode rpc`.

Run one prompt and print the reply as it arrives:

    python3 scripts/rpc_client.py "Explain this repository"
    python3 scripts/rpc_client.py --bloodpie ./bloodpie --arg=--offline --arg=--no-session "hello"

Or use `RpcClient` from another program. The protocol is one JSON object per
line: commands go to the agent's standard input, and responses (`type`
"response", matched by `id`) and events come back on its standard output.
Only the Python standard library is used.
"""

import argparse
import json
import subprocess
import sys


class RpcError(Exception):
    """The agent answered a command with `success: false`."""


class RpcClient:
    def __init__(self, bloodpie="bloodpie", args=(), on_event=None, on_dialog=None, cwd=None, env=None):
        self.command = [bloodpie, "--mode", "rpc", *args]
        self.on_event = on_event or (lambda event: None)
        # Called with an `extension_ui_request` that expects an answer; returns
        # the members of the answer, e.g. {"value": "Allow"} or {"confirmed": True},
        # or None to leave the dialog unanswered until its time limit passes.
        self.on_dialog = on_dialog or (lambda request: {"cancelled": True})
        self.cwd = cwd
        self.env = env
        self.process = None
        self.next_id = 0
        # Every event received so far, oldest first.
        self.events = []

    def start(self):
        self.process = subprocess.Popen(
            self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
            cwd=self.cwd, env=self.env,
        )

    def stop(self, timeout=30):
        """Close the agent's input, which ends the session, and wait for it.

        Returns the agent's exit code."""
        if self.process is None:
            return None
        if not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            code = self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            code = self.process.wait()
        self.process.stdout.close()
        self.process = None
        return code

    def _write(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def _read(self):
        line = self.process.stdout.readline()
        if not line:
            raise EOFError("the agent closed its output")
        return json.loads(line)

    def _handle(self, message):
        """Keep an event and pass it on; answer a dialog an extension opened."""
        if message.get("type") == "extension_ui_request" and message.get("method") in ("select", "confirm", "input", "editor"):
            answer = self.on_dialog(message)
            if answer is not None:
                self._write({"type": "extension_ui_response", "id": message["id"], **answer})
        self.events.append(message)
        self.on_event(message)

    def send(self, command, **members):
        """Send a command and return the `data` of its response."""
        self.next_id += 1
        request_id = f"c{self.next_id}"
        self._write({"type": command, "id": request_id, **members})
        while True:
            message = self._read()
            if message.get("type") == "response" and message.get("id") == request_id:
                if not message.get("success"):
                    raise RpcError(message.get("error", "command failed"))
                return message.get("data")
            self._handle(message)

    def wait_for(self, event_type):
        """Read events until one of the given type arrives, and return it."""
        while True:
            message = self._read()
            self._handle(message)
            if message.get("type") == event_type:
                return message

    def prompt_and_wait(self, text, **members):
        """Send a prompt and wait until the agent has no work left.

        A prompt that an extension command handled starts no run."""
        data = self.send("prompt", message=text, **members) or {}
        if data.get("disposition") == "handled":
            return None
        return self.wait_for("agent_settled")


def main():
    parser = argparse.ArgumentParser(description="Run one prompt through bloodpie --mode rpc.")
    parser.add_argument("--bloodpie", default="bloodpie", help="path of the bloodpie program")
    parser.add_argument("--arg", action="append", default=[], help="an argument for bloodpie, e.g. --arg=--no-session")
    parser.add_argument("prompt", nargs="*", help="the prompt to send")
    options = parser.parse_args()
    prompt = " ".join(options.prompt) or "Explain this repository in one paragraph."

    def show(event):
        if event.get("type") == "message_update":
            change = event.get("assistantMessageEvent", {})
            if change.get("type") == "text_delta":
                sys.stdout.write(change.get("delta", ""))
                sys.stdout.flush()
        elif event.get("type") == "tool_execution_start":
            sys.stderr.write(f"\n[tool: {event.get('toolName')}]\n")

    client = RpcClient(options.bloodpie, options.arg, on_event=show)
    client.start()
    try:
        client.prompt_and_wait(prompt)
        sys.stdout.write("\n")
    finally:
        client.stop()


if __name__ == "__main__":
    main()
