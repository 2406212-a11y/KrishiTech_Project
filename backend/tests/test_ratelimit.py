from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from app.core.ratelimit import SlidingWindowLimiter, limiter


def test_expired_keys_are_pruned_and_count_does_not_allocate() -> None:
    lim = SlidingWindowLimiter(max_keys=10)
    assert lim.count("missing", 60) == 0
    assert len(lim) == 0

    now = 100.0
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr("app.core.ratelimit.time.monotonic", lambda: now)
    try:
        assert lim.hit("k1", 10) == 1
        assert len(lim) == 1
        now = 115.0
        assert lim.count("k1", 10) == 0
        assert len(lim) == 0
    finally:
        monkeypatch.undo()


def test_bounded_storage_and_concurrent_stress() -> None:
    lim = SlidingWindowLimiter(max_keys=50)

    def worker(offset: int) -> None:
        for i in range(250):
            lim.hit(f"user:{offset}:{i}", 60)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert len(lim) <= 50


def test_forgot_password_checks_ip_before_identifier(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    limiter.reset()
    headers = {"X-Forwarded-For": "203.0.113.10"}
    # Default reset_limit_ip_per_hour is 10; flood 10 distinct identifiers from the same IP.
    for i in range(10):
        r = client.post(
            "/api/v1/auth/password/forgot",
            json={"identifier": f"flood{i}@example.com"},
            headers=headers,
        )
        assert r.status_code == 202

    # 11th request from the same IP must be blocked by IP before inserting a new identifier key.
    r = client.post(
        "/api/v1/auth/password/forgot",
        json={"identifier": "brandnew-attacker@example.com"},
        headers=headers,
    )
    assert r.status_code == 202
    assert limiter.count("forgot:id:brandnew-attacker@example.com", 3600) == 0


def test_login_checks_ip_before_identifier(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    limiter.reset()
    headers = {"X-Forwarded-For": "203.0.113.11"}
    # Default login_fail_limit_ip is 20; 20 failed attempts across distinct identifiers from one IP.
    for i in range(20):
        r = client.post(
            "/api/v1/auth/login",
            json={"identifier": f"user{i}@example.com", "password": "Wrong-Password-1"},
            headers=headers,
        )
        assert r.status_code == 401

    # 21st attempt from the same IP is rate-limited (429) without recording a new identifier key.
    r = client.post(
        "/api/v1/auth/login",
        json={"identifier": "fresh-target@example.com", "password": "Wrong-Password-1"},
        headers=headers,
    )
    assert r.status_code == 429
    assert limiter.count("login:id:fresh-target@example.com", 900) == 0
