"""Unit tests for liveness/readiness/health probes.

Readiness must reflect real DB connectivity: 503 when `SELECT 1` fails,
200 when it succeeds. Liveness must never touch the database.
"""

import importlib


class _FakeDB:
    def __init__(self, fail=False):
        self.fail = fail
        self.executed = False

    def execute(self, *_args, **_kwargs):
        self.executed = True
        if self.fail:
            raise RuntimeError("connection refused")
        return object()


def _health_module():
    import routers.health as health
    importlib.reload(health)
    return health


def test_readyz_ok_when_db_reachable():
    health = _health_module()

    class Resp:
        status_code = 200

    resp = Resp()
    body = health.readyz(resp, db=_FakeDB(fail=False))
    assert body["status"] == "ready"
    assert resp.status_code == 200


def test_readyz_503_when_db_unreachable():
    health = _health_module()

    class Resp:
        status_code = 200

    resp = Resp()
    body = health.readyz(resp, db=_FakeDB(fail=True))
    assert body["status"] == "not_ready"
    assert resp.status_code == 503


def test_livez_does_not_touch_db():
    health = _health_module()
    body = health.livez()
    assert body["status"] == "alive"


def test_health_degraded_when_db_down():
    health = _health_module()
    body = health.health(db=_FakeDB(fail=True))
    assert body["status"] == "degraded"
    assert body["database"] == "unreachable"


def test_health_ok_when_db_up():
    health = _health_module()
    db = _FakeDB(fail=False)
    body = health.health(db=db)
    assert body["status"] == "ok"
    assert db.executed is True
