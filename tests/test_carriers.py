"""Offline tests. The replies are made up, shaped like the real ones."""

import pytest

from container_tracker.carriers import evergreen, hmm, msc, one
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


def test_msc_keeps_planned_moves_apart() -> None:
    result = msc.parse(MSC, "MSCU5285725")
    assert (result.status, result.date, result.eta) == ("Loaded", "2026-12-20", "2027-01-02")
    assert result.vessel == "TEST SHIP 1E"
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
