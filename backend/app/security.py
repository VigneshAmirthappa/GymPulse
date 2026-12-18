"""Password hashing.

We never store a password itself. We store a "hash": a scrambled version
that cannot be turned back into the password. To check a login, we hash
what the user typed and compare it with the stored hash.
"""

import bcrypt


def hash_password(password: str) -> str:
    """Turn a password into a hash that is safe to store."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    """Check a typed password against a stored hash."""
    return bcrypt.checkpw(password.encode(), password_hash.encode())
