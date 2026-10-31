from fastapi.testclient import TestClient

from researchmate import __version__
from researchmate.api.main import create_app


def test_health_ok_and_request_id() -> None:
    client = TestClient(create_app())
    r = client.get("/v1/health", headers={"x-request-id": "abc123"})
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": __version__}
    assert r.headers["x-request-id"] == "abc123"


def test_unknown_route_returns_problem_json() -> None:
    r = TestClient(create_app()).get("/v1/nope")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "http_404"
