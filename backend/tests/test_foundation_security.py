import hashlib

from app.core.security import hash_password, hash_token, new_session_token, verify_password


def test_password_round_trip():
    stored = hash_password("correct horse")
    assert verify_password("correct horse", stored)


def test_wrong_password_fails():
    assert not verify_password("wrong", hash_password("correct horse"))


def test_two_hashes_of_same_password_differ_but_both_verify():
    first, second = hash_password("same"), hash_password("same")
    assert first != second
    assert verify_password("same", first) and verify_password("same", second)


def test_encoded_format_is_self_describing_and_hides_plaintext():
    stored = hash_password("secret-value")
    scheme, n, r, p, salt, digest = stored.split("$")
    assert (scheme, n, r, p) == ("scrypt", str(2**14), "8", "1")
    assert "secret-value" not in stored
    assert salt and digest


def test_malformed_stored_hash_does_not_verify():
    for stored in [
        "",
        "plain",
        "scrypt$1$2",
        "bcrypt$16384$8$1$AAAA$AAAA",
        "scrypt$x$8$1$AAAA$AAAA",
    ]:
        assert not verify_password("anything", stored)


def test_session_tokens_are_unique_and_hash_is_sha256():
    token = new_session_token()
    assert token != new_session_token()
    assert hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
    assert hash_token(token) != token
