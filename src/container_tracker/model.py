"""Types shared by the carriers, the store and the interfaces."""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Literal

Outcome = Literal["found", "not_found", "unavailable", "manual"]


class Unavailable(Exception):
    """A block, timeout or unreadable reply. Never the same as not found."""


@dataclass(frozen=True)
class Event:
    date: str  # carrier's local date (ISO), with a time only if the carrier gives one
    name: str
    location: str
    vessel: str | None = None
    planned: bool = False

    def __post_init__(self) -> None:
        # A null in a reply must not pass as a move: the store rejects it.
        texts = (self.date, self.name, self.location)
        if not all(isinstance(text, str) for text in texts) or not self.date or not self.name:
            raise ValueError(f"move without a date, name or location: {texts}")


@dataclass
class Result:
    carrier: str
    number: str
    outcome: Outcome
    status: str | None = None
    date: str | None = None
    location: str | None = None
    vessel: str | None = None
    pod: str | None = None
    eta: str | None = None
    seaport: str | None = None
    seaport_eta: str | None = None
    delivered: bool = False
    events: list[Event] = field(default_factory=list)
    reason: str | None = None
    link: str | None = None


def found(carrier: str, number: str, events: list[Event], **extra: Any) -> Result:
    """A found result, its current state taken from the last completed move."""
    done = [event for event in events if not event.planned]
    if not done:
        raise Unavailable("no completed moves in reply")
    last = done[-1]
    vessel = next((event.vessel for event in reversed(done) if event.vessel), None)
    return Result(
        carrier, number, "found", status=last.name, date=last.date, location=last.location,
        events=events, **{"vessel": vessel, **extra},
    )


def reads_reply[**P](parse: Callable[P, Result]) -> Callable[P, Result]:
    """Turn a reply of the wrong shape into Unavailable."""

    @wraps(parse)
    def checked(*args: P.args, **kwargs: P.kwargs) -> Result:
        try:
            return parse(*args, **kwargs)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
            raise Unavailable(f"unexpected reply: {type(error).__name__}: {error}") from error

    return checked
