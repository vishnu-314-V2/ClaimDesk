from app.core.security import create_token, hash_password, read_token, verify_password


def test_password_hash_and_verify():
    h=hash_password("Strong-password-123")
    assert h!="Strong-password-123" and verify_password("Strong-password-123",h)
def test_wrong_password_rejected():
    assert not verify_password("wrong",hash_password("Strong-password-123"))
def test_token_payload():
    p=read_token(create_token(7,"manager"))
    assert p["sub"]=="7" and p["role"]=="manager"
