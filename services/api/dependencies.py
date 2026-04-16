"""Shared FastAPI dependencies."""

from database import SessionLocal


def get_db():
    """Yield a database session, closing it when done."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
