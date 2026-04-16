"""Health check router."""

from fastapi import APIRouter, Depends
from dependencies import get_db

router = APIRouter()


@router.get("/health")
def health(db=Depends(get_db)):
    """Health check endpoint with dependency example."""
    return {"status": "ok"}
