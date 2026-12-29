from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, TypeVar

T = TypeVar("T")
CircuitState = Literal["closed", "open", "half_open"]
RetrievalStatus = Literal["grounded", "abstain"]


@dataclass
class CircuitBreaker:
    failure_threshold: int = 3
    cooldown_seconds: float = 30.0
    consecutive_failures: int = 0
    opened_at: float | None = None
    state: CircuitState = "closed"

    def allow_request(self, now: float) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open" and self.opened_at is not None:
            if (now - self.opened_at) >= self.cooldown_seconds:
                self.state = "half_open"
                return True
            return False
        return True

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None
        self.state = "closed"

    def record_failure(self, now: float) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.state = "open"
            self.opened_at = now


@dataclass(frozen=True)
class RagVerificationResult:
    status: RetrievalStatus
    reason: str
    clauses: tuple[str, ...] = ()


async def run_with_jittered_retry(
    operation: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = 3,
    base_delay_s: float = 0.25,
    max_delay_s: float = 4.0,
    rng: random.Random | None = None,
) -> T:
    generator = rng or random.Random()
    last_exc: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            return await operation()
        except (OSError, TimeoutError, RuntimeError) as exc:
            last_exc = exc
            if attempt >= max_attempts:
                break
            cap = min(max_delay_s, base_delay_s * (2 ** (attempt - 1)))
            sleep_s = generator.uniform(0.0, cap)
            await asyncio.sleep(sleep_s)

    assert last_exc is not None
    raise last_exc


def verify_rag_clauses(
    *,
    clauses: list[str],
    is_context_fresh: bool,
    min_required_clauses: int = 1,
) -> RagVerificationResult:
    if not is_context_fresh:
        return RagVerificationResult(status="abstain", reason="stale_lease_context")
    cleaned = tuple(c.strip() for c in clauses if c and c.strip())
    if len(cleaned) < min_required_clauses:
        return RagVerificationResult(status="abstain", reason="insufficient_retrieved_clauses")
    return RagVerificationResult(status="grounded", reason="clauses_verified", clauses=cleaned)
