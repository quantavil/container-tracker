"""Requests that look like a browser. No captcha solving.

Maersk also needs a bot-check token; see carriers/maersk.py. Hapag-Lloyd and CMA CGM refuse
these requests and go through browser.py.
"""

from typing import Any, Literal

from curl_cffi import requests

from .model import Unavailable


def fetch(
    method: Literal["GET", "POST"], url: str, *, statuses: tuple[int, ...] = (200, 201),
    session: requests.Session[requests.Response] | None = None, **kwargs: Any,
) -> requests.Response:
    send = session.request if session else requests.request
    response = send(method, url, timeout=30, **{"impersonate": "chrome", **kwargs})
    if response.status_code not in statuses:
        raise Unavailable(f"HTTP {response.status_code}")
    return response
