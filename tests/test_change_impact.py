"""W6-01: change impact and stale tests, checked against the reference data."""

from collections import Counter

from conftest import loaded_only

from delivery_assurance.change_impact import impacted_items


def items(change: str, scope: str | None = None) -> dict[str, set[str]]:
    with loaded_only() as conn:
        rows = impacted_items(conn, [change])
    out: dict[str, set[str]] = {}
    for r in rows:
        if scope is None or r["scope"] == scope:
            out.setdefault(r["item_type"], set()).add(r["item_id"])
    return out


def test_every_change_appears():
    # A change is never dropped (D3: PROPOSED ones too).
    with loaded_only() as conn:
        rows = impacted_items(conn)
    assert len({r["change_id"] for r in rows}) == 45


def test_api_change_reaches_the_requirement_chain():
    # CR-011 changes REQ-036 (payments).
    direct = items("CR-011", "DIRECT")
    assert direct["REQUIREMENT"] == {"REQ-036"}
    assert direct["STORY"] == {"US-036"}
    assert direct["AC"] == {"AC-0111", "AC-0112", "AC-0113", "AC-0114"}
    assert direct["TEST"] == {"TC-0051", "TC-0052"}
    assert direct["DEFECT"] == {"DEF-0035"}
    assert len(direct["RUN"]) == 6


def test_api_change_widens_to_the_domain():
    # D6: endpoints and other same-domain tests are POSSIBLE, never DIRECT.
    possible = items("CR-011", "POSSIBLE")
    assert possible["ENDPOINT"] == {"API-003", "API-004"}
    assert "TC-0051" not in possible["TEST"]
    assert len(possible["TEST"]) > 20


def test_security_change_widens_to_endpoints_only():
    possible = items("CR-002", "POSSIBLE")   # SECURITY_CHANGE on REQ-079
    assert set(possible) == {"ENDPOINT"}


def test_nfr_change_does_not_widen():
    assert items("CR-001", "POSSIBLE") == {}


def test_what_if_covers_the_whole_domain():
    # D8: a hypothetical API change on checkout, for G-004.
    with loaded_only() as conn:
        rows = impacted_items(conn, what_if=("API_CHANGE", "checkout"))
    kinds = Counter((r["scope"], r["item_type"]) for r in rows)
    assert kinds[("DIRECT", "REQUIREMENT")] == 20
    assert kinds[("POSSIBLE", "ENDPOINT")] == 2
    assert {r["change_id"] for r in rows} == {"WHAT-IF"}
