from passlib.context import CryptContext
from passlib.exc import UnknownHashError

# Use PBKDF2-SHA256 to avoid bcrypt backend issues and 72-byte limits.
_pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

def get_password_hash(password: str) -> str:
    return _pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _pwd_context.verify(plain_password, hashed_password)
    except UnknownHashError:
        # Unknown/legacy hash scheme (e.g., bcrypt) — treat as non-match.
        return False

