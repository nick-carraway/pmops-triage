from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import cast
from datetime import date
from uuid import UUID, uuid4

import pytest

from app.resilience import CircuitBreaker, run_with_jittered_retry, verify_rag_clauses
from app.schemas import IntakePayload, SchemaDriftConflictError, adapt_vendor_payload
from app.triage import LeaseRecord, evaluate_triage_gate
from app.webhooks import verify_hmac_signature


@dataclass(frozen=True)
class FakeLease:
    email: str
    unit_number: str
    tenant_name: str


class FakeRepo:
    def __init__(self, rows: list[FakeLease]) -> None:
        self._rows = rows

    def find_lease_matches(self, *, tenant_id: UUID, lease_uuid: UUID) -> list[LeaseRecord]:
        _ = (tenant_id, lease_uuid)
        return cast(list[LeaseRecord], list(self._rows))


def test_hmac_rejects_bad_signature_and_accepts_valid_raw_bytes() -> None:
    secret = "test-secret"
    body = b'{"event_id":"evt-1","payload":{"unit":"204"}}'
    good_sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    assert verify_hmac_signature(body, f"sha256={good_sig}", secret) is True
    assert verify_hmac_signature(body, "sha256=deadbeef", secret) is False
    assert verify_hmac_signature(body, None, secret) is False


def test_schema_adapter_normalizes_aliases_and_rejects_conflicts() -> None:
    raw = {
        "contact_email": "Resident@Example.com ",
        "unit": " 204 ",
        "tenant_name": "Alex Rivera",
        "effective_date": "2026-05-01",
    }
    adapted = adapt_vendor_payload(raw)
    parsed = IntakePayload.model_validate(adapted)
    assert parsed.email == "resident@example.com"
    assert parsed.lease_effective_date == date(2026, 5, 1)

    conflict = {**raw, "email": "other@example.com"}
    with pytest.raises(SchemaDriftConflictError):
        adapt_vendor_payload(conflict)


def test_triage_gate_enforces_cardinality_and_hitl() -> None:
    tenant_id = uuid4()
    lease_uuid = uuid4()
    payload = IntakePayload(
        unit_number="204",
        tenant_name="Alex Rivera",
        email="resident@example.com",
        lease_effective_date=date(2026, 5, 1),
    )
    lease = FakeLease(
        email="resident@example.com",
        unit_number="204",
        tenant_name="Alex Rivera",
    )

    assert evaluate_triage_gate(
        tenant_id=tenant_id,
        lease_uuid=lease_uuid,
        payload=payload,
        topic="lease",
        repo=FakeRepo([]),
    ).status == "quarantine"

    assert evaluate_triage_gate(
        tenant_id=tenant_id,
        lease_uuid=lease_uuid,
        payload=payload,
        topic="lease",
        repo=FakeRepo([lease, lease]),
    ).status == "quarantine"

    assert evaluate_triage_gate(
        tenant_id=tenant_id,
        lease_uuid=lease_uuid,
        payload=payload,
        topic="lease",
        repo=FakeRepo([lease]),
    ).status == "human_review_required"

    assert evaluate_triage_gate(
        tenant_id=tenant_id,
        lease_uuid=lease_uuid,
        payload=payload,
        topic="general_hours",
        repo=FakeRepo([lease]),
    ).status == "draft_allowed"


def test_resilience_circuit_breaker_and_rag_abstention() -> None:
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=10.0)
    assert breaker.allow_request(100.0) is True
    breaker.record_failure(100.0)
    breaker.record_failure(101.0)
    assert breaker.state == "open"
    assert breaker.allow_request(105.0) is False
    assert breaker.allow_request(111.0) is True

    assert verify_rag_clauses(clauses=[], is_context_fresh=True).status == "abstain"
    assert verify_rag_clauses(clauses=["Section 4"], is_context_fresh=False).status == "abstain"
    assert verify_rag_clauses(clauses=["Section 4"], is_context_fresh=True).status == "grounded"


def test_jittered_retry_caps_attempts() -> None:
    calls = 0

    async def always_fail() -> str:
        nonlocal calls
        calls += 1
        raise RuntimeError(json.dumps({"transient": True}))

    with pytest.raises(RuntimeError):
        asyncio.run(
            run_with_jittered_retry(
                always_fail,
                max_attempts=3,
                base_delay_s=0.0,
                max_delay_s=0.0,
            )
        )
    assert calls == 3
