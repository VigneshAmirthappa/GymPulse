"""Logging in, and checking who is calling the API.

Think of a gym wristband:
1. You log in once with email + password (POST /auth/login).
2. You get a token: a signed "wristband" that says who you are, your role
   and your branch. It expires after a few hours.
3. You send it with every request, in the header
   `Authorization: Bearer <token>`. Each endpoint checks it.

Status codes used here:
- 401 Unauthorized: we don't know who you are (no token, fake or expired token).
- 403 Forbidden:    we know who you are, but you are not allowed to do this.
"""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.security import verify_password
from app.config import settings
from app.connection.database import get_session
from app.helpers.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

# Reads "Authorization: Bearer <token>" and adds the Authorize button to /docs.
# auto_error=False: we raise our own, clearer 401 when the header is missing.
bearer = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    branch_id: int | None


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    branch_id: int | None


def create_access_token(user: User, minutes: int | None = None) -> str:
    """Make a signed token that says who the user is, valid for `minutes`."""
    expires = datetime.now(UTC) + timedelta(minutes=minutes or settings.access_token_minutes)
    claims = {
        "sub": str(user.id),  # "subject": whose token this is
        "role": user.role,
        "branch_id": user.branch_id,
        "exp": expires,  # PyJWT refuses the token after this time
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def user_from_token(token: str, session: Session) -> User:
    """Check a token and return its user, or raise 401.

    Used by the API (get_current_user below) and by the MCP server.
    """
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise unauthorized("Your login has expired: log in again") from None
    except jwt.InvalidTokenError:
        raise unauthorized("Invalid token") from None

    # Read the user from the database, so a deactivated user is locked out at once.
    user = session.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise unauthorized("This account no longer exists or is switched off")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_session),
) -> User:
    """Check the token on a request and return the logged-in user.

    Endpoints that need a login just add `user: User = Depends(get_current_user)`.
    """
    if credentials is None:
        raise unauthorized("Not logged in: send a token (POST /auth/login gives you one)")
    return user_from_token(credentials.credentials, session)


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Let only the admin through; managers get 403."""
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the admin can do this")
    return user


def allowed_branch_id(user: User, requested_branch_id: int | None) -> int | None:
    """Decide which branch a request may see. This is the branch filter.

    - Admin: sees what they ask for; None means "all branches".
    - Manager: always their own branch. Asking for another branch gets 403.
    """
    if user.role == "admin":
        return requested_branch_id
    if requested_branch_id is not None and requested_branch_id != user.branch_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Managers can only see their own branch")
    return user.branch_id


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, session: Session = Depends(get_session)) -> TokenResponse:
    """Swap an email and password for a token."""
    user = session.scalars(
        select(User).where(func.lower(User.email) == body.email.strip().lower())
    ).one_or_none()
    # Same message for "no such email" and "wrong password", so nobody can
    # find out which emails exist by trying.
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise unauthorized("Wrong email or password")
    return TokenResponse(
        access_token=create_access_token(user), role=user.role, branch_id=user.branch_id
    )


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    """Who am I? Handy to check that a token works."""
    return user
