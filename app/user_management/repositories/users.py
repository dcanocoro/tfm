from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.user_management.models.user import User
from app.user_management.models.interaction import InteractionLog
from app.user_management.schemas.user import UserCreate, UserUpdate
from app.user_management.utils.hashing import verify_password, get_password_hash

#----------------- CRUD  HELPERS -------------------------------------------#
def create_user(db: Session, payload: UserCreate) -> User:
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        username=payload.username,
        email=payload.email,
        hashed_password=get_password_hash(payload.password),
        language=payload.language,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()

def get_user_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username).first()

def authenticate_user(db: Session, username: str, password: str) -> Optional[User]:
    user = get_user_by_username(db, username)
    if user and verify_password(password, user.hashed_password):
        return user
    return None

def update_user(db: Session, user: User, payload: UserUpdate) -> User:
    data = payload.dict(exclude_unset=True)

    if "password" in data:
        user.hashed_password = get_password_hash(data.pop("password"))

    for field, value in data.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return user

# ----------CONTEXT / STATE - SPECIAL HELPERS ---------------------------#
def get_user_state(db: Session, user_id: int) -> Dict[str, Any]:
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user.state or {}

def patch_user_state(db: Session, user_id: int, patch: Dict[str, Any]) -> Dict[str, Any]:
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # simple shallow merge
    new_state = {**(user.state or {}), **patch}
    user.state = new_state
    db.commit()
    return new_state

# ----------------------INTERACTION LOGGING ---------#
def log_interaction(
    db: Session,
    user_id: int,
    user_input: str,
    llm_output: str,
    metadata: Dict[str, Any] | None = None,
) -> None:
    entry = InteractionLog(
        user_id=user_id,
        user_input=user_input,
        output=llm_output,
        meta_data=metadata or {},
    )
    db.add(entry)
    db.commit()

def list_interactions(db: Session, user_id: int, limit: int = 20) -> List[InteractionLog]:
    return (
        db.query(InteractionLog)
        .filter(InteractionLog.user_id == user_id)
        .order_by(InteractionLog.timestamp.desc())
        .limit(limit)
        .all()
    )
