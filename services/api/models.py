"""Pydantic models for API request/response."""

from pydantic import BaseModel, EmailStr
from typing import Optional
from uuid import UUID


class Customer(BaseModel):
    """Customer model."""
    id: Optional[UUID] = None
    name: str
    email: EmailStr
    phone: Optional[str] = None
    company: Optional[str] = None


class Ticket(BaseModel):
    """Ticket model."""
    id: Optional[UUID] = None
    ticket_number: str
    customer_id: UUID
    channel: str
    status: str = "open"


class Interaction(BaseModel):
    """Interaction model."""
    id: Optional[UUID] = None
    ticket_id: UUID
    customer_id: UUID
    channel: str
    direction: str
    message_text: str
