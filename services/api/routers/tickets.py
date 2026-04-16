"""Tickets router."""

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from dependencies import get_db
from schemas import TicketCreate, TicketResponse
import crud

router = APIRouter()


@router.get("/", response_model=List[TicketResponse])
def list_tickets(
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Return tickets with basic pagination."""
    return crud.get_tickets(db, skip=skip, limit=limit)


@router.post("/", response_model=TicketResponse)
def create_ticket(ticket: TicketCreate, db: Session = Depends(get_db)):
    """Create a new ticket."""
    return crud.create_ticket(db, ticket.model_dump())
