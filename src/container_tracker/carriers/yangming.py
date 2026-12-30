"""Yang Ming: the JSON service of its tracking page, using the DCSA-worded move list."""

from datetime import datetime
from typing import Any

from ..model import Event, Result, Unavailable, found, reads_reply
from ..net import fetch

URL = "https://www.yangming.com/en/ebusiness/cargo_tracking"
API = "https://www.yangming.com/api/CargoTracking/GetTracking"
UNKNOWN = "we can't identify your input"


def _vessel(mode: str | None) -> str | None:
    """'VESSEL<BR />NAME<BR />(001E)' is a vessel and voyage; 'TRUCK' is neither."""
    parts = (mode or "").split("<BR />")[1:]
    return " ".join(part.strip("() ") for part in parts) or None


@reads_reply
def parse(reply: Any, number: str) -> Result:
    box = next((b for b in reply["containerList"] if b["returnTrackNo"] == number), None)
    if box is None:
        unknown = any(e["returnTrackNo"] == number and UNKNOWN in e["responeMessage"] for e in reply["emptyList"])
        if unknown and reply["successCnt"] == 0:
            return Result("yangming", number, "not_found")
        raise Unavailable("reply does not list this container")

    events: list[Event] = []
    pod = None
    # The reply lists the newest move first.
    for move in sorted(box["dcsaStatusInfo"], key=lambda m: m["seq"], reverse=True):
        vessel = _vessel(move["tsMode"])
        planned = move["eventClassifie"] != "Actual"
        date = datetime.strptime(move["moveDate"], "%Y/%m/%d %H:%M").strftime("%Y-%m-%d %H:%M")
        events.append(Event(date, move["eventDesc"], move["atFacility"], vessel, planned))
        if vessel and (move["toFacility"] or "").strip():
            pod = move["toFacility"].replace("<BR />", " ").strip()
    arrivals = [e for e in events if e.name.startswith("Arrival by Vessel")]
    planned_arrivals = [e.date for e in arrivals if e.planned]
    seaport, seaport_eta = (arrivals[-1].location, arrivals[-1].date) if arrivals else (None, None)
    done = [e for e in events if not e.planned]
    return found(
        "yangming", number, events, pod=pod, eta=planned_arrivals[-1] if planned_arrivals else None,
        seaport=seaport, seaport_eta=seaport_eta,
        delivered=bool(done) and done[-1].name.startswith("Gate in of Empty Equipment"),
    )


def lookup(number: str) -> Result:
    params = {"paramTrackNo": number, "paramTrackPosition": "SEARCH", "paramRefNo": ""}
    return parse(fetch("GET", API, params=params).json(), number)
