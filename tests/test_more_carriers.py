"""Offline tests for COSCO, Yang Ming, PIL, Hapag-Lloyd and CMA CGM. Made-up replies."""

import json
from typing import Any

import pytest

from container_tracker.carriers import cma, cosco, hapag, pil, yangming
from container_tracker.model import Unavailable

COSCO_NUMBER = "CSNU0000000"
YM_NUMBER = "YMLU0000004"
PIL_NUMBER = "PCIU0000000"
HAPAG_NUMBER = "HLBU0000005"
CMA_NUMBER = "CMAU0000005"


def cosco_reply(containers: list[Any], missing: str = "") -> dict[str, Any]:
    return {"code": "200", "data": {"content": {"containers": containers, "notFound": missing}}}


def test_cosco_latest_status_and_not_found() -> None:
    box = {"container": {"containerNumber": COSCO_NUMBER}, "containerCircleStatus": [
        {"containerNumberStatus": "Discharged", "location": "TEST TERMINAL,CITY,,COUNTRY",
         "timeOfIssue": "2026-12-11 03:38"},
    ]}
    result = cosco.parse(cosco_reply([box]), COSCO_NUMBER)
    assert (result.status, result.date) == ("Discharged", "2026-12-11 03:38")
    assert result.location == "TEST TERMINAL, CITY, COUNTRY"
    assert cosco.parse(cosco_reply([], COSCO_NUMBER), COSCO_NUMBER).outcome == "not_found"


def ym_move(seq: int, date: str, name: str, mode: str = "TRUCK", to: str | None = None) -> dict[str, Any]:
    return {"seq": seq, "moveDate": date, "eventDesc": name, "atFacility": "PORT", "toFacility": to,
            "tsMode": mode, "eventClassifie": "Actual"}


def test_yangming_orders_newest_first_reply() -> None:
    reply = {"successCnt": 1, "emptyList": [], "containerList": [{"returnTrackNo": YM_NUMBER, "dcsaStatusInfo": [
        ym_move(1, "2026/12/24 11:00", "Gate in of Empty Equipment by Truck"),
        ym_move(2, "2026/10/24 11:00", "Load onto Vessel", "VESSEL<BR />TEST SHIP<BR />(051E)", "FAR PORT"),
    ]}]}
    result = yangming.parse(reply, YM_NUMBER)
    assert (result.date, result.vessel, result.pod) == ("2026-12-24 11:00", "TEST SHIP 051E", "FAR PORT")
    assert result.seaport is None and result.seaport_eta is None
    assert result.delivered and [e.date for e in result.events] == ["2026-10-24 11:00", "2026-12-24 11:00"]


def test_yangming_seaport_eta_from_vessel_arrival() -> None:
    reply = {"successCnt": 1, "emptyList": [], "containerList": [{"returnTrackNo": YM_NUMBER, "dcsaStatusInfo": [
        {**ym_move(2, "2027/01/10 08:30", "Arrival by Vessel", "VESSEL<BR />TEST SHIP<BR />(051E)"),
         "atFacility": "PORT CITY", "eventClassifie": "Estimated"},
        ym_move(1, "2026/12/10 11:00", "Load onto Vessel", "VESSEL<BR />TEST SHIP<BR />(051E)", "INLAND ICD"),
    ]}]}
    result = yangming.parse(reply, YM_NUMBER)
    assert (result.seaport, result.seaport_eta, result.eta) == ("PORT CITY", "2027-01-10 08:30", "2027-01-10 08:30")


def test_yangming_not_found_needs_its_wording() -> None:
    def reply(message: str) -> dict[str, Any]:
        return {"successCnt": 0, "containerList": [],
                "emptyList": [{"returnTrackNo": YM_NUMBER, "responeMessage": message}]}

    assert yangming.parse(reply("Sorry, we can't identify your input."), YM_NUMBER).outcome == "not_found"
    with pytest.raises(Unavailable):
        yangming.parse(reply("System under maintenance"), YM_NUMBER)


def pil_row(vessel: str, when: str, name: str, place: str) -> str:
    voyage = "V1" if vessel else ""
    return "".join(f"<td>{cell}</td>" for cell in (vessel, voyage, when, name, place)).join(("<tr>", "</tr>"))


def test_pil_skips_undated_and_keeps_estimates_apart() -> None:
    page = (
        '<table><tr class="resultrow"><td class="next-location"><br />XXPOD<br />27-Jan-2027</td></tr></table>'
        f'<table><tbody id="container_info_sub_{PIL_NUMBER}">'
        + pil_row("TEST SHIP", "06-Dec-2026 17:29:00", "Vessel Loading", "ORIGIN")
        + pil_row("TEST SHIP", "* 09-Jan-2027 01:30:00", "Vessel Discharge", "DESTINATION")
        + pil_row("", "Information Not Available", "I/B Empty Container Returned", "DESTINATION")
        + "</tbody></table>"
    )
    result = pil.parse({"success": True, "data": page}, PIL_NUMBER)
    assert (result.status, result.date, result.vessel) == ("Vessel Loading", "2026-12-06 17:29", "TEST SHIP V1")
    assert (result.pod, result.eta, result.delivered) == ("DESTINATION", "2027-01-27", False)
    assert (result.seaport, result.seaport_eta) == ("DESTINATION", "2027-01-09 01:30")
    assert [e.planned for e in result.events] == [False, True]


def test_pil_not_found_needs_its_wording() -> None:
    message = f"No data found for Container Number <b>{PIL_NUMBER}</b>."
    assert pil.parse({"error": True, "data": message}, PIL_NUMBER).outcome == "not_found"
    with pytest.raises(Unavailable):
        pil.parse({"error": True, "data": "Invalid token"}, PIL_NUMBER)


def hapag_move(code: str, day: int, place: str, kind: str = "Actual", voyage: str | None = None) -> dict[str, Any]:
    move = {"eventCode": code, "eventLocation": place, "eventDate": f"2026-12-{day:02}", "eventTime": "10:00",
            "eventTransport": "TEST SHIP" if voyage else "Truck", "eventClassifierCode": kind}
    return move | ({"eventVoyageNo": voyage} if voyage else {})


def hapag_reply(*moves: dict[str, Any]) -> dict[str, Any]:
    return {"groups": [{"containerNumber": HAPAG_NUMBER, "events": list(moves)}]}


def test_hapag_planned_arrival_gives_pod_and_eta() -> None:
    reply = hapag_reply(hapag_move("LOFU", 1, "ORIGIN", voyage="1W"),
                        hapag_move("ARRI", 20, "DESTINATION", "Planned", "1W"))
    result = hapag.parse(200, reply, HAPAG_NUMBER)
    assert (result.status, result.vessel) == ("Loaded", "TEST SHIP 1W")
    assert (result.pod, result.eta, result.delivered) == ("DESTINATION", "2026-12-20 10:00", False)


def test_hapag_discharge_alone_is_not_taken_as_the_destination() -> None:
    reply = hapag_reply(hapag_move("DIFU", 4, "HUB", voyage="1W"))
    assert hapag.parse(200, reply, HAPAG_NUMBER).pod is None
    reply = hapag_reply(hapag_move("DIFU", 4, "PORT", voyage="1W"), hapag_move("GOFU", 8, "PORT"),
                        hapag_move("GIMT", 9, "DEPOT"))
    result = hapag.parse(200, reply, HAPAG_NUMBER)
    assert (result.pod, result.delivered) == ("PORT", True)


def test_hapag_not_found_only_for_its_error_key() -> None:
    assert hapag.parse(422, {"errorKey": "dcsa.container-not-found"}, HAPAG_NUMBER).outcome == "not_found"
    for status, reply in ((401, {}), (500, {"errorKey": "system"}), (200, hapag_reply())):
        with pytest.raises(Unavailable):
            hapag.parse(status, reply, HAPAG_NUMBER)


def cma_move(date: str, name: str, vessel: str = "") -> dict[str, Any]:
    return {"Date": date, "StatusDescription": name, "Location": "CITY", "LocationTerminal": "",
            "Vessel": vessel, "Voyage": "1W" if vessel else ""}


def cma_page(number: str) -> str:
    data = {
        "ContainerReference": number, "LastDischargePort": "PORT (XX)",
        "EstimatedTimeOfArrival": "2027-01-02T09:30:00",
        "PastMoves": [cma_move("2026-12-01T08:00:00", "Loaded on board", "TEST SHIP")],
        "CurrentMoves": [cma_move("2026-12-02T09:00:00", "Vessel Departure", "TEST SHIP")],
        "ProvisionalMoves": [cma_move("2027-01-02T09:30:00", "Planned Vessel Arrival")],
    }
    return f"<html><body><script>options.responseData = '{json.dumps(data)}';</script></body></html>"


def test_cma_reads_the_moves_in_the_script() -> None:
    result = cma.parse(cma_page(CMA_NUMBER), CMA_NUMBER)
    assert (result.status, result.date, result.location) == ("Vessel Departure", "2026-12-02 09:00", "CITY")
    assert (result.vessel, result.pod, result.eta) == ("TEST SHIP 1W", "PORT (XX)", "2027-01-02 09:30")
    assert (result.seaport, result.seaport_eta) == ("CITY", "2027-01-02 09:30")
    assert [e.planned for e in result.events] == [False, False, True]


def test_cma_not_found_only_when_shown() -> None:
    shown = "<html><body><p>Your shipment was not found, please modify your search</p></body></html>"
    assert cma.parse(shown, CMA_NUMBER).outcome == "not_found"
    for page in ("<html><body><script>var m = 'Your shipment was not found';</script></body></html>",
                 "<html><body>DataDome</body></html>", cma_page("CMAU1111111")):
        with pytest.raises(Unavailable):
            cma.parse(page, CMA_NUMBER)


@pytest.mark.parametrize("parse", [cosco.parse, yangming.parse, pil.parse, cma.parse])
def test_odd_reply_is_unavailable(parse: Any) -> None:
    with pytest.raises(Unavailable):
        parse("" if parse is cma.parse else {}, CMA_NUMBER)
