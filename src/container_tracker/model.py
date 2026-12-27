"""Types shared by the carriers, the store and the interfaces."""

from dataclasses import dataclass, field
from typing import Literal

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
    delivered: bool = False
    events: list[Event] = field(default_factory=list)
    reason: str | None = None
    link: str | None = None
