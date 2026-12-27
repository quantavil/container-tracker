"""Requests that look like a browser. No captcha solving.

Maersk alone also needs a bot-check token; see carriers/maersk.py.
"""

from typing import Any, Literal

from curl_cffi import requests

from .model import Unavailable


def fetch(
    method: Literal["GET", "POST"], url: str, *, statuses: tuple[int, ...] = (200, 201), **kwargs: Any
) -> requests.Response:
    response = requests.request(method, url, impersonate="chrome", timeout=30, **kwargs)
    if response.status_code not in statuses:
        raise Unavailable(f"HTTP {response.status_code}")
    return response
