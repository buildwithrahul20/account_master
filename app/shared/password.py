"""Password hashing — thin wrapper over the `bcrypt` package.

We use `bcrypt` directly instead of `passlib` because passlib 1.7.4 (last
released 2020) is unmaintained and incompatible with bcrypt >= 4.1.
"""
import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
