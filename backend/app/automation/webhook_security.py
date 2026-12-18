import hashlib
import hmac


def sign_payload(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, raw_body: bytes, provided_signature: str) -> bool:
    """Constant-time comparison - never use `==` on signatures, which leaks
    timing information an attacker could use to forge one byte at a time."""
    if not secret or not provided_signature:
        return False
    expected = sign_payload(secret, raw_body)
    return hmac.compare_digest(expected, provided_signature)
