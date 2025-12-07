from typing import List
from fastapi import APIRouter, Depends, status, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.user_management.schemas.user import UserCreate, UserOut, UserUpdate, UserState, UserLogin
from app.user_management.schemas.interaction import InteractionOut
from app.user_management.repositories import users as repo
from app.user_management.services.auth import get_current_user, create_access_token
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()

# ----------------------- Public end-points ------------------#
@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(payload: UserCreate, db: Session = Depends(get_db)):
    logger.info("Signup requested", username=payload.username)
    return repo.create_user(db, payload)

@router.post("/login")
def login(form: UserLogin, db: Session = Depends(get_db)):
    logger.info("Login requested", username=form.username)
    user = repo.authenticate_user(db, form.username, form.password)
    if not user:
        logger.warning("Login failed", username=form.username)
        raise HTTPException(status_code=401, detail="Incorrect credentials")
    token = create_access_token({
    "sub": user.username,
    "id": user.id
    })
    logger.info("Login successful", user_id=user.id)
    return {"access_token": token, "token_type": "bearer"}

# ------------------------- Auth-protected APIs ---------------------#
@router.get("/me", response_model=UserOut)
def get_me(
    current = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logger.info("Fetching current user", username=current.username)
    user = repo.get_user_by_username(db, current.username)
    return user

@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate,
    current = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logger.info("Updating current user", username=current.username)
    user = repo.get_user_by_username(db, current.username)
    return repo.update_user(db, user, payload)

# --- GET/PATCH state ------------------------------------#
@router.get("/me/state", response_model=UserState)
def get_my_state(
    current = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logger.info("Fetching user state", username=current.username)
    return {"state": repo.get_user_state(db, current.username)}

@router.patch("/me/state", response_model=UserState)
def patch_my_state(
    patch: UserState,
    current = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logger.info("Patching user state", username=current.username)
    new_state = repo.patch_user_state(db, current.username, patch.state)
    return {"state": new_state}

# --- Interaction history ----------------------------------------#
@router.get("/me/interactions", response_model=List[InteractionOut])
def my_interactions(
    limit: int = 20,
    current = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logger.info("Fetching interaction history", username=current.username)
    return repo.list_interactions(db, current.username, limit)