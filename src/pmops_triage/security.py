import hashlib
import hmac
import time


class WebhookAuthError(Exception):
    """Raised when HMAC signature or timestamp validation fails."""


def verify_hmac_signature(
    *,
    secret: str,
    raw_body: bytes,
    timestamp_header: str,
    signature_header: str,
    max_skew_seconds: int = 300,
    now_epoch: float | None = None,
) -> None:
    try:
        ts = int(timestamp_header)
    except ValueError as exc:
        raise WebhookAuthError("invalid timestamp") from exc

    now = time.time() if now_epoch is None else now_epoch
    if abs(now - ts) > max_skew_seconds:
        raise WebhookAuthError("timestamp outside allowed window")

    expected = hmac.new(
        secret.encode("utf-8"),
        msg=f"{ts}.".encode() + raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()

    provided = signature_header.removeprefix("sha256=").strip().lower()
    if not hmac.compare_digest(expected, provided):
        raise WebhookAuthError("signature mismatch")
