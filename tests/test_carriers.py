"""Offline tests. The replies are made up, shaped like the real ones."""

import json
from pathlib import Path

import pytest

from container_tracker.carriers import evergreen, hapag, hmm, maersk, msc, one
from container_tracker.model import Unavailable

EVERGREEN = """<table><tr><td class="x">Estimated Date of Arrival : <br/>JAN-29-2027</td></tr></table>
<table><tr><th>Container No.</th></tr><tr><td>EGHU9123457</td><td>40'</td><td>DEC-16-2026</td>
<td>Loaded on vessel</td><td>YANTIAN, CHINA &#x28;CN&#x29;</td><td>TEST SHIP 1W</td><td>2</td><td>10 KGS</td></tr></table>"""

MSC = {"IsSuccess": True, "Data": {"CurrentDate": "27/12/2026", "BillOfLadings": [{
    "GeneralTrackingInfo": {"PortOfDischarge": "POTI, GE", "FinalPodEtaDate": "02/01/2027"},
    "ContainersInfo": [{"ContainerNumber": "MSCU5285725", "Delivered": False, "PodEtaDate": "", "Events": [
        {"Order": 2, "Date": "02/01/2027", "Description": "Estimated Time of Arrival", "Location": "POTI, GE"},
        {"Order": 1, "Date": "20/12/2026", "Description": "Loaded", "Location": "NEW ORLEANS, US",
         "Detail": ["TEST SHIP", "1E"], "Vessel": {"IMO": "1234567"}},
    ]}]}]}}

ONE_BOX = {"containerNo": "ONEU3212864", "pod": {"locationName": "CARTAGENA"}, "vesselVoyage": {"vesselName": "TEST"}}


def one_move(sequence: int, day: int, name: str, trigger: str = "ACTUAL") -> dict[str, object]:
    return {"copSequence": sequence, "eventLocalPortDate": f"2026-12-{day:02}T10:00:00.000Z", "eventName": name,
            "triggerType": trigger, "location": {"locationName": "CARTAGENA"}}


def test_evergreen_found() -> None:
    result = evergreen.parse(EVERGREEN, "EGHU9123457")
    assert (result.status, result.date, result.eta) == ("Loaded on vessel", "2026-12-16", "2027-01-29")
    assert result.location == "YANTIAN, CHINA (CN)"


def test_evergreen_not_found_only_when_it_says_so() -> None:
    assert evergreen.parse("No information on Container No.", "EGHU9123457").outcome == "not_found"
    with pytest.raises(Unavailable):
        evergreen.parse("<html>Access denied</html>", "EGHU9123457")


def test_evergreen_wording_inside_a_script_is_not_not_found() -> None:
    page = "<script>var m = 'No information on Container No';</script><p>System busy</p>"
    with pytest.raises(Unavailable):
        evergreen.parse(page, "EGHU9123457")


def test_msc_keeps_planned_moves_apart() -> None:
    result = msc.parse(MSC, "MSCU5285725")
    assert (result.status, result.date, result.eta) == ("Loaded", "2026-12-20", "2027-01-02")
    assert result.vessel == "TEST SHIP 1E"
    assert (result.seaport, result.seaport_eta) == ("POTI, GE", "2027-01-02")
    assert [e.planned for e in result.events] == [False, True]


@pytest.mark.parametrize("reply", [{"IsSuccess": False}, {}])
def test_msc_odd_reply_is_unavailable(reply: dict[str, object]) -> None:
    with pytest.raises(Unavailable):
        msc.parse(reply, "MSCU5285725")


def test_msc_other_container_is_refused() -> None:
    with pytest.raises(Unavailable):
        msc.parse(MSC, "ONEU3212864")


def test_one_found_and_delivered() -> None:
    moves = {"data": [one_move(2, 22, "Empty Container Returned from Customer"), one_move(1, 16, "Gate Out")]}
    result = one.parse(ONE_BOX, moves, "ONEU3212864")
    assert result.delivered and result.date == "2026-12-22 10:00"


def test_one_empty_search_is_not_found_and_odd_reply_is_not() -> None:
    assert one.find_box({"status": 200, "data": []}, "ONEU3212864") is None
    with pytest.raises(Unavailable):
        one.find_box({"message": "error"}, "ONEU3212864")


def test_hmm() -> None:
    assert hmm.parse("Container no. is invalid.", "HMMU6000008").outcome == "not_found"
    with pytest.raises(Unavailable):
        hmm.parse("<table>something</table>", "HMMU6000008")


def test_hmm_string_inside_a_script_is_not_not_found() -> None:
    page = '<script>alert("Container no. is invalid")</script><table><tr><td>Result</td></tr></table>'
    with pytest.raises(Unavailable):
        hmm.parse(page, "HMMU6000008")


def test_evergreen_result_wins_over_the_not_found_wording() -> None:
    page = EVERGREEN + "<script>var m = 'No information on Container No';</script>"
    assert evergreen.parse(page, "EGHU9123457").outcome == "found"


MAERSK_NUMBER = "MAEU7654320"
MAERSK = {
    "origin": {"city": "YANTIAN", "country_code": "CN"},
    "destination": {"city": "POTI", "country_code": "GE"},
    "containers": [{
        "container_num": MAERSK_NUMBER,
        "destination": {"terminal": "POTI TERMINAL", "city": "POTI", "country_code": "GE"},
        "eta_final_delivery": "2027-01-02T09:30:00.000",
        "status": "IN_PROGRESS",
        "locations": [
            {"terminal": "ORIGIN TERMINAL", "events": [
                {"activity": "LOAD", "event_time": "2026-12-17T10:00:00.000",
                 "event_time_type": "ACTUAL", "vessel_name": "TEST SHIP", "voyage_num": "1W"},
                {"activity": "GATE-IN", "event_time": "2026-12-16T08:00:00.000", "event_time_type": "ACTUAL"},
            ]},
            {"terminal": "POTI TERMINAL", "events": [
                {"activity": "CONTAINER ARRIVAL", "event_time": "2026-12-31T12:00:00.000",
                 "event_time_type": "EXPECTED", "vessel_name": "TEST SHIP", "voyage_num": "1W"},
            ]},
        ],
    }],
}


def test_maersk_found_keeps_planned_moves_apart() -> None:
    result = maersk.parse(MAERSK, MAERSK_NUMBER)
    assert (result.status, result.date, result.location) == ("LOAD", "2026-12-17 10:00", "ORIGIN TERMINAL")
    assert (result.vessel, result.pod, result.eta) == ("TEST SHIP 1W", "POTI, GE", "2027-01-02 09:30")
    assert not result.delivered
    assert [(e.date, e.name, e.vessel) for e in result.events] == [
        ("2026-12-16 08:00", "GATE-IN", None),
        ("2026-12-17 10:00", "LOAD", "TEST SHIP 1W"),
        ("2026-12-31 12:00", "CONTAINER ARRIVAL", "TEST SHIP 1W"),
    ]
    assert [e.planned for e in result.events] == [False, False, True]


def test_maersk_missing_container_is_not_found_only_for_its_404_body() -> None:
    assert maersk.parse_not_found({"message": f"No tracking data found for: {MAERSK_NUMBER}"},
                                  MAERSK_NUMBER).outcome == "not_found"
    with pytest.raises(Unavailable):
        maersk.parse_not_found({"message": "Access denied"}, MAERSK_NUMBER)


def test_maersk_other_container_or_no_completed_moves_is_unavailable() -> None:
    with pytest.raises(Unavailable):
        maersk.parse(MAERSK, "ONEU3212864")
    future = {**MAERSK, "containers": [{
        **MAERSK["containers"][0],
        "locations": [{"terminal": "ORIGIN TERMINAL", "events": [
            {"activity": "LOAD", "event_time": "2026-12-17T10:00:00.000", "event_time_type": "EXPECTED"},
        ]}],
    }]}
    with pytest.raises(Unavailable):
        maersk.parse(future, MAERSK_NUMBER)
    with pytest.raises(Unavailable):
        maersk.parse({"message": "unexpected"}, MAERSK_NUMBER)


def test_maersk_script_urls() -> None:
    page = (
        '<script src="/tracking/assets/app.js"></script>'
        '<script src="https://www.maersk.com/akam/13/abc"></script>'
        '<script src="/random/path"></script>'
    )
    assert maersk.script_urls(page) == ("https://www.maersk.com/akam/13/abc", "https://www.maersk.com/random/path")
    with pytest.raises(Unavailable):
        maersk.script_urls('<script src="/tracking/assets/app.js"></script>')


@pytest.mark.parametrize("change", [{"event_time": "garbage"}, {"event_time_type": "OTHER"}])
def test_maersk_unreadable_event_is_unavailable(change: dict[str, str]) -> None:
    event = {"activity": "LOAD", "event_time": "2026-12-17T10:00:00.000", "event_time_type": "ACTUAL", **change}
    box = {**MAERSK["containers"][0], "locations": [{"terminal": "ORIGIN TERMINAL", "events": [event]}]}
    with pytest.raises(Unavailable):
        maersk.parse({"containers": [box]}, MAERSK_NUMBER)


def test_maersk_helper_returns_a_token_only_when_the_page_makes_one() -> None:
    assert maersk._telemetry("<html></html>", "", "window.bmak = {get_telemetry: () => 'TOKEN'}") == "TOKEN"
    with pytest.raises(Unavailable, match="gave no token"):
        maersk._telemetry("<html></html>", "", "window.bmak = {get_telemetry: () => undefined}")


def test_maersk_page_script_cannot_see_the_home_directory_or_environment() -> None:
    home = json.dumps(str(Path.home()))
    script = """window.bmak = {get_telemetry() {
        const process = window.constructor.constructor("return process")();
        const fs = process.getBuiltinModule("fs");
        return JSON.stringify([fs.existsSync(HOME_PATH), process.env.HOME ?? null]);
    }}""".replace("HOME_PATH", home)
    assert json.loads(maersk._telemetry("<html></html>", "", script)) == [False, None]


def test_maersk_seaport_eta_picks_last_vessel_arrival_before_rail() -> None:
    reply = {
        "destination": {"city": "INLAND ICD", "country_code": "IN"},
        "containers": [{
            "container_num": MAERSK_NUMBER,
            "destination": {"terminal": "ICD", "city": "INLAND ICD", "country_code": "IN"},
            "eta_final_delivery": "2027-01-20T10:00:00.000",
            "status": "IN_PROGRESS",
            "locations": [
                {"city": "HUB PORT", "country_code": "MA", "events": [
                    {"activity": "CONTAINER ARRIVAL", "event_time": "2026-12-10T08:00:00.000",
                     "event_time_type": "ACTUAL", "transport_mode": "MVS", "vessel_name": "SHIP A", "voyage_num": "1E"},
                ]},
                {"terminal": "SEA TERMINAL", "city": "PORT CITY", "country_code": "IN", "events": [
                    {"activity": "CONTAINER ARRIVAL", "event_time": "2027-01-05T16:00:00.000",
                     "event_time_type": "EXPECTED", "transport_mode": "MVS", "vessel_name": "SHIP B", "voyage_num": "2E"},
                    {"activity": "RAIL_DEPARTURE", "event_time": "2027-01-09T12:00:00.000",
                     "event_time_type": "EXPECTED", "transport_mode": "RR"},
                ]},
                {"terminal": "ICD", "city": "INLAND ICD", "country_code": "IN", "events": [
                    {"activity": "RAIL_ARRIVAL_AT_DESTINATION", "event_time": "2027-01-20T10:00:00.000",
                     "event_time_type": "EXPECTED", "transport_mode": "RR"},
                ]},
            ],
        }],
    }
    result = maersk.parse(reply, MAERSK_NUMBER)
    assert (result.seaport, result.seaport_eta) == ("PORT CITY, IN", "2027-01-05 16:00")
    assert (result.pod, result.eta) == ("INLAND ICD, IN", "2027-01-20 10:00")


def test_one_seaport_eta_reads_port_of_discharge_arrival() -> None:
    moves = {"data": [
        one_move(1, 10, "Loaded on Vessel at Port of Loading"),
        {"copSequence": 2, "eventLocalPortDate": "2027-01-06T03:30:00.000Z",
         "eventName": "Vessel Arrival at Port of Discharge", "triggerType": "ESTIMATED",
         "location": {"locationName": "PORT CITY"}},
        {"copSequence": 3, "eventLocalPortDate": "2027-01-12T09:00:00.000Z",
         "eventName": "Inbound Rail Arrival", "triggerType": "ESTIMATED",
         "location": {"locationName": "INLAND ICD"}},
    ]}
    result = one.parse(ONE_BOX, moves, "ONEU3212864")
    assert (result.seaport, result.seaport_eta) == ("PORT CITY", "2027-01-06 03:30")


def test_hapag_seaport_eta_reads_last_vessel_arrival() -> None:
    reply = {"groups": [{"containerNumber": "HLBU1234567", "events": [
        {"eventCode": "ARRI", "eventLocation": "HUB PORT", "eventClassifierCode": "Actual",
         "eventDate": "2026-12-15", "eventTime": "05:57", "eventTransport": "SHIP A", "eventVoyageNo": "1E"},
        {"eventCode": "ARRI", "eventLocation": "PORT CITY", "eventClassifierCode": "Planned",
         "eventDate": "2027-01-12", "eventTime": "00:01", "eventTransport": "SHIP B", "eventVoyageNo": "2E"},
        {"eventCode": "GIFU", "eventLocation": "INLAND ICD", "eventClassifierCode": "Planned",
         "eventDate": "2027-01-17", "eventTime": "00:00", "eventTransport": "Rail"},
    ]}]}
    result = hapag.parse(200, reply, "HLBU1234567")
    assert (result.seaport, result.seaport_eta) == ("PORT CITY", "2027-01-12 00:01")
    assert (result.pod, result.eta) == ("PORT CITY", "2027-01-12 00:01")
