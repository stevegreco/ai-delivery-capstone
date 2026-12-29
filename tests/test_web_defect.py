"""W8-29 and W8-30: what a person can do on a defect's own page. Everything rolls back. No LLM calls."""

from delivery_assurance import risk_acceptance
from test_web_release import ME, R, accept, conn, plain  # noqa: F401  (fixture)
from test_web_reviews import client  # noqa: F401  (fixture)
from test_web_reviews import conn as database  # noqa: F401  (fixture)

# ruff: noqa: F811
AT = "/p/REFERENCE/items"


def test_the_risk_of_a_defect_can_be_accepted_on_its_page(client, conn):
    before = client.get(f"{AT}/DEF-0040").text
    assert "Accept the risk for R26.10" in before and "Blocks R26.10" in before
    done = accept(client, "OPEN_S2_DEFECT", "DEF-0040", **{"from": "item"})
    assert done.status_code == 303 and done.headers["location"].startswith(f"{AT}/DEF-0040?release=R26.10")
    page = client.get(done.headers["location"]).text
    assert "DEF-0040 no longer blocks R26.10. Recorded under Dana Lee’s name." in plain(page)
    assert "Accept the risk for R26.10" not in page and "Withdraw the accepted risk for R26.10" in page
    assert ("OPEN_S2_DEFECT", "DEF-0040") in risk_acceptance.current(conn, "R26.10", "REFERENCE")


def test_a_critical_defect_cannot_be_accepted_there(client, conn):
    page = client.get(f"{AT}/DEF-0010").text
    assert "Nobody can accept a critical defect" in page and "Accept the risk for" not in page
