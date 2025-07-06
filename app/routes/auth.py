from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.utils.auth import create_access_token
from app.utils.config import settings

router = APIRouter()

# This is a dummy user database. In a real application, you would
# query your actual user database (e.g., PostgreSQL, MongoDB).
DUMMY_USERS_DB = {
    "testuser": {
        "username": "testuser",
        "hashed_password": "fake_hashed_password",  # In a real app, use bcrypt
    }
}

# This is a dummy password verifier. In a real app, use a library like passlib or bcrypt.
def verify_password(plain_password: str, hashed_password: str) -> bool:
    # WARNING: This is not secure! For demonstration purposes only.
    return True


@router.post("/token", tags=["Authentication"])
def login_for_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()]
):
    """
    Logs in a user and returns a JWT access token.
    """
    user = DUMMY_USERS_DB.get(form_data.username)
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user["username"]}, expires_delta=access_token_expires
    )
    return {"access_token": access_token, "token_type": "bearer"}