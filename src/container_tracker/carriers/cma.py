"""CMA CGM: its search form, submitted in CloakBrowser. DataDome refuses anything else.

The result page carries the moves as JSON inside a script. It also echoes the visitor's IP
address, so a captured page is never kept.
"""

import json
import re
from typing import Any

from selectolax.lexbor import LexborHTMLParser

from ..browser import Browser
from ..model import Event, Result, Unavailable, found, reads_reply

URL = "https://www.cma-cgm.com/ebusiness/tracking/search"
FIELD = "#Reference"
CAPTCHA = 'iframe[title="DataDome CAPTCHA"]'
UNKNOWN = "Your shipment was not found"
DATA = re.compile(r"responseData\s*=\s*'(?=\{)")


def _date(value: str) -> str:
    return value[:16].replace("T", " ")


def _text(page: str) -> str:
    """What a reader would see, without scripts and templates."""
    tree = LexborHTMLParser(page)
    for hidden in tree.css("script, style, template"):
        hidden.decompose()
    return tree.body.text(separator=" ") if tree.body else ""


@reads_reply
def parse(page: str, number: str) -> Result:
    match = DATA.search(page)
    if not match:
        if UNKNOWN in _text(page):
            return Result("cma", number, "not_found")
        raise Unavailable("CMA CGM reply holds neither moves nor a not-found message")
    data: Any = json.JSONDecoder().raw_decode(page, match.end())[0]
    if data["ContainerReference"] != number:
        raise Unavailable("reply is for another container")

    events: list[Event] = []
    for group, planned in (("PastMoves", False), ("CurrentMoves", False), ("ProvisionalMoves", True)):
        for move in data[group] or []:
            vessel = " ".join(part for part in (move["Vessel"], move["Voyage"]) if part) or None
            place = move["LocationTerminal"] or move["Location"]
            events.append(Event(_date(move["Date"]), move["StatusDescription"], place, vessel, planned))
    eta = data["EstimatedTimeOfArrival"]
    done = [e for e in events if not e.planned]
    return found(
        "cma", number, events, pod=data["LastDischargePort"] or None,
        eta=_date(eta) if eta and not eta.startswith("0001") else None,
        delivered=bool(done) and done[-1].name.startswith("Gate in empty"),
    )


def lookup(number: str) -> Result:
    with Browser() as browser:
        browser.goto(URL)
        browser.wait_for(f"Boolean(document.querySelector('{FIELD}, {CAPTCHA}'))")
        if browser.evaluate(f"Boolean(document.querySelector('{CAPTCHA}'))"):
            raise Unavailable("CMA CGM showed a captcha; try again later")
        browser.submit(FIELD, number)
        page = browser.wait_for(
            f"(document.body && document.body.innerText.includes('{UNKNOWN}')"
            f" || document.documentElement.innerHTML.includes('\"ContainerReference\":\"{number}\"'))"
            " && document.documentElement.outerHTML"
        )
    return parse(page, number)
