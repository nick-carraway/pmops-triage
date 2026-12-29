from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


class WebhookEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=200)
    payload: dict[str, Any]


def verify_hmac_signature(raw_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify hex HMAC-SHA256 over raw request bytes using constant-time comparison."""
    if not signature_header or not secret:
        return False
    provided = signature_header.removeprefix("sha256=").strip().lower()
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided, expected)


async def ingest_email_webhook(
    *,
    session: AsyncSession,
    tenant_id: UUID,
    raw_body: bytes,
    signature_header: str | None,
    webhook_secret: str,
) -> dict[str, Any]:
    if not verify_hmac_signature(raw_body, signature_header, webhook_secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid webhook signature",
        )

    envelope = WebhookEnvelope.model_validate_json(raw_body)
    payload_hash = hashlib.sha256(raw_body).hexdigest()

    async with session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        result = await session.execute(
            text(
                """
                INSERT INTO email_events (
                    tenant_id,
                    provider_event_id,
                    payload,
                    status
                )
                VALUES (
                    :tenant_id,
                    :provider_event_id,
                    CAST(:payload AS jsonb),
                    'received'
                )
                ON CONFLICT (tenant_id, provider_event_id) DO NOTHING
                RETURNING id
                """
            ),
            {
                "tenant_id": str(tenant_id),
                "provider_event_id": envelope.event_id,
                "payload": json.dumps(envelope.payload),
            },
        )
        inserted_id = result.scalar_one_or_none()

    return {
        "status": "accepted" if inserted_id is not None else "duplicate_ignored",
        "event_id": envelope.event_id,
        "payload_sha256": payload_hash,
        "email_event_id": str(inserted_id) if inserted_id is not None else None,
    }


@router.post("/email/{tenant_id}", status_code=status.HTTP_202_ACCEPTED)
async def receive_email_webhook(
    tenant_id: UUID,
    request: Request,
    x_signature_256: str | None = Header(default=None),
) -> dict[str, Any]:
    raw_body = await request.body()
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"wire AsyncSession dependency for tenant {tenant_id} (sig={bool(x_signature_256)})",
    )
