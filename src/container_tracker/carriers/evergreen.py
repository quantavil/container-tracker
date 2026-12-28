"""Evergreen (ShipmentLink): one form POST, HTML reply. It gives only the latest move."""

import re
from datetime import datetime

from selectolax.lexbor import LexborHTMLParser

from ..model import Event, Result, Unavailable
from ..net import fetch
from ..pagetext import visible_text

URL = "https://ct.shipmentlink.com/servlet/TDB1_CargoTracking.do"


def _iso(date: str) -> str:
    return datetime.strptime(date, "%b-%d-%Y").date().isoformat()


def parse(page: str, number: str) -> Result:
    rows = (
        [" ".join(cell.text(separator=" ").split()) for cell in row.css("td")]
        for row in LexborHTMLParser(page).css("tr")
    )
    cells = next((row for row in rows if len(row) >= 8 and row[0] == number), None)
    if cells is None:
        # Checked second, so the wording elsewhere on a result page cannot hide a result.
        if "No information on Container No" in visible_text(page):
            return Result("evergreen", number, "not_found")
        raise Unavailable("tracking table not found in reply")
    date, name, location, vessel = _iso(cells[2]), cells[3], cells[4], cells[5] or None
    eta = re.search(r"Estimated Date of Arrival\s*:\s*<br\s*/?>\s*([A-Z]{3}-\d{2}-\d{4})", page)
    return Result(
        "evergreen", number, "found", status=name, date=date, location=location, vessel=vessel,
        eta=_iso(eta[1]) if eta else None, events=[Event(date, name, location, vessel)],
    )


def lookup(number: str) -> Result:
    form = {"BL": "", "CNTR": number, "bkno": "", "TYPE": "CNTR", "SEL": "s_cntr", "NO": number}
    return parse(fetch("POST", URL, data=form, headers={"Referer": URL}).text, number)
