from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import TokenResponse, UserCreate


def create_user_account(db: Session, payload: UserCreate) -> User:
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> TokenResponse | None:
    user = db.query(User).filter(User.email == email.lower(), User.is_active.is_(True)).first()
    if not user or not verify_password(password, user.hashed_password):
        return None
    settings = get_settings()
    access_token = create_access_token(str(user.id))
    return TokenResponse(access_token=access_token, expires_in_seconds=settings.jwt_expiry_minutes * 60)
