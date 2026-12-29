from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALIAS_MAP: dict[str, str] = {
    "contact_email": "email",
    "tenant_email": "email",
    "unit": "unit_number",
    "effective_date": "lease_effective_date",
}


class SchemaDriftConflictError(ValueError):
    """Raised when a payload supplies conflicting values for the same canonical field."""


def adapt_vendor_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Deterministically map known upstream aliases before strict contract validation."""
    normalized: dict[str, Any] = {}
    for raw_key, value in raw.items():
        canonical_key = ALIAS_MAP.get(raw_key, raw_key)
        if canonical_key in normalized and normalized[canonical_key] != value:
            raise SchemaDriftConflictError(
                f"Conflicting values for canonical field '{canonical_key}'"
            )
        normalized[canonical_key] = value
    return normalized


class IntakePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    unit_number: str = Field(min_length=1, max_length=32)
    tenant_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    lease_effective_date: date

    @field_validator("unit_number")
    @classmethod
    def reject_multi_unit_strings(cls, value: str) -> str:
        if "," in value:
            raise ValueError("unit_number must identify a single unit, not a list")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.lower()
        if "@" not in cleaned or " " in cleaned:
            raise ValueError("Invalid email format")
        return cleaned
