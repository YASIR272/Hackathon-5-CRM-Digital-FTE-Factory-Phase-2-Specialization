"""Users router — placeholder endpoints."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/me/")
async def get_current_user():
    """Placeholder: return current user."""
    return {"user": "current"}
