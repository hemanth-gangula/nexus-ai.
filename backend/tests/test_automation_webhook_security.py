from app.automation.webhook_security import sign_payload, verify_signature


def test_verify_signature_accepts_a_correctly_signed_payload():
    secret = "test-secret"
    body = b'{"event": "dataset.ready"}'
    signature = sign_payload(secret, body)
    assert verify_signature(secret, body, signature) is True


def test_verify_signature_rejects_a_tampered_payload():
    secret = "test-secret"
    signature = sign_payload(secret, b'{"amount": 100}')
    assert verify_signature(secret, b'{"amount": 999999}', signature) is False


def test_verify_signature_rejects_wrong_secret():
    body = b'{"event": "x"}'
    signature = sign_payload("secret-a", body)
    assert verify_signature("secret-b", body, signature) is False


def test_verify_signature_rejects_empty_secret_or_signature():
    body = b"payload"
    assert verify_signature("", body, "somesig") is False
    assert verify_signature("secret", body, "") is False
