"""Pydantic schemas for API request/response validation."""

from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr


class CustomerCreate(BaseModel):
    """Schema for creating a customer."""
    name: str
    email: EmailStr
    phone: Optional[str] = None
    company: Optional[str] = None


class CustomerResponse(BaseModel):
    """Schema for customer response."""
    id: UUID
    name: str
    email: EmailStr
    phone: Optional[str] = None
    company: Optional[str] = None


class TicketCreate(BaseModel):
    """Schema for creating a ticket."""
    ticket_number: str
    customer_id: UUID
    channel: str


class TicketResponse(BaseModel):
    """Schema for ticket response."""
    id: UUID
    ticket_number: str
    customer_id: UUID
    channel: str
    status: str = "open"
