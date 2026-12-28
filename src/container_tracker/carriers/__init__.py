"""Carrier registry. Only carriers with a lookup are ever contacted; the rest get a link."""

from collections.abc import Callable
from dataclasses import dataclass

from ..model import Result
from . import cma, cosco, evergreen, hapag, hmm, maersk, msc, one, pil, yangming


@dataclass(frozen=True)
class Carrier:
    label: str
    link: str
    prefixes: tuple[str, ...]  # owner codes: a hint only, leased boxes sail with any line
    lookup: Callable[[str], Result] | None = None
    reason: str = ""  # why it is not queried
    browser: bool = False  # needs CloakBrowser, so it is asked after the others


CARRIERS = {
    "evergreen": Carrier("Evergreen", evergreen.URL, ("EGHU", "EGSU", "EISU", "EMCU", "EITU"), evergreen.lookup),
    "msc": Carrier("MSC", msc.PAGE, ("MSCU", "MSDU", "MSMU", "MSNU"), msc.lookup),
    "hmm": Carrier("HMM", hmm.BASE + "TrackNTrace.do", ("HMMU", "HDMU"), hmm.lookup),
    "one": Carrier("ONE", "https://ecomm.one-line.com/one-ecom/manage-shipment/cargo-tracking", ("ONEU",), one.lookup),
    "maersk": Carrier("Maersk", maersk.URL, ("MAEU", "MSKU", "MRKU"), maersk.lookup),
    "cosco": Carrier("COSCO", cosco.URL, ("CBHU", "CCLU", "CSNU"), cosco.lookup),
    "yangming": Carrier("Yang Ming", yangming.URL, ("YMLU", "YMMU"), yangming.lookup),
    "pil": Carrier("PIL", pil.URL, ("PCIU",), pil.lookup),
    "hapag": Carrier("Hapag-Lloyd", hapag.URL, ("HLBU", "HLCU", "HLXU"), hapag.lookup, browser=True),
    "cma": Carrier("CMA CGM", cma.URL, ("CMAU",), cma.lookup, browser=True),
    "zim": Carrier(
        "ZIM", "https://www.zim.com/tools/track-a-shipment", ("ZCSU", "ZIMU"), reason="asks for a human check",
    ),
    "oocl": Carrier(
        "OOCL", "https://www.oocl.com/eng/ourservices/eservices/cargotracking/Pages/cargotracking.aspx",
        ("OOCU", "OOLU"), reason="asks for a human check",
    ),
    "wanhai": Carrier(
        "Wan Hai", "https://www.wanhai.com/views/cargoTrack/CargoTrack.xhtml", ("WHLU", "WHSU"),
        reason="asks for a human check",
    ),
}
