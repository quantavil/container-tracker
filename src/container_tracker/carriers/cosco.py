"""COSCO: the public JSON behind its tracking page. It gives only the latest status."""

from typing import Any

from ..model import Event, Result, found, reads_reply
from ..net import fetch

URL = "https://elines.coscoshipping.com/ebusiness/cargoTracking?trackingType=CONTAINER&number={number}"
API = "https://elines.coscoshipping.com/ebtracking/public/containers/"


@reads_reply
def parse(reply: Any, number: str) -> Result:
    content = reply["data"]["content"]
    if content["notFound"] == number and not content["containers"]:
        return Result("cosco", number, "not_found")
    box = next((b for b in content["containers"] if b["container"]["containerNumber"] == number), None)
    events = [
        Event(
            move["timeOfIssue"], move["containerNumberStatus"],
            ", ".join(part.strip() for part in move["location"].split(",") if part.strip()),
        )
        for move in sorted(box["containerCircleStatus"] if box else [], key=lambda m: m["timeOfIssue"])
    ]
    return found("cosco", number, events)


def lookup(number: str) -> Result:
    # COSCO leaves curl_cffi's Chrome profile hanging; it answers the Firefox one.
    reply = fetch("GET", API + number, headers={"language": "en_US"}, impersonate="firefox")
    return parse(reply.json(), number)
