"""PIL: load its page, take a one-use token, then fetch the result tables as HTML in JSON."""

import time
from datetime import datetime
from typing import Any

from curl_cffi import requests
from selectolax.lexbor import LexborHTMLParser

from ..model import Event, Result, Unavailable, found, reads_reply
from ..net import fetch

SITE = "https://www.pilship.com/"
URL = SITE + "digital-solutions/?tab=customer&id=track-trace&label=containerTandT&module=TrackContStatus&refNo={number}"
API = SITE + "wp-content/themes/hello-theme-child-master/pil-api/"
UNKNOWN = "No data found for Container Number"
UNDATED = "Information Not Available"
RETURNED = "I/B Empty Container Returned"


@reads_reply
def parse(reply: Any, number: str) -> Result:
    if reply.get("error") and str(reply.get("data")).startswith(UNKNOWN) and number in reply["data"]:
        return Result("pil", number, "not_found")
    if reply.get("success") is not True:
        raise Unavailable("unexpected PIL reply")
    tree = LexborHTMLParser(reply["data"])

    events: list[Event] = []
    pod = seaport = seaport_eta = None
    for row in tree.css(f"#container_info_sub_{number} tr"):
        vessel, voyage, when, name, place = (cell.text(strip=True) for cell in row.css("td"))
        if name == "Vessel Discharge":
            pod = place  # the last one is the final port
        if when == UNDATED:
            continue
        # A leading * marks an estimate.
        date = datetime.strptime(when.lstrip("* "), "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%d %H:%M")
        if name == "Vessel Discharge":
            seaport, seaport_eta = place, date
        events.append(
            Event(date, name, place, f"{vessel} {voyage}".strip() or None, planned=when.startswith("*"))
        )

    # The route table's last "next location" is the final arrival.
    legs = tree.css("tr.resultrow td.next-location")
    lines = legs[-1].text(separator="\n", strip=True).split("\n") if legs else []
    eta = datetime.strptime(lines[-1], "%d-%b-%Y").strftime("%Y-%m-%d") if len(lines) == 2 else None
    done = [e for e in events if not e.planned]
    return found(
        "pil", number, events, pod=pod, eta=eta, seaport=seaport, seaport_eta=seaport_eta,
        delivered=bool(done) and done[-1].name == RETURNED,
    )


def lookup(number: str) -> Result:
    page = URL.format(number=number)
    with requests.Session() as session:
        fetch("GET", page, session=session)
        stamp = {"timestamp": str(int(time.time() * 1000))}
        token = fetch("GET", API + "common/get-n.php", params=stamp, session=session).json()["n"]
        reply = fetch(
            "GET", API + "trackntrace-containertnt.php", session=session,
            params={"module": "TrackContStatus", "refNo": number, "n": token},
            headers={"x-requested-with": "XMLHttpRequest", "Referer": page},
        )
    return parse(reply.json(), number)
