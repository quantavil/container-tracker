"""Carrier choice, storage and the local server, with no network."""

import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from container_tracker import iso6346
from container_tracker.carriers import CARRIERS
from container_tracker.model import Event, Result, Unavailable
from container_tracker.model import found as found_result
from container_tracker.server import make_server
from container_tracker.store import Store
from container_tracker.tracker import lookup

NUMBER = "EGHU9123457"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "test.db")


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Replace every network lookup; by default each says not found."""
    seen: list[str] = []
    for name, carrier in CARRIERS.items():
        if carrier.lookup:
            def fake(number: str, name: str = name) -> Result:
                seen.append(name)
                return Result(name, number, "not_found")

            monkeypatch.setitem(CARRIERS, name, replace(carrier, lookup=fake))
    yield seen


def answer(monkeypatch: pytest.MonkeyPatch, name: str, result: Result | Exception) -> None:
    def fake(number: str) -> Result:
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setitem(CARRIERS, name, replace(CARRIERS[name], lookup=fake))


def found(status: str, date: str, delivered: bool = False) -> Result:
    return Result("evergreen", NUMBER, "found", status=status, date=date, delivered=delivered,
                  events=[Event(date, status, "PORT")])


def test_check_digit() -> None:
    assert iso6346.is_valid("MSCU5285725") and iso6346.is_valid(NUMBER)
    assert not iso6346.is_valid("MSCU5285726")


def test_invalid_number_is_rejected(store: Store, calls: list[str]) -> None:
    with pytest.raises(ValueError):
        lookup(store, "ABC123")
    assert calls == []


def test_block_is_never_not_found(store: Store, calls: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    answer(monkeypatch, "msc", Unavailable("HTTP 403"))
    assert lookup(store, NUMBER).outcome == "unavailable"


def test_owner_code_is_asked_first(store: Store, calls: list[str]) -> None:
    lookup(store, "ONEU3212864")
    assert calls[0] == "one"


def test_manual_owner_code_asks_nobody(store: Store, calls: list[str]) -> None:
    result = lookup(store, "ZIMU0000000")
    assert result.outcome == "manual" and calls == []


def test_browser_carriers_are_asked_last_unless_hinted(store: Store, calls: list[str]) -> None:
    lookup(store, NUMBER)
    assert calls[-2:] == ["hapag", "cma"]
    calls.clear()
    lookup(store, "CMAU0000005")
    assert calls[0] == "cma" and calls[-1] == "hapag"


def remember(store: Store, carrier: str, *numbers: str) -> None:
    for number in numbers:
        store.save(Result(carrier, number, "found", events=[Event("2026-12-01", "Loaded", "PORT")]))


def test_past_boxes_with_the_same_code_decide_who_is_asked_first(store: Store, calls: list[str]) -> None:
    remember(store, "cma", "TGHU0000008")
    remember(store, "pil", "TGHU0000013", "TGHU0000029")
    lookup(store, "TGHU0000034")
    assert calls[:2] == ["pil", "cma"] and calls[-1] == "hapag"


def test_popularity_alone_does_not_open_the_browser_first(store: Store, calls: list[str]) -> None:
    remember(store, "cma", "CMAU0000005", "CMAU0000010")
    remember(store, "one", "ONEU3212864")
    lookup(store, "TGHU0000034")
    assert calls[0] == "one" and calls[-2:] == ["cma", "hapag"]


def test_history_outranks_an_owner_that_cannot_be_queried(store: Store, calls: list[str]) -> None:
    remember(store, "msc", "ZIMU0000000")
    lookup(store, "ZIMU0000015")
    assert calls[0] == "msc"


def test_history_accumulates_and_failure_keeps_it(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    for move in (found("Gate in", "2026-12-01"), found("Loaded", "2026-12-03")):
        answer(monkeypatch, "evergreen", move)
        lookup(store, NUMBER)
    answer(monkeypatch, "evergreen", Unavailable("timeout"))
    lookup(store, NUMBER, "evergreen")
    saved = store.get(NUMBER)
    assert saved and saved.status == "Loaded"
    assert [e.name for e in saved.events] == ["Gate in", "Loaded"]


def test_delivered_is_not_rechecked(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    answer(monkeypatch, "evergreen", found("Returned", "2026-12-05", delivered=True))
    lookup(store, NUMBER)
    answer(monkeypatch, "evergreen", AssertionError("asked again"))
    assert lookup(store, NUMBER).status == "Returned"


def test_saved_box_does_not_jump_lines_when_its_own_is_down(
    store: Store, calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    answer(monkeypatch, "evergreen", found("Loaded", "2026-12-03"))
    lookup(store, NUMBER)
    answer(monkeypatch, "evergreen", Unavailable("HTTP 403"))
    result = lookup(store, NUMBER)
    assert (result.carrier, result.outcome) == ("evergreen", "unavailable") and calls == []


def test_unasked_carriers_mean_no_overall_not_found(store: Store, calls: list[str]) -> None:
    result = lookup(store, NUMBER)
    assert result.outcome == "manual" and "maersk" in (result.reason or "")


def test_server_refuses_foreign_host(store: Store) -> None:
    server = make_server(store, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/shipments"
    try:
        assert urllib.request.urlopen(url).read() == b"[]"
        with pytest.raises(urllib.error.HTTPError, match="403"):
            urllib.request.urlopen(urllib.request.Request(url, headers={"Host": "evil.example"}))
    finally:
        server.shutdown()
        server.server_close()


def test_move_with_a_null_field_is_unavailable_and_not_saved(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(number: str) -> Result:
        return found_result("evergreen", number, [Event("2026-12-01", "Loaded", None)])  # type: ignore[arg-type]

    monkeypatch.setitem(CARRIERS, "evergreen", replace(CARRIERS["evergreen"], lookup=fake))
    assert lookup(store, NUMBER, "evergreen").outcome == "unavailable"
    assert store.get(NUMBER) is None


def test_empty_search_keeps_the_link_of_an_owner_that_cannot_be_queried(store: Store, calls: list[str]) -> None:
    remember(store, "msc", "ZIMU0000000")
    result = lookup(store, "ZIMU0000015")
    assert result.outcome == "manual" and result.link == CARRIERS["zim"].link


def test_remove_says_whether_it_was_saved(store: Store) -> None:
    remember(store, "msc", "ZIMU0000000")
    assert store.remove("ZIMU0000000")
    assert not store.remove("ZIMU0000000")
