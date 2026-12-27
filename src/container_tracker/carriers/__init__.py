"""Carrier registry. Only carriers with a lookup are ever contacted; the rest get a link."""

from collections.abc import Callable
from dataclasses import dataclass

from ..model import Result
from . import evergreen, hmm, msc, one


@dataclass(frozen=True)
class Carrier:
    label: str
    link: str
    prefixes: tuple[str, ...]  # owner codes: a hint only, leased boxes sail with any line
    lookup: Callable[[str], Result] | None = None
    reason: str = ""  # why it is not queried


CARRIERS = {
    "evergreen": Carrier("Evergreen", evergreen.URL, ("EGHU", "EGSU", "EISU", "EMCU", "EITU"), evergreen.lookup),
    "msc": Carrier("MSC", msc.PAGE, ("MSCU", "MSDU", "MSMU", "MSNU"), msc.lookup),
    "hmm": Carrier("HMM", hmm.BASE + "TrackNTrace.do", ("HMMU", "HDMU"), hmm.lookup),
    "one": Carrier("ONE", "https://ecomm.one-line.com/one-ecom/manage-shipment/cargo-tracking", ("ONEU",), one.lookup),
    "maersk": Carrier(
        "Maersk", "https://www.maersk.com/tracking/{number}", ("MAEU", "MSKU", "MRKU"),
        reason="Akamai needs a real browser",
    ),
    "hapag": Carrier(
        "Hapag-Lloyd", "https://www.hapag-lloyd.com/solutions/tracking/#/{number}", ("HLXU", "HLCU", "HLBU"),
        reason="Cloudflare challenge",
    ),
    "cma": Carrier(
        "CMA CGM", "https://www.cma-cgm.com/ebusiness/tracking/search", ("CMAU",), reason="DataDome captcha",
    ),
}
