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
