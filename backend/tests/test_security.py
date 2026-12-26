from app.core.security import hash_password, verify_password


def test_password_hashing_does_not_store_plaintext():
    encoded = hash_password("a-strong-password")
    assert encoded != "a-strong-password"
    assert verify_password("a-strong-password", encoded)
    assert not verify_password("wrong-password", encoded)
