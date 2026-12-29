"""W8-29: a bookmark from the Guided view or the release story opens the page that has the same thing now."""

import pytest

from test_web_projects import browser

G, S, D = "/guided/p/REFERENCE/R26.10", "/story/p/DEMO/D27.01", "/p/REFERENCE/releases/R26.10"


@pytest.mark.parametrize("old, new", [
    ("/guided", "/"), ("/story", "/"), ("/guided/p/SET_A", "/p/SET_A/releases"), ("/story/p/DEMO", "/p/DEMO/releases"),
    (S, "/p/DEMO/releases/D27.01"), (f"{S}/REQ-901", "/p/DEMO/items/REQ-901?release=D27.01"),
    (G, D), (f"{G}/plan", D), (f"{G}/decisions", f"{D}#decided"), (f"{G}/nothing/here", D),
    (f"{G}/risk/OPEN_S2_DEFECT/DEF-0040", f"{D}/risk/OPEN_S2_DEFECT/DEF-0040"),
    (f"{G}/draft/test/AC-0185", "/draft/test/AC-0185"), (f"{G}/trail/AC-0044", "/p/REFERENCE/items/AC-0044"),
    (f"{G}/changes", "/p/REFERENCE/changes"), (f"{G}/changes/CR-007", "/p/REFERENCE/changes/CR-007"),
    (f"{G}/ask?q=a%26b", "/ask?q=a%26b"), (f"{G}/trust", "/quality"),
    (f"{G}/agent?requirement=REQ-042", "/agent?requirement=REQ-042"),
])
def test_an_old_address_opens_the_page_that_took_its_place(old, new):
    web = browser()
    page = web.get(old, follow_redirects=False)
    assert page.status_code == 307 and page.headers["location"] == new
    assert web.get(old).status_code == 200


@pytest.mark.parametrize("old, new", [("decide/T12", "/review/T12"), ("runs/7", "/draft/runs/7"), ("agent/3", "/agent/3")])
def test_a_draft_or_run_keeps_its_number(old, new):
    assert browser().get(f"{G}/{old}", follow_redirects=False).headers["location"] == new


def test_an_old_address_never_leaves_the_app():
    for path in ("//evil.example/x", "/guided/p/%2F%2Fevil.example", f"{G}/decide/%2F%2Fevil.example", "/story/p/..%2F..%2Fx/y"):
        target = browser().get(f"http://localhost{path}", follow_redirects=False).headers.get("location", "/")
        assert target.startswith("/") and not target.startswith("//"), path


def test_nothing_can_be_posted_to_an_old_address():
    refused = browser().post(f"{G}/decide/T1", data={"action": "approve"}, headers={"origin": "http://localhost"})
    assert refused.status_code == 405
