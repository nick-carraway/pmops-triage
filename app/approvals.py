from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/approvals", tags=["approvals"])

ApprovalAction = Literal["approve", "reject", "quarantine"]


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    action: ApprovalAction
    actor: str = Field(min_length=1, max_length=120)


@dataclass(frozen=True)
class ApprovalTransitionResult:
    approval_id: UUID
    state: str
    version: int


async def transition_approval(
    *,
    session: AsyncSession,
    tenant_id: UUID,
    approval_id: UUID,
    decision: ApprovalDecisionRequest,
) -> ApprovalTransitionResult:
    next_state = {
        "approve": "approved",
        "reject": "rejected",
        "quarantine": "quarantined",
    }[decision.action]

    async with session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        result = await session.execute(
            text(
                """
                UPDATE approval_records
                SET
                    state = :next_state,
                    version = version + 1,
                    decided_by = :actor,
                    updated_at = now()
                WHERE
                    id = :approval_id
                    AND tenant_id = :tenant_id
                    AND version = :expected_version
                RETURNING id, state, version
                """
            ),
            {
                "approval_id": str(approval_id),
                "tenant_id": str(tenant_id),
                "expected_version": decision.expected_version,
                "next_state": next_state,
                "actor": decision.actor,
            },
        )
        row = result.mappings().first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="approval version conflict or record not found in tenant scope",
        )

    return ApprovalTransitionResult(
        approval_id=UUID(str(row["id"])),
        state=str(row["state"]),
        version=int(row["version"]),
    )
