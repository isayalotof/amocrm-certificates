from app.core.security import (
    create_session_token,
    validate_session_token,
    verify_credentials,
)

SECRET = "test-secret"


def test_valid_token_roundtrip():
    token = create_session_token("admin", SECRET, ttl_seconds=60)
    assert validate_session_token(token, SECRET) == "admin"


def test_expired_token_rejected():
    token = create_session_token("admin", SECRET, ttl_seconds=-1)
    assert validate_session_token(token, SECRET) is None


def test_tampered_token_rejected():
    token = create_session_token("admin", SECRET, ttl_seconds=60)
    username_b64, expires, sig = token.split(".")
    forged = f"{username_b64}.{int(expires) + 10_000}.{sig}"
    assert validate_session_token(forged, SECRET) is None


def test_wrong_secret_rejected():
    token = create_session_token("admin", SECRET, ttl_seconds=60)
    assert validate_session_token(token, "other-secret") is None


def test_garbage_tokens_rejected():
    for bad in (None, "", "abc", "a.b", "a.b.c.d", "!!!.123.sig"):
        assert validate_session_token(bad, SECRET) is None


def test_verify_credentials():
    assert verify_credentials("admin", "pass", "admin", "pass")
    assert not verify_credentials("admin", "wrong", "admin", "pass")
    assert not verify_credentials("wrong", "pass", "admin", "pass")
