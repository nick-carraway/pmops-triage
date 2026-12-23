import hashlib
import hmac

import pytest

from pmops_triage.security import WebhookAuthError, verify_hmac_signature


def test_valid_signature_and_skew() -> None:
    secret = "test-secret"
    body = b'{"hello":"world"}'
    ts = 1_700_000_000
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()

    verify_hmac_signature(
        secret=secret,
        raw_body=body,
        timestamp_header=str(ts),
        signature_header=f"sha256={sig}",
        now_epoch=float(ts + 10),
    )


def test_rejects_expired_timestamp() -> None:
    secret = "test-secret"
    body = b'{"hello":"world"}'
    ts = 1_700_000_000
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()

    with pytest.raises(WebhookAuthError):
        verify_hmac_signature(
            secret=secret,
            raw_body=body,
            timestamp_header=str(ts),
            signature_header=f"sha256={sig}",
            max_skew_seconds=60,
            now_epoch=float(ts + 61),
        )
