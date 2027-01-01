import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta

import sentry_sdk
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from sports_passport.core.config import settings
from sports_passport.core.limiter import limiter
from sports_passport.core.security import get_password_hash, validate_password
from sports_passport.core.users import find_user_by_email
from sports_passport.db.database import SessionLocal, get_db
from sports_passport.models.password_reset_token import PasswordResetToken
from sports_passport.models.user import User
from sports_passport.schemas.user import ForgotPasswordRequest, ResetPasswordRequest
from sports_passport.services.email import (
    SEND_ERRORS,
    send_password_changed_email,
    send_reset_email,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["authentication"])


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_reset_token(email: str) -> None:
    """Create a reset token for the account, if there is one, and email the link."""
    with SessionLocal() as db:
        user = find_user_by_email(db, email)
        if not user:
            return

        # Invalidate any existing unused tokens for this user
        db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used == False,  # noqa: E712
        ).delete()

        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        expires_at = datetime.now(UTC) + timedelta(
            minutes=settings.password_reset_token_expiry_minutes
        )

        # Read before committing, which would expire them and reopen a transaction.
        user_id, to_email = user.id, user.email

        db.add(PasswordResetToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at))
        # Commit before sending: an open transaction holds SQLite's write lock,
        # so a slow send would stall every other write in the app — and that
        # stall would reveal that the account exists.
        db.commit()

        reset_url = f"{settings.app_base_url}/reset-password?token={raw_token}"
        try:
            send_reset_email(to_email=to_email, reset_url=reset_url)
            logger.info("Password reset requested for user_id=%s", user_id)
        except SEND_ERRORS as e:
            # The response has already gone out, so the user only learns the
            # mail never arrived. Report to Sentry so the failure reaches an
            # admin instead of dying in the container logs.
            logger.error("Password reset email failed for user_id=%s: %s", user_id, e)
            sentry_sdk.capture_exception(e)
            # Nobody received this link, so don't leave it redeemable. Delete by
            # query: a newer request or a password change may have removed it
            # while we were waiting on the mail server.
            db.query(PasswordResetToken).filter(
                PasswordResetToken.token_hash == token_hash
            ).delete()
            db.commit()


@router.post("/forgot-password", status_code=status.HTTP_200_OK)
@limiter.limit("5/minute")
def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
):
    # Same response, and the same work before it, whether or not the account
    # exists. Looking it up and sending mail here would let response time give
    # that away.
    background_tasks.add_task(_issue_reset_token, body.email)
    return {"message": "If that email is registered, a reset link has been sent."}


@router.post("/reset-password", status_code=status.HTTP_200_OK)
@limiter.limit("10/minute")
def reset_password(
    request: Request,
    body: ResetPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    token_hash = _hash_token(body.token)
    now = datetime.now(UTC)

    reset_token = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used == False,  # noqa: E712
            PasswordResetToken.expires_at > now,
        )
        .first()
    )

    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset link.",
        )

    validate_password(body.new_password)

    user = db.query(User).filter(User.id == reset_token.user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset link.",
        )

    # Atomically claim the token: the initial SELECT above only checked it was
    # unused and unexpired, and two concurrent requests bearing the same raw
    # token could both pass that check before either commits — or the token
    # could expire during validate_password/get_password_hash, in between.
    # This UPDATE...WHERE (re-checking both conditions against a freshly-taken
    # timestamp) is the actual point of no return — only the request whose row
    # it affects may proceed to change the password.
    claim_time = datetime.now(UTC)
    claimed = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.id == reset_token.id,
            PasswordResetToken.used == False,  # noqa: E712
            PasswordResetToken.expires_at > claim_time,
        )
        # Default synchronize_session='auto' re-evaluates this filter in
        # Python against already-loaded objects to keep the session's
        # identity map current — but SQLite hands back a naive datetime for
        # expires_at regardless of the column's DateTime(timezone=True), so
        # comparing it against the tz-aware claim_time above raises. Nothing
        # reads reset_token.used again after this call, so there's nothing
        # for that sync to do anyway.
        .update({"used": True}, synchronize_session=False)
    )
    if claimed == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset link.",
        )

    user.password_hash = get_password_hash(body.new_password)
    user.token_version = User.token_version + 1  # sign out every session
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used == False,  # noqa: E712
    ).delete(synchronize_session=False)
    # Read before committing: reading afterwards reloads the row, and the session
    # would then hold a connection for as long as the email takes to send.
    user_id, to_email = user.id, user.email
    db.commit()
    background_tasks.add_task(send_password_changed_email, to_email)

    logger.info("Password reset completed for user_id=%s", user_id)
    return {"message": "Password updated successfully."}
