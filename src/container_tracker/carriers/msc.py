"""MSC: the JSON lookup its tracking page makes."""

from datetime import datetime
from typing import Any

from ..model import Event, Result, Unavailable, found
from ..net import fetch

URL = "https://www.msc.com/api/feature/tools/TrackingInfo"
PAGE = "https://www.msc.com/en/track-a-shipment"


def _iso(date: str) -> str:
    return datetime.strptime(date, "%d/%m/%Y").date().isoformat()


def parse(reply: Any, number: str) -> Result:
    # MSC's reply for an unknown number has not been seen, so it is never read as not found.
    if not reply.get("IsSuccess"):
        raise Unavailable("MSC reply without success")
    data = reply["Data"]
    today = _iso(data["CurrentDate"])
    matches = [
        (bill, box)
        for bill in data["BillOfLadings"]
        for box in bill["ContainersInfo"]
        if box["ContainerNumber"] == number
    ]
    if not matches:
        raise Unavailable("reply does not list this container")
    bill, box = matches[0]

    events = []
    for move in sorted(box["Events"], key=lambda m: m["Order"]):
        date, name, detail = _iso(move["Date"]), move["Description"], move.get("Detail") or []
        aboard = bool((move.get("Vessel") or {}).get("IMO"))
        events.append(Event(
            date, name, move["Location"], " ".join(detail[:2]) if aboard and detail else None,
            planned=date > today or "Intended" in name or "Estimated" in name,
        ))
    route = bill["GeneralTrackingInfo"]
    pod = route.get("PortOfDischarge")
    eta = box.get("PodEtaDate") or route.get("FinalPodEtaDate")
    port_arrivals = [
        e for e in events
        if pod and e.location == pod
        and any(word in e.name for word in ("Estimated Time of Arrival", "Vessel Arrival", "Discharged"))
    ]
    seaport, seaport_eta = (port_arrivals[-1].location, port_arrivals[-1].date) if port_arrivals else (None, None)
    return found(
        "msc", number, events, pod=pod, eta=_iso(eta) if eta else None,
        seaport=seaport, seaport_eta=seaport_eta,
        delivered=bool(box.get("Delivered")),
    )


def lookup(number: str) -> Result:
    headers = {"Origin": "https://www.msc.com", "Referer": PAGE, "X-Requested-With": "XMLHttpRequest"}
    body = {"trackingNumber": number, "trackingMode": "0"}
    return parse(fetch("POST", URL, json=body, headers=headers).json(), number)
