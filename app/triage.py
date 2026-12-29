from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

from app.schemas import IntakePayload

DecisionStatus = Literal["quarantine", "human_review_required", "draft_allowed"]

SENSITIVE_TOPICS: frozenset[str] = frozenset(
    {
        "lease",
        "lease_terms",
        "rent_credit",
        "billing",
        "eviction",
        "security_deposit",
    }
)


class LeaseRecord(Protocol):
    email: str
    unit_number: str
    tenant_name: str


class LeaseRepository(Protocol):
    def find_lease_matches(self, *, tenant_id: UUID, lease_uuid: UUID) -> list[LeaseRecord]:
        """Return lease/contact rows scoped strictly to the authenticated tenant."""
        ...


@dataclass(frozen=True)
class TriageDecision:
    status: DecisionStatus
    reason: str
    lease_uuid: UUID | None = None


def is_sensitive_topic(topic: str) -> bool:
    """Deterministic policy check for topics that always require human approval."""
    normalized = topic.strip().lower()
    if not normalized:
        return True
    return normalized in SENSITIVE_TOPICS


def evaluate_triage_gate(
    *,
    tenant_id: UUID,
    lease_uuid: UUID,
    payload: IntakePayload,
    topic: str,
    repo: LeaseRepository,
) -> TriageDecision:
    """Fail-closed identity, cardinality, and human-approval gate."""
    matches = repo.find_lease_matches(tenant_id=tenant_id, lease_uuid=lease_uuid)

    if len(matches) == 0:
        return TriageDecision(status="quarantine", reason="lease_not_found")
    if len(matches) > 1:
        return TriageDecision(status="quarantine", reason="ambiguous_lease_cardinality")

    record = matches[0]
    db_email = record.email.strip().lower()
    db_unit = record.unit_number.strip()
    db_name = record.tenant_name.strip().lower()

    if (
        db_email != payload.email
        or db_unit != payload.unit_number
        or db_name != payload.tenant_name.lower()
    ):
        return TriageDecision(status="quarantine", reason="identity_mismatch")

    if is_sensitive_topic(topic):
        return TriageDecision(
            status="human_review_required",
            reason="deterministic_sensitive_topic_gate",
            lease_uuid=lease_uuid,
        )

    return TriageDecision(
        status="draft_allowed",
        reason="verified_non_sensitive_topic",
        lease_uuid=lease_uuid,
    )
