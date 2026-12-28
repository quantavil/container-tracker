"""Picks the carrier, asks it, and saves the answer. One lookup at a time."""

import threading

from . import iso6346
from .carriers import CARRIERS
from .model import Result
from .store import Store

_one_at_a_time = threading.Lock()


def _ask(name: str, number: str) -> Result:
    carrier = CARRIERS[name]
    link = carrier.link.format(number=number)
    if carrier.lookup is None:
        return Result(name, number, "manual", reason=carrier.reason, link=link)
    try:
        result = carrier.lookup(number)
    except Exception as error:  # noqa: BLE001 - a block, timeout or odd reply is never not_found
        result = Result(name, number, "unavailable", reason=f"{type(error).__name__}: {error}"[:200])
    result.link = link
    return result


def _order(owner: str | None, saved: str | None, found: dict[str, tuple[int, int]]) -> list[str]:
    """Likeliest first: the saved line, then what points to this owner code, then the most used."""

    def rank(name: str) -> tuple[bool, bool, int, bool, int]:
        same_code, total = found.get(name, (0, 0))
        evidence = same_code + (name == owner)
        # A browser is slow and has one seat, so being popular alone does not move it up.
        return (name != saved, CARRIERS[name].browser and not evidence, -evidence, name != owner, -total)

    return sorted((name for name, c in CARRIERS.items() if c.lookup), key=rank)


def _search(number: str, saved: Result | None, found: dict[str, tuple[int, int]]) -> Result:
    """Ask carriers from the likeliest down until one has the box."""
    owner = next((name for name, c in CARRIERS.items() if number[:4] in c.prefixes), None)
    # An owner we cannot query gets its link, unless this code has turned up at a line we can.
    if not saved and owner and CARRIERS[owner].lookup is None and not any(same for same, _ in found.values()):
        return _ask(owner, number)
    names = _order(owner, saved.carrier if saved else None, found)
    missed: list[str] = []
    failed: list[str] = []
    for name in names:
        result = _ask(name, number)
        # A saved box must not jump to another line just because its own did not answer.
        own_line_down = saved and name == saved.carrier and result.outcome == "unavailable"
        if result.outcome == "found" or own_line_down:
            return result
        (failed if result.outcome == "unavailable" else missed).append(name)
    others = ", ".join(name for name in CARRIERS if name not in names)
    link = CARRIERS[owner].link.format(number=number) if owner and CARRIERS[owner].lookup is None else None
    if failed:
        reason = f"could not check: {', '.join(failed)}; also not checked: {others}"
        return Result("auto", number, "unavailable", reason=reason, link=link)
    # Not "not_found": some carriers were never asked.
    reason = f"not at {', '.join(missed)}; check by hand: {others}"
    return Result("auto", number, "manual", reason=reason, link=link)


def lookup(store: Store, number: str, carrier: str | None = None) -> Result:
    number = iso6346.normalize(number)
    if not iso6346.is_valid(number):
        raise ValueError(f"{number} is not a valid container number (check the digits)")
    if carrier and carrier not in CARRIERS:
        raise ValueError(f"unknown carrier {carrier}")
    with _one_at_a_time:
        saved = store.get(number)
        if saved and saved.delivered and carrier in (None, saved.carrier):
            saved.reason = "delivered, so not checked again (remove it to start over)"
            return saved
        result = _ask(carrier, number) if carrier else _search(number, saved, store.found_by_carrier(number[:4]))
        store.save(result)
        if result.outcome == "found":
            result.events = store.history(number, result.carrier)
        return result
