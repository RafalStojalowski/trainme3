import hashlib
import hmac
import secrets

from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return pwd_context.verify(password, hashed_password)


def generate_session_token() -> str:
    # Losowy token wysyłany w ciasteczku - kryptograficznie bezpieczny, nie do odgadnięcia.
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    # To, co trafia do bazy - nieodwracalny skrót tokena z ciasteczka.
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csrf_token_for(session_token: str) -> str:
    # Token CSRF wyprowadzony z tokena sesji: nie wymaga kolumny w bazie, zmienia się z każdą
    # sesją, a z niego samego nie da się odtworzyć ani ciasteczka, ani skrótu trzymanego w bazie.
    return hmac.new(session_token.encode("utf-8"), b"csrf", hashlib.sha256).hexdigest()


def csrf_token_matches(session_token: str, sent_token: str) -> bool:
    return hmac.compare_digest(csrf_token_for(session_token).encode("utf-8"), sent_token.encode("utf-8"))
