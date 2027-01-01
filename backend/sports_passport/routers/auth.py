from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from sports_passport.core.dependencies import get_current_user
from sports_passport.core.limiter import limiter
from sports_passport.core.security import (
    create_access_token,
    get_password_hash,
    validate_password,
    verify_password,
)
from sports_passport.core.users import email_is_registered, find_user_by_email
from sports_passport.db.database import get_db
from sports_passport.models.password_reset_token import PasswordResetToken
from sports_passport.models.user import User
from sports_passport.schemas.user import ChangePasswordRequest, Token, UserCreate, UserResponse
from sports_passport.services.email import send_password_changed_email

router = APIRouter(prefix="/api/auth", tags=["authentication"])

# Checked when no account matches, so that login takes as long as it does for a
# real one and response time doesn't reveal which emails are registered.
_NO_USER_HASH = get_password_hash("no such user")


def _issue_token(email: str, version: int) -> dict[str, str]:
    access_token = create_access_token(data={"sub": email, "ver": version})
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def register(request: Request, user_data: UserCreate, db: Session = Depends(get_db)):
    """Register a new user.

    Rate-limited per client IP: "Email already registered" would otherwise let
    anyone test a list of addresses for accounts.
    """
    validate_password(user_data.password)

    # Check if user already exists
    if email_is_registered(db, user_data.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Create new user
    hashed_password = get_password_hash(user_data.password)
    new_user = User(
        email=user_data.email.lower(),
        password_hash=hashed_password,
        full_name=user_data.full_name,
        is_admin=False  # First user can be manually set to admin in DB
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@router.post("/login", response_model=Token)
@limiter.limit("10/minute")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
):
    """Login and get access token.

    Rate-limited per client IP: without it every registered account is open to
    unthrottled password guessing.
    """
    # Find user by email
    user = find_user_by_email(db, form_data.username)

    password_ok = verify_password(
        form_data.password, user.password_hash if user else _NO_USER_HASH
    )
    if not user or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Create access token
    return _issue_token(user.email, user.token_version)


@router.get("/me", response_model=UserResponse)
def get_current_user_info(current_user: User = Depends(get_current_user)):
    """Get current user information"""
    return current_user


@router.put("/password", response_model=Token)
def change_password(
    body: ChangePasswordRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change the current user's password.

    Signs out every other session. The caller gets a fresh token to stay in.
    """
    if not verify_password(body.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )
    validate_password(body.new_password)

    version = current_user.token_version
    password_hash = get_password_hash(body.new_password)

    # Write only if nothing has revoked this session since it was authenticated:
    # a reset that lands while we're hashing must not be overwritten.
    updated = (
        db.query(User)
        .filter(User.id == current_user.id, User.token_version == version)
        .update(
            {User.password_hash: password_hash, User.token_version: version + 1},
            synchronize_session=False,
        )
    )
    if updated == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )
    # A reset link requested before this change must not be able to undo it.
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == current_user.id,
        PasswordResetToken.used == False,  # noqa: E712
    ).delete()
    # Read before committing: reading afterwards reloads the row, and the session
    # would then hold a connection for as long as the email takes to send.
    email = current_user.email
    db.commit()
    background_tasks.add_task(send_password_changed_email, email)
    return _issue_token(email, version + 1)
