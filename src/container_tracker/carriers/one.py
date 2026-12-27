"""ONE: its page's JSON service, a search then the container's moves"""

import time
import uuid
from typing import Any

from ..model import Event, Result, Unavailable
from ..net import fetch

API = "https://ecomm.one-line.com/api/v2/edh/containers/track-and-trace/"


def find_box(reply: Any, number: str) -> Any:
    """The searched container, or None when ONE says it holds none."""
    if reply.get("status") != 200 or not isinstance(reply.get("data"), list):
        raise Unavailable("unexpected ONE search reply")
    for box in reply["data"]:
        if box["containerNo"] == number:
            return box
    if reply["data"]:
        raise Unavailable("reply is for another container")
    return None


def parse(box: Any, reply: Any, number: str) -> Result:
    moves = reply.get("data")
    if not isinstance(moves, list):
        raise Unavailable("unexpected ONE events reply")
    events = [
        # ONE labels the port's local clock as UTC, so the Z is dropped.
        Event(
            move["eventLocalPortDate"][:16].replace("T", " "), move["eventName"], move["location"]["locationName"],
            planned=move["triggerType"] != "ACTUAL",
        )
        for move in sorted(moves, key=lambda m: m["copSequence"])
        if move.get("eventLocalPortDate")
    ]
    done = [e for e in events if not e.planned]
    if not done:
        raise Unavailable("no completed moves in reply")
    last = done[-1]
    return Result(
        "one", number, "found", status=last.name, date=last.date, location=last.location,
        vessel=(box.get("vesselVoyage") or {}).get("vesselName"), pod=box["pod"]["locationName"],
        delivered=last.name.startswith("Empty Container Returned from Customer"), events=events,
    )


def lookup(number: str) -> Result:
    headers = {
        "Accept": "application/json", "Origin": "https://ecomm.one-line.com",
        "Referer": "https://ecomm.one-line.com/", "x-correlation-id": str(uuid.uuid4()),
    }
    body = {
        "page": 1, "page_length": 20, "timestamp": str(int(time.time() * 1000)),
        "filters": {"search_text": number, "search_type": "CNTR_NO"},
    }
    box = find_box(fetch("POST", API + "search", json=body, headers=headers).json(), number)
    if box is None:
        return Result("one", number, "not_found")
    time.sleep(2)
    params = {"booking_no": box["bookingNo"], "container_no": number}
    return parse(box, fetch("GET", API + "cop-events", params=params, headers=headers).json(), number)
