from uuid import UUID

from pydantic import BaseModel, Field


class InboundEmailWebhook(BaseModel):
    tenant_id: UUID
    idempotency_key: str = Field(min_length=8, max_length=128)
    provider_message_id: str = Field(min_length=1, max_length=255)
    sender_email: str = Field(min_length=3, max_length=320)
    subject: str = Field(default="", max_length=998)
    body: str = Field(min_length=1, max_length=200_000)


class IntakeReceipt(BaseModel):
    message_id: UUID
    status: str
    version: int
    idempotent_replay: bool
    trace_id: str
