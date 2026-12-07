"""Routes: /auth/login and /auth/me. There is no registration."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from content_creater_backend.auth import session
from content_creater_backend.auth.guards import require_user

auth_router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=200)


@auth_router.post("/login")
def login(body: LoginRequest) -> dict:
    try:
        return session.sign_in(body.username, body.password)
    except session.NoPasswordSet:
        raise HTTPException(status_code=503, detail="No password is set. Add AUTH_PASSWORD to the backend's .env and restart it.")
    except session.LockedOut:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    except session.WrongCredentials:
        raise HTTPException(status_code=401, detail="Wrong user name or password.")


@auth_router.get("/me")
def me(user: str = Depends(require_user)) -> dict:
    return {"username": user}
