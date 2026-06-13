"""Health, liveness, and readiness routers.

Three distinct probe surfaces (Kubernetes contract):

* ``GET /health``  — backward-compatible aggregate status (also runs the DB
  check so existing dashboards keep their meaning).
* ``GET /livez``   — liveness: process is up and the event loop responds.
  Intentionally does NOT touch the database, so a transient DB outage does
  not cause the kubelet to kill and restart an otherwise-healthy pod.
* ``GET /readyz``  — readiness: executes ``SELECT 1`` against Postgres and
  returns 503 when the database is unreachable, so traffic is withheld from a
  pod that cannot serve requests.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import settings
from dependencies import get_db
from logger import logger

router = APIRouter()


def _check_db(db: Session) -> bool:
    """Return True if a trivial query round-trips to Postgres."""
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001 - any DB failure means not-ready
        logger.warning("readiness DB check failed: %s", exc)
        return False


@router.get("/health")
def health(db: Session = Depends(get_db)):
    """Aggregate health check returning basic system info + DB connectivity."""
    db_ok = _check_db(db)
    return {
        "status": "ok" if db_ok else "degraded",
        "app_name": settings.app_name,
        "version": settings.app_version,
        "database": "ok" if db_ok else "unreachable",
        "time": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/livez")
def livez():
    """Liveness probe — process is up. No external dependencies touched."""
    return {"status": "alive"}


@router.get("/readyz")
def readyz(response: Response, db: Session = Depends(get_db)):
    """Readiness probe — returns 503 when the database is unreachable."""
    if _check_db(db):
        return {"status": "ready", "database": "ok"}
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "not_ready", "database": "unreachable"}
