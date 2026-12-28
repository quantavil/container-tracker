"""A private CloakBrowser for the carriers that refuse anything else, driven over CDP.

The protocol runs over a pipe, so no port is opened, and the browser quits if this process
dies. The free tier has one seat shared by both machines, so every lookup closes it.
"""

import contextlib
import json
import os
import select
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

from .model import Unavailable

BINARY = Path.home() / ".local/bin/cloakbrowser-chrome"
FLAGS = (
    "--fingerprint-platform=windows", "--headless=new", "--remote-debugging-pipe",
    "--no-first-run", "--no-default-browser-check",
)
# The protocol pipe is descriptors 3 and 4; the shell moves stdin and stdout there.
REDIRECT = 'exec "$@" 3<&0 4>&1 0</dev/null 1>/dev/null'
TIMEOUT = 45.0

Message = dict[str, Any]

_open = threading.Lock()  # held while a browser is running
_stopping = threading.Event()


def shutdown() -> None:
    """Before exiting with lookup threads running: close any open browser and start no more."""
    _stopping.set()
    if _open.acquire(timeout=20):
        _open.release()


class Browser:
    """One tab in a throwaway profile. Use it as a context manager."""

    _tab: str | None

    def __enter__(self) -> Self:
        _open.acquire()
        try:
            self._start()
        except BaseException:
            _open.release()
            raise
        try:
            target = self._command("Target.createTarget", url="about:blank")["targetId"]
            self._tab = self._command("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            self._command("Page.enable")
            self._command("Network.enable")
        except BaseException:
            self.__exit__()
            raise
        return self

    def _start(self) -> None:
        if _stopping.is_set():
            raise Unavailable("stopping")
        if not BINARY.is_file():
            raise Unavailable(f"CloakBrowser is not installed at {BINARY}")
        self._profile = tempfile.TemporaryDirectory(prefix="tracker-browser-", ignore_cleanup_errors=True)
        self._process = subprocess.Popen(
            ["sh", "-c", REDIRECT, "sh", str(BINARY), *FLAGS, f"--user-data-dir={self._profile.name}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True,  # Ctrl-C reaches this process first, which then closes the browser
        )
        self._buffer = b""
        self._events: list[Message] = []
        self._sent = 0
        self._tab = None
        self._closing = False

    def __exit__(self, *error: object) -> None:
        try:
            self._close()
        finally:
            _open.release()

    def _close(self) -> None:
        self._closing = True
        with contextlib.suppress(Unavailable, OSError):
            self._tab = None
            self._send("Browser.close")
            deadline = time.monotonic() + 10
            while True:  # drain until the browser hangs up, so it is never stuck writing
                self._receive(deadline)
        try:
            self._process.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(self._process.pid, signal.SIGKILL)
            self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            with contextlib.suppress(OSError):
                if pipe:
                    pipe.close()
        self._profile.cleanup()

    def _send(self, method: str, **params: Any) -> int:
        assert self._process.stdin
        self._sent += 1
        message: Message = {"id": self._sent, "method": method, "params": params}
        if self._tab:
            message["sessionId"] = self._tab
        self._process.stdin.write(json.dumps(message).encode() + b"\0")
        self._process.stdin.flush()
        return self._sent

    def _receive(self, deadline: float) -> Message:
        assert self._process.stdout
        pipe = self._process.stdout.fileno()
        while True:
            if _stopping.is_set() and not self._closing:
                raise Unavailable("stopping")
            left = deadline - time.monotonic()
            if left <= 0:  # checked first, so a chatty page cannot outrun the timeout
                raise Unavailable("CloakBrowser timed out")
            if b"\0" in self._buffer:
                break
            if select.select([pipe], [], [], min(left, 0.5))[0]:
                chunk = os.read(pipe, 1 << 16)
                if not chunk:
                    raise Unavailable("CloakBrowser quit; its one seat may be in use")
                self._buffer += chunk
        raw, _, self._buffer = self._buffer.partition(b"\0")
        message: Message = json.loads(raw)
        return message

    def _command(self, method: str, **params: Any) -> Message:
        try:
            sent = self._send(method, **params)
        except OSError as error:
            raise Unavailable("CloakBrowser quit; its one seat may be in use") from error
        deadline = time.monotonic() + TIMEOUT
        while (message := self._receive(deadline)).get("id") != sent:
            if "method" in message:
                self._events.append(message)
        if "error" in message:
            raise Unavailable(f"CloakBrowser {method}: {message['error'].get('message')}")
        result: Message = message.get("result", {})
        return result

    def _event(self, matches: Callable[[str, Message], bool], deadline: float) -> Message:
        seen = 0
        while True:
            while seen < len(self._events):
                event = self._events[seen]
                seen += 1
                if matches(event["method"], event["params"]):
                    params: Message = event["params"]
                    return params
            message = self._receive(deadline)
            if "method" in message:
                self._events.append(message)

    def goto(self, url: str) -> None:
        error = self._command("Page.navigate", url=url).get("errorText")
        if error:
            raise Unavailable(f"page did not load: {error}")

    def reply_to(self, url: str) -> tuple[int, str]:
        """Status and body of the request the page itself makes to this exact URL."""
        deadline = time.monotonic() + TIMEOUT
        reply = self._event(
            lambda method, p: method == "Network.responseReceived" and p["response"]["url"] == url
            and p["type"] in ("XHR", "Fetch"),
            deadline,
        )
        request = reply["requestId"]
        self._event(lambda method, p: method == "Network.loadingFinished" and p["requestId"] == request, deadline)
        return reply["response"]["status"], self._command("Network.getResponseBody", requestId=request)["body"]

    def evaluate(self, expression: str) -> Any:
        return self._command("Runtime.evaluate", expression=expression, returnByValue=True)["result"].get("value")

    def wait_for(self, expression: str) -> Any:
        """Poll the page until the expression is truthy, across navigations."""
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            try:
                if value := self.evaluate(expression):
                    return value
            except Unavailable:
                if _stopping.is_set() or self._process.poll() is not None:
                    raise  # otherwise the page was just navigating
            time.sleep(0.5)
        raise Unavailable(f"page never got ready: {self.evaluate('document.title')!r}")

    def submit(self, selector: str, text: str) -> None:
        """Type into a field and press Enter, as trusted input."""
        self.evaluate(f"document.querySelector({json.dumps(selector)}).focus()")
        self._command("Input.insertText", text=text)
        for kind in ("keyDown", "keyUp"):
            self._command(
                "Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter",
                windowsVirtualKeyCode=13, text="\r" if kind == "keyDown" else "",
            )
