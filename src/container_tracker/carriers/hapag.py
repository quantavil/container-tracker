"""Hapag-Lloyd: the event feed its tracking page reads, watched from CloakBrowser.

Cloudflare refuses the page and the feed to anything else. Its Turnstile check passes by
itself in CloakBrowser; nothing is solved or forged here.
"""

import json
from typing import Any

from ..browser import Browser
from ..model import Event, Result, Unavailable, found, reads_reply

URL = "https://www.hapag-lloyd.com/solutions/tracking/#/{number}"
API = "https://tracking.api.hlag.cloud/api/tracking/v3/events?reference="
NAMES = {
    "GOMT": "Gate out empty", "GIFU": "Gate in full", "LOFU": "Loaded", "DEPA": "Vessel departure",
    "ARRI": "Vessel arrival", "DIFU": "Discharged", "GOFU": "Gate out full", "GIMT": "Gate in empty",
}


@reads_reply
def parse(status: int, reply: Any, number: str) -> Result:
    if status == 422 and reply.get("errorKey") == "dcsa.container-not-found":
        return Result("hapag", number, "not_found")
    if status != 200:
        raise Unavailable(f"HTTP {status}")
    moves = [m for group in reply["groups"] if group["containerNumber"] == number for m in group["events"]]
    moves.sort(key=lambda m: (m["eventDate"], m["eventTime"]))

    events: list[Event] = []
    pod = eta = seaport = seaport_eta = discharged = None
    for move in moves:
        code, place = move["eventCode"], move["eventLocation"]
        kind = move["eventClassifierCode"]
        if kind not in ("Actual", "Planned"):
            raise Unavailable(f"unknown event kind {kind}")
        date = move["eventDate"] + " " + move["eventTime"]
        transport, voyage = move.get("eventTransport"), move.get("eventVoyageNo")  # trucks have no voyage
        vessel = f"{transport} {voyage}" if transport and voyage else None
        events.append(Event(date, NAMES.get(code, code), place, vessel, planned=kind == "Planned"))
        # The destination is only named when the reply shows it: a planned arrival, or a gate-out.
        if code == "ARRI" and vessel:
            seaport, seaport_eta = place, date
        if kind == "Planned" and code == "ARRI":
            pod, eta = place, date
        elif kind == "Actual" and code == "DIFU":
            discharged = place
        elif kind == "Actual" and code == "GOFU":
            pod = discharged or pod
    done = [e for e in events if not e.planned]
    return found(
        "hapag", number, events, pod=pod, eta=eta, seaport=seaport, seaport_eta=seaport_eta,
        delivered=bool(done) and done[-1].name == NAMES["GIMT"],
    )


def lookup(number: str) -> Result:
    with Browser() as browser:
        browser.goto(URL.format(number=number))
        status, body = browser.reply_to(API + number)
    return parse(status, json.loads(body) if body else {}, number)
