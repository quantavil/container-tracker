"""HMM: load the page for a form token, then submit its form. The reply is HTML.

HMM resets curl_cffi's HTTP/2 stream but answers the system curl, so curl is called here.
Only the "invalid number" reply has been seen; a real reply is kept locally until a parser exists.
"""

import json
import re
import subprocess

from selectolax.lexbor import LexborHTMLParser

from ..model import Result, Unavailable
from ..paths import data_dir

BASE = "https://www.hmm21.com/e-service/general/trackNTrace/"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
COMMON = {
    "Accept-Language": "en-US,en;q=0.9", "sec-ch-ua": '"Chromium";v="146", "Not.A/Brand";v="24"',
    "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Linux"',
}
INVALID = "Container no. is invalid"
# The Akamai cookies (_abck, ak_bmsc, bm_*) are deliberately not sent back.
SESSION_COOKIES = ("WMONID", "JSESSIONID", "X-Oracle-BMC-LBS-Route")


def _curl(url: str, headers: dict[str, str], body: str | None = None) -> tuple[str, str]:
    command = ["curl", "-sS", "--http2", "--compressed", "-m", "30", "-i", "-A", UA]
    for name, value in (COMMON | headers).items():
        command += ["-H", f"{name}: {value}"]
    if body is not None:
        command += ["--data-raw", body]
    done = subprocess.run([*command, url], capture_output=True, check=False)
    head, separator, page = done.stdout.decode(errors="replace").partition("\r\n\r\n")
    if done.returncode or not separator:
        raise Unavailable(f"curl exit {done.returncode}")
    if head.split()[1] != "200":
        raise Unavailable(f"HTTP {head.split()[1]}")
    return head, page


def parse(page: str, number: str) -> Result:
    tree = LexborHTMLParser(page)
    for hidden in tree.css("script, style"):
        hidden.decompose()
    # Only a reply that shows this as its message counts, not one that merely carries the string.
    visible = " ".join(tree.body.text(separator=" ").split()) if tree.body else ""
    if visible.startswith(INVALID):
        return Result("hmm", number, "not_found")
    raise Unavailable("HMM answered, but there is no parser for its reply yet")


def lookup(number: str) -> Result:
    head, page = _curl(BASE + "TrackNTrace.do", {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
    })
    token = re.search(r'name="_csrf" content="([^"]+)"', page)
    if not token:
        raise Unavailable("no form token on page")
    cookies = re.findall(r"(?im)^set-cookie:\s*([^;\r\n]+)", head)
    _, reply = _curl(
        BASE + "selectTrackNTrace.do",
        {
            "Accept": "text/html, */*; q=0.01", "Content-Type": "application/json; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest", "X-CSRF-TOKEN": token[1],
            "Cookie": "; ".join(c for c in cookies if c.split("=")[0] in SESSION_COOKIES),
            "Origin": "https://www.hmm21.com", "Referer": BASE + "TrackNTrace.do",
            "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin",
        },
        json.dumps({"type": "cntr", "listBl": [], "listCntr": [number], "listBkg": [], "listPo": []}),
    )
    try:
        return parse(reply, number)
    except Unavailable as error:
        saved = data_dir() / f"hmm-{number}.html"
        saved.write_text(reply)
        raise Unavailable(f"{error}; reply saved to {saved}") from error
