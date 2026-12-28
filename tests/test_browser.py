"""The browser lane against a stand-in that speaks the same pipe protocol. No real browser."""

import threading
from pathlib import Path

import pytest

from container_tracker import browser
from container_tracker.model import Unavailable

STAND_IN = """#!/usr/bin/env python3
import json, os, pathlib, sys
log = pathlib.Path(__file__).with_name("log")
buffer = b""
while chunk := os.read(3, 4096):
    buffer += chunk
    while b"\\0" in buffer:
        raw, buffer = buffer.split(b"\\0", 1)
        message = json.loads(raw)
        with log.open("a") as out:
            out.write(message["method"] + "\\n")
        if message["method"] == "Page.navigate" and message["params"]["url"] == "http://die/":
            sys.exit()
        reply = {"id": message["id"], "result": {"targetId": "t", "sessionId": "s"}}
        os.write(4, json.dumps(reply).encode() + b"\\0")
        if message["method"] == "Browser.close":
            sys.exit()
"""


@pytest.fixture
def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    binary = tmp_path / "browser"
    binary.write_text(STAND_IN)
    binary.chmod(0o755)
    monkeypatch.setattr(browser, "BINARY", binary)
    return tmp_path / "log"


def test_browser_is_closed_even_when_the_lookup_fails(stand_in: Path) -> None:
    with pytest.raises(RuntimeError), browser.Browser():
        raise RuntimeError("lookup failed")
    assert stand_in.read_text().splitlines()[-1] == "Browser.close"


def test_browser_that_quits_is_unavailable(stand_in: Path) -> None:
    with pytest.raises(Unavailable, match="quit"), browser.Browser() as tab:
        tab.goto("http://die/")


def test_shutdown_makes_another_thread_close_its_browser(
    stand_in: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser, "_stopping", threading.Event())
    running = threading.Event()
    errors: list[str] = []

    def lookup() -> None:
        try:
            with browser.Browser() as tab:
                running.set()
                tab.reply_to("http://never/")  # the stand-in sends nothing, so this blocks
        except Unavailable as error:
            errors.append(str(error))

    thread = threading.Thread(target=lookup, daemon=True)
    thread.start()
    assert running.wait(10)
    browser.shutdown()
    assert stand_in.read_text().splitlines()[-1] == "Browser.close"
    thread.join(5)
    assert errors == ["stopping"]
    with pytest.raises(Unavailable, match="stopping"), browser.Browser():
        pass


def test_missing_browser_is_unavailable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(browser, "BINARY", tmp_path / "none")
    with pytest.raises(Unavailable, match="not installed"), browser.Browser():
        pass
