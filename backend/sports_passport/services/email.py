"""Account emails, sent through Mailtrap.

Callers run these as background tasks, after the response has gone out.
"""
import html
import logging

import mailtrap as mt
import requests
import sentry_sdk

from sports_passport.core.config import settings

logger = logging.getLogger(__name__)

# The Mailtrap client lets network failures through as plain requests errors.
SEND_ERRORS = (mt.AuthorizationError, mt.APIError, requests.RequestException)


def _send(
    to_email: str, to_name: str, subject: str, text: str, body_html: str, category: str
) -> None:
    client = mt.MailtrapClient(token=settings.mailtrap_api_key)
    client.send(
        mt.Mail(
            sender=mt.Address(email=settings.from_email, name=settings.from_name),
            to=[mt.Address(email=to_email, name=to_name)],
            subject=subject,
            text=text,
            html=body_html,
            category=category,
        )
    )


def send_reset_email(to_email: str, to_name: str, reset_url: str) -> None:
    if not settings.mailtrap_api_key:
        # The URL carries the raw token, which authorizes a reset until it expires,
        # so it reaches the log only under DEBUG — where the developer has no other
        # way to get at it, the token being stored hashed. A key left unset in
        # production must not leave live reset links sitting in the log stream.
        if settings.debug:
            logger.warning(
                "MAILTRAP_API_KEY not set — skipping email send for %s. Link: %s",
                to_email,
                reset_url,
            )
        else:
            logger.warning(
                "MAILTRAP_API_KEY not set — skipping password reset email for %s", to_email
            )
        return

    _send(
        to_email,
        to_name,
        subject="Reset your Sports Passport password",
        text=(
            f"Hi {to_name},\n\n"
            "We received a request to reset your Sports Passport password.\n\n"
            f"Click the link below to set a new password "
            f"(valid for {settings.password_reset_token_expiry_minutes} minutes):\n\n"
            f"{reset_url}\n\n"
            "If you didn't request this, you can safely ignore this email.\n\n"
            "— The Sports Passport Team"
        ),
        # The name is whatever was typed at registration, by anyone, for any
        # address, so it must not be able to add markup to our mail.
        body_html=(
            f"<p>Hi {html.escape(to_name)},</p>"
            "<p>We received a request to reset your Sports Passport password.</p>"
            f"<p><a href=\"{reset_url}\">Reset my password</a></p>"
            f"<p>This link is valid for {settings.password_reset_token_expiry_minutes} minutes. "
            "If you didn't request this, ignore this email.</p>"
            "<p>— The Sports Passport Team</p>"
        ),
        category="Password Reset",
    )
    logger.info("Password reset email sent to %s", to_email)


def send_password_changed_email(to_email: str, to_name: str) -> None:
    """Tell the account owner their password changed.

    The password is already saved by now, so a send failure is only reported.
    """
    if not settings.mailtrap_api_key:
        logger.warning(
            "MAILTRAP_API_KEY not set — skipping password changed email for %s", to_email
        )
        return

    forgot_url = f"{settings.app_base_url}/forgot-password"
    try:
        _send(
            to_email,
            to_name,
            subject="Your Sports Passport password was changed",
            text=(
                f"Hi {to_name},\n\n"
                "The password for your Sports Passport account was just changed.\n\n"
                "If this wasn't you, reset your password now:\n\n"
                f"{forgot_url}\n\n"
                "— The Sports Passport Team"
            ),
            body_html=(
                f"<p>Hi {html.escape(to_name)},</p>"
                "<p>The password for your Sports Passport account was just changed.</p>"
                f"<p>If this wasn't you, <a href=\"{forgot_url}\">reset your password now</a>.</p>"
                "<p>— The Sports Passport Team</p>"
            ),
            category="Password Changed",
        )
    except SEND_ERRORS as e:
        logger.error("Password changed email failed for %s: %s", to_email, e)
        sentry_sdk.capture_exception(e)
        return
    logger.info("Password changed email sent to %s", to_email)
