import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def clean(v: Any) -> Any:
    """Strip control characters. React escapes output, SQLAlchemy parameterises SQL."""
    return CTRL.sub("", v).strip() if isinstance(v, str) else v


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    v_clean = field_validator("name", mode="before")(clean)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class UserOut(ORM):
    id: int
    name: str
    email: str
    role: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class OrderOut(ORM):
    id: int
    order_number: str
    status: str
    delivery_date: date | None
    total_amount: float
    category: str
    item_name: str
    created_at: datetime


class RefundOut(ORM):
    id: int
    order_id: int
    ticket_id: int | None
    amount: float
    reason: str
    status: str
    payment_ref: str | None
    rejection_reason: str | None = None
    created_at: datetime


class OrderDetail(OrderOut):
    refunds: list[RefundOut] = []


class TicketCreate(BaseModel):
    category: Literal["refund", "delivery", "product", "payment", "other"]
    subject: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=5, max_length=2000)
    order_id: int | None = None
    v_clean = field_validator("subject", "description", mode="before")(clean)


class TicketUpdate(BaseModel):
    status: Literal["open", "in_progress", "waiting_customer", "escalated", "resolved", "closed"] | None = None
    priority: Literal["low", "medium", "high"] | None = None


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    v_clean = field_validator("content", mode="before")(clean)


class MessageOut(ORM):
    id: int
    ticket_id: int
    sender_type: str
    content: str
    created_at: datetime


class TicketOut(ORM):
    id: int
    customer_id: int
    customer_name: str | None = None
    order_id: int | None
    subject: str
    description: str
    category: str
    status: str
    priority: str
    created_at: datetime


class EscalationOut(ORM):
    id: int
    ticket_id: int
    refund_id: int | None
    summary: str
    priority: str
    assigned_to: int | None
    decision: str
    internal_note: str | None
    created_at: datetime
    updated_at: datetime
    ticket_subject: str | None = None
    customer_name: str | None = None
    order_id: int | None = None
    refund_amount: float | None = None


class TicketDetail(TicketOut):
    messages: list[MessageOut] = []
    refunds: list[RefundOut] = []
    escalations: list[EscalationOut] = []


class RefundIn(BaseModel):
    order_id: int
    amount: float | None = Field(default=None, gt=0, le=10_000_000)
    reason: str = Field(min_length=3, max_length=500)
    ticket_id: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=100)
    v_clean = field_validator("reason", mode="before")(clean)


class RefundResult(BaseModel):
    outcome: str
    message: str
    refund: RefundOut | None = None
    ticket_id: int | None = None


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "more_info"]
    note: str | None = Field(default=None, max_length=1000)
    v_clean = field_validator("note")(lambda v: clean(v) if v else v)
