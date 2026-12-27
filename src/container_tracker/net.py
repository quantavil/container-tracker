"""Requests that look like a browser. No captcha solving, no bot-check tokens."""

from typing import Any, Literal

from curl_cffi import requests

from .model import Unavailable


def fetch(method: Literal["GET", "POST"], url: str, **kwargs: Any) -> requests.Response:
    response = requests.request(method, url, impersonate="chrome", timeout=30, **kwargs)
    if response.status_code not in (200, 201):
        raise Unavailable(f"HTTP {response.status_code}")
    return response
