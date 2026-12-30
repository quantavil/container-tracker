"""Maersk: the JSON lookup its tracking page makes.

The API needs a fresh Akamai-BM-Telemetry token per call. The page mints it with
window.bmak.get_telemetry(), so lookup runs the page's two Akamai scripts in jsdom
through Bun to mint one per call. No browser is launched.

jsdom is not a security boundary: a page script can reach the Bun process. So the helper
runs under bubblewrap with no network, no environment and no view of the home directory.
"""

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser

from ..model import Event, Result, Unavailable, found
from ..net import fetch

URL = "https://www.maersk.com/tracking/{number}"
PAGE = "https://www.maersk.com/tracking/"
API = "https://api.maersk.com/synergy/tracking/"
CONSUMER_KEY = "UtMm6JCDcGTnMGErNGvS2B98kt1Wl25H"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
HELPER = Path(__file__).with_name("maersk_telemetry.mjs")
NODE_MODULES = HELPER.parents[3] / "node_modules"  # made by `bun install` in the checkout
HEADERS = {
    "Accept": "application/json",
    "API-Version": "v2",
    "Consumer-Key": CONSUMER_KEY,
    "Referer": "https://www.maersk.com/",
    "Origin": "https://www.maersk.com",
    "User-Agent": UA,
}


def _obj(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise Unavailable(f"unexpected Maersk {what}")
    return cast(dict[str, Any], value)


def _items(value: Any, what: str) -> list[Any]:
    if not isinstance(value, list):
        raise Unavailable(f"unexpected Maersk {what}")
    return value


def _when(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise Unavailable(f"unexpected Maersk {what}")
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as error:
        raise Unavailable(f"unexpected Maersk {what}") from error
    # The reply carries the port's local clock without a zone; keep it as given.
    return moment.strftime("%Y-%m-%d %H:%M")


def _place(place: dict[str, Any]) -> str:
    terminal = place.get("terminal")
    if isinstance(terminal, str) and terminal:
        return terminal
    return _port(place)


def _port(place: dict[str, Any]) -> str:
    city = place.get("city")
    if not isinstance(city, str) or not city:
        raise Unavailable("unexpected Maersk place")
    country = place.get("country_code")
    return f"{city}, {country}" if isinstance(country, str) and country else city


def _vessel(move: dict[str, Any]) -> str | None:
    name = move.get("vessel_name")
    if not isinstance(name, str) or not name:
        return None
    voyage = move.get("voyage_num")
    return f"{name} {voyage}" if isinstance(voyage, str) and voyage else name


def script_urls(page: str) -> tuple[str, str]:
    """The Akamai sensor and bmak script URLs from the tracking page."""
    srcs = [str(node.attrs.get("src") or "") for node in LexborHTMLParser(page).css("script[src]")]
    akam = next((src for src in srcs if "/akam/" in src), None)
    bmak = next(
        (src for src in srcs if src.startswith("/") and "/tracking/assets/" not in src and "/akam/" not in src),
        None,
    )
    if not akam or not bmak:
        raise Unavailable("Maersk tracking page changed: telemetry scripts not found")
    return urljoin(PAGE, akam), urljoin(PAGE, bmak)


def _sandbox() -> list[str]:
    """The helper's command line. Asks Bun for its real path, as `bun` may be a version manager's shim."""
    if not (NODE_MODULES / "jsdom").is_dir():
        raise Unavailable("Maersk telemetry helper needs `bun install` in the project folder")
    bun = subprocess.run(
        ["bun", "-e", "console.log(process.execPath)"], capture_output=True, text=True, timeout=30, check=True
    ).stdout.strip()
    return [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--ro-bind", bun, "/app/bun", "--ro-bind", str(HELPER), "/app/helper.mjs",
        "--ro-bind", str(NODE_MODULES), "/app/node_modules", "--chdir", "/app",
        "/app/bun", "helper.mjs",
    ]


def _telemetry(page: str, akam: str, bmak: str) -> str:
    payload = json.dumps({"html": page, "akam": akam, "bmak": bmak, "pageUrl": PAGE, "userAgent": UA})
    try:
        done = subprocess.run(
            _sandbox(), input=payload, capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Unavailable(f"Maersk telemetry helper failed: {error}") from error
    token = done.stdout.strip()
    if done.returncode or not token:
        reason = " ".join((done.stderr.strip() or f"bun exit {done.returncode}").split())
        raise Unavailable(f"Maersk telemetry helper failed: {reason[:200]}")
    return token


def parse_not_found(reply: Any, number: str) -> Result:
    data = _obj(reply, "missing reply")
    if data.get("message") != f"No tracking data found for: {number}":
        raise Unavailable("unexpected Maersk missing reply")
    return Result("maersk", number, "not_found")


def parse(reply: Any, number: str) -> Result:
    data = _obj(reply, "reply")
    containers = _items(data.get("containers"), "containers")
    box = next((item for item in containers if isinstance(item, dict) and item.get("container_num") == number), None)
    if box is None:
        raise Unavailable("reply does not list this container")

    events: list[Event] = []
    seaport_arrivals: list[tuple[str, str]] = []
    for raw_location in _items(box.get("locations"), "locations"):
        location = _obj(raw_location, "location")
        place = _place(location)
        for raw_event in _items(location.get("events", []), "events"):
            move = _obj(raw_event, "event")
            name = move.get("activity")
            kind = move.get("event_time_type")
            if not isinstance(name, str) or not name or kind not in ("ACTUAL", "EXPECTED"):
                raise Unavailable("unexpected Maersk event")
            when = _when(move.get("event_time"), "event time")
            if name == "CONTAINER ARRIVAL" and move.get("transport_mode") == "MVS":
                seaport_arrivals.append((when, _port(location)))
            events.append(
                Event(
                    when,
                    name,
                    place,
                    _vessel(move),
                    planned=kind != "ACTUAL",
                )
            )
    events.sort(key=lambda event: event.date)
    seaport_arrivals.sort(key=lambda item: item[0])
    seaport_eta, seaport = seaport_arrivals[-1] if seaport_arrivals else (None, None)
    destination = _obj(box.get("destination", data.get("destination")), "destination")
    raw_eta = box.get("eta_final_delivery")
    eta = _when(raw_eta, "eta") if raw_eta else None
    result = found(
        "maersk", number, events, pod=_port(destination), eta=eta, seaport=seaport, seaport_eta=seaport_eta
    )
    result.delivered = box.get("status") == "COMPLETE" or result.status == "CONTAINER RETURN"
    return result


def lookup(number: str) -> Result:
    page = fetch("GET", PAGE).text
    akam_url, bmak_url = script_urls(page)
    akam = fetch("GET", akam_url).text
    bmak = fetch("GET", bmak_url).text
    headers = {**HEADERS, "Akamai-BM-Telemetry": _telemetry(page, akam, bmak)}
    response = fetch(
        "GET",
        f"{API}{number}?operator=MAEU",
        headers=headers,
        statuses=(200, 404),
    )
    if response.status_code == 404:
        return parse_not_found(response.json(), number)
    return parse(response.json(), number)
