"""W8-01: smoke tests for the reviewer view. Each route renders against the reference data."""

from fastapi.testclient import TestClient

from delivery_assurance.web.app import app

client = TestClient(app)


def test_home_renders():
    response = client.get("/")
    assert response.status_code == 200
    assert "<h1>Releases</h1>" in response.text


def test_design_system_assets_are_served():
    assert client.get("/static/tokens/dist/css/tokens.css").status_code == 200
    assert client.get("/static/wc/src/index.js").status_code == 200
    assert client.get("/static/app/app.css").status_code == 200


def test_home_lists_each_release_with_its_decision():
    text = client.get("/").text
    for release in ("R26.10", "R26.11", "R27.01"):
        assert f'href="/releases/{release}"' in text
    assert "BLOCKED" in text


def test_readiness_links_blocked_reason_to_its_defect():
    # W8-01 done-when: BLOCKED -> the exact defect in two clicks (G-007: DEF-0010 blocks R26.10).
    text = client.get("/releases/R26.10").text
    assert "OPEN_S1_DEFECT" in text
    assert 'href="/items/DEF-0010"' in text


def test_unknown_release_is_404():
    assert client.get("/releases/R99.99").status_code == 404
