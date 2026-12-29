from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

OutboxHandler = Callable[[UUID, str, dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class WorkerBatchSummary:
    claimed: int
    succeeded: int
    retried: int
    quarantined: int


async def drain_outbox_batch(
    *,
    session: AsyncSession,
    tenant_id: UUID,
    handler: OutboxHandler,
    batch_size: int = 10,
    lease_seconds: int = 60,
) -> WorkerBatchSummary:
    async with session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        claimed_rows = (
            await session.execute(
                text(
                    """
                    WITH due AS (
                        SELECT id
                        FROM outbox_events
                        WHERE
                            tenant_id = :tenant_id
                            AND processed_at IS NULL
                            AND (locked_until IS NULL OR locked_until < now())
                        ORDER BY created_at ASC
                        FOR UPDATE SKIP LOCKED
                        LIMIT :batch_size
                    )
                    UPDATE outbox_events AS o
                    SET
                        attempts = o.attempts + 1,
                        locked_until = now() + make_interval(secs => :lease_seconds)
                    FROM due
                    WHERE o.id = due.id
                    RETURNING o.id, o.event_type, o.payload, o.attempts, o.max_attempts
                    """
                ),
                {
                    "tenant_id": str(tenant_id),
                    "batch_size": batch_size,
                    "lease_seconds": lease_seconds,
                },
            )
        ).mappings().all()

    succeeded = 0
    retried = 0
    quarantined = 0

    for row in claimed_rows:
        outbox_id = UUID(str(row["id"]))
        event_type = str(row["event_type"])
        raw_payload = row["payload"]
        payload: dict[str, Any] = (
            raw_payload if isinstance(raw_payload, dict) else json.loads(str(raw_payload))
        )
        attempts = int(row["attempts"])
        max_attempts = int(row["max_attempts"])

        try:
            await handler(outbox_id, event_type, payload)
        except Exception as exc:  # narrow in production to transport/client errors
            async with session.begin():
                await session.execute(
                    text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                    {"tenant_id": str(tenant_id)},
                )
                if attempts >= max_attempts:
                    await session.execute(
                        text(
                            """
                            INSERT INTO dlq_events (tenant_id, outbox_event_id, error_reason, payload)
                            VALUES (:tenant_id, :outbox_id, :reason, CAST(:payload AS jsonb))
                            """
                        ),
                        {
                            "tenant_id": str(tenant_id),
                            "outbox_id": str(outbox_id),
                            "reason": type(exc).__name__,
                            "payload": json.dumps(payload),
                        },
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE outbox_events
                            SET processed_at = now(), locked_until = NULL
                            WHERE id = :outbox_id AND tenant_id = :tenant_id
                            """
                        ),
                        {"outbox_id": str(outbox_id), "tenant_id": str(tenant_id)},
                    )
                    quarantined += 1
                else:
                    await session.execute(
                        text(
                            """
                            UPDATE outbox_events
                            SET locked_until = NULL
                            WHERE id = :outbox_id AND tenant_id = :tenant_id
                            """
                        ),
                        {"outbox_id": str(outbox_id), "tenant_id": str(tenant_id)},
                    )
                    retried += 1
            continue

        async with session.begin():
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            await session.execute(
                text(
                    """
                    UPDATE outbox_events
                    SET processed_at = now(), locked_until = NULL
                    WHERE id = :outbox_id AND tenant_id = :tenant_id
                    """
                ),
                {"outbox_id": str(outbox_id), "tenant_id": str(tenant_id)},
            )
        succeeded += 1

    return WorkerBatchSummary(
        claimed=len(claimed_rows),
        succeeded=succeeded,
        retried=retried,
        quarantined=quarantined,
    )
