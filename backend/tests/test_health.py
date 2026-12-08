from fastapi.testclient import TestClient

from app.main import create_app


def test_health_is_up_and_prefixed() -> None:
    client = TestClient(create_app())
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Request-ID"]


def test_no_unprefixed_routes() -> None:
    app = create_app()
    paths = [getattr(r, "path", "") for r in app.routes]
    assert all(p.startswith("/api/v1") for p in paths), paths
    assert TestClient(app).get("/health").status_code == 404


def test_unknown_route_uses_error_envelope() -> None:
    r = TestClient(create_app()).get("/api/v1/nope", headers={"X-Request-ID": "abc"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
    assert r.json()["error"]["request_id"] == "abc"
