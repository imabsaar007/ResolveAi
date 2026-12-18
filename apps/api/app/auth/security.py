import hashlib
import secrets
from datetime import timedelta
import jwt
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from app.models.entities import now
from datetime import timezone

def hash_password(password: str) -> str:
    return Argon2id(salt=secrets.token_bytes(16), length=32, iterations=3, lanes=4, memory_cost=65536).derive_phc_encoded(password.encode())

def verify_password(password: str, encoded: str) -> bool:
    try:
        Argon2id.verify_phc_encoded(password.encode(), encoded)
        return True
    except (ValueError, TypeError):
        return False
    except Exception:  # invalid key (wrong password)
        return False

def new_refresh():
    raw = secrets.token_urlsafe(48)
    return raw, refresh_digest(raw)

def refresh_digest(raw): return hashlib.sha256(raw.encode()).hexdigest()

def issue_access(user_id, session_id, settings):
    ts = now().replace(tzinfo=timezone.utc)
    return jwt.encode({"sub":user_id,"sid":session_id,"iat":ts,"exp":ts+timedelta(minutes=settings.access_minutes),"iss":"resolveai","aud":"resolveai-web","typ":"access"},settings.jwt_secret,algorithm="HS256")

def decode_access(token, settings):
    data = jwt.decode(token,settings.jwt_secret,algorithms=["HS256"],issuer="resolveai",audience="resolveai-web",options={"require":["sub","sid","exp","iat","typ"]})
    if data["typ"] != "access": raise jwt.InvalidTokenError("Invalid token type")
    if not isinstance(data["sid"],str) or len(data["sid"])!=36:raise jwt.InvalidTokenError("Invalid session")
    return data["sub"],data["sid"]
