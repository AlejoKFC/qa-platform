import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import security
from app.core.throttle import LoginThrottle, ThrottleRules, TooManyAttempts
from tests.helpers import PASSWORD, make_campaign_with_user, make_staff


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _throttle(per_user: int = 3, per_ip: int = 10) -> tuple[LoginThrottle, FakeClock]:
    clock = FakeClock()
    rules = ThrottleRules(
        max_failures_per_user=per_user, max_failures_per_ip=per_ip, window_seconds=600
    )
    return LoginThrottle(rules, clock), clock


# ---------------------------------------------------------------- unit


def test_locks_a_username_after_the_limit_and_unlocks_later() -> None:
    throttle, clock = _throttle()
    for _ in range(3):
        throttle.check("analyst", "ana", "1.1.1.1")
        throttle.record_failure("analyst", "ana", "1.1.1.1")
    with pytest.raises(TooManyAttempts) as error:
        throttle.check("analyst", "ana", "1.1.1.1")
    assert error.value.retry_after == 600
    clock.now += 601
    throttle.check("analyst", "ana", "1.1.1.1")  # the window passed: allowed again


def test_username_lock_ignores_case_and_does_not_reveal_if_the_user_exists() -> None:
    throttle, _ = _throttle()
    for _ in range(3):
        throttle.record_failure("analyst", "Ghost.User", "1.1.1.1")
    with pytest.raises(TooManyAttempts):
        throttle.check("analyst", "ghost.user", "2.2.2.2")


def test_success_clears_the_username_counter() -> None:
    throttle, _ = _throttle()
    for _ in range(2):
        throttle.record_failure("analyst", "ana", "1.1.1.1")
    throttle.record_success("analyst", "ana")
    for _ in range(2):
        throttle.record_failure("analyst", "ana", "1.1.1.1")
    throttle.check("analyst", "ana", "1.1.1.1")


def test_analyst_and_staff_are_counted_apart() -> None:
    throttle, _ = _throttle()
    for _ in range(3):
        throttle.record_failure("analyst", "sam", "1.1.1.1")
    throttle.check("staff", "sam", "1.1.1.1")


def test_one_ip_trying_many_usernames_gets_locked() -> None:
    throttle, _ = _throttle(per_user=100, per_ip=4)
    for n in range(4):
        throttle.record_failure("analyst", f"user{n}", "6.6.6.6")
    with pytest.raises(TooManyAttempts):
        throttle.check("analyst", "someone.new", "6.6.6.6")
    throttle.check("analyst", "someone.new", "7.7.7.7")


# ---------------------------------------------------------------- API


def test_api_locks_after_five_failures_even_with_the_right_password(
    db: Session, client: TestClient
) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    for _ in range(5):
        wrong = client.post("/auth/login", json={"username": "ana.acme", "password": "nope"})
        assert wrong.status_code == 401
    locked = client.post("/auth/login", json={"username": "ana.acme", "password": PASSWORD})
    assert locked.status_code == 429
    assert int(locked.headers["Retry-After"]) > 0


def test_api_success_resets_the_counter(db: Session, client: TestClient) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    for _ in range(4):
        client.post("/auth/login", json={"username": "ana.acme", "password": "nope"})
    assert (
        client.post("/auth/login", json={"username": "ana.acme", "password": PASSWORD}).status_code
        == 200
    )
    for _ in range(4):
        client.post("/auth/login", json={"username": "ana.acme", "password": "nope"})
    assert (
        client.post("/auth/login", json={"username": "ana.acme", "password": PASSWORD}).status_code
        == 200
    )


def test_staff_login_is_throttled_too(db: Session, client: TestClient) -> None:
    make_staff(db, "boss.one", "manager")
    for _ in range(5):
        client.post("/staff/auth/login", json={"username": "boss.one", "password": "nope"})
    response = client.post("/staff/auth/login", json={"username": "boss.one", "password": "nope"})
    assert response.status_code == 429


def test_login_answers_503_when_every_hashing_slot_is_busy(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    monkeypatch.setattr(security, "HASH_SLOT_WAIT_SECONDS", 0.05)
    slots = security._hash_slots()
    taken = 0
    while slots.acquire(blocking=False):
        taken += 1
    try:
        response = client.post("/auth/login", json={"username": "ana.acme", "password": PASSWORD})
    finally:
        for _ in range(taken):
            slots.release()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "5"
