"""
Tests for change-password and forgot/reset-password endpoints.
"""
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import requests
from sqlalchemy import text

from sports_passport.core.config import settings
from sports_passport.core.security import create_access_token
from sports_passport.models.password_reset_token import PasswordResetToken
from sports_passport.routers.password_reset import _hash_token
from sports_passport.services.email import send_password_changed_email, send_reset_email
from tests.conftest import TestingSessionLocal


class TestChangePassword:
    """Tests for PUT /api/auth/password."""

    def test_change_password_success(self, client, test_user, auth_headers):
        response = client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "newpassword456"},
            headers=auth_headers,
        )
        assert response.status_code == 200

        # New password works, old one no longer does
        login = client.post(
            "/api/auth/login",
            data={"username": test_user.email, "password": "newpassword456"},
        )
        assert login.status_code == 200

        old_login = client.post(
            "/api/auth/login",
            data={"username": test_user.email, "password": "testpassword123"},
        )
        assert old_login.status_code == 401

    def test_change_password_revokes_old_tokens(self, client, auth_headers):
        response = client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "newpassword456"},
            headers=auth_headers,
        )
        new_headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

        assert client.get("/api/auth/me", headers=auth_headers).status_code == 401
        assert client.get("/api/auth/me", headers=new_headers).status_code == 200

    def test_login_after_change_issues_a_working_token(self, client, test_user, auth_headers):
        client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "newpassword456"},
            headers=auth_headers,
        )
        login = client.post(
            "/api/auth/login",
            data={"username": test_user.email, "password": "newpassword456"},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert client.get("/api/auth/me", headers=headers).status_code == 200

    def test_change_password_kills_outstanding_reset_link(
        self, client, test_user, auth_headers, db_session
    ):
        client.post("/api/auth/forgot-password", json={"email": test_user.email})
        assert db_session.query(PasswordResetToken).count() == 1

        client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "newpassword456"},
            headers=auth_headers,
        )
        assert db_session.query(PasswordResetToken).count() == 0

    def test_change_password_loses_to_a_concurrent_reset(
        self, client, test_user, auth_headers, db_session
    ):
        """The session is revoked after authentication but before the write."""
        original_hash = test_user.password_hash

        def revoke_while_hashing(_password):
            db_session.execute(text("UPDATE users SET token_version = token_version + 1"))
            db_session.commit()
            return "attacker-hash"

        with patch("sports_passport.routers.auth.get_password_hash", revoke_while_hashing):
            response = client.put(
                "/api/auth/password",
                json={"current_password": "testpassword123", "new_password": "newpassword456"},
                headers=auth_headers,
            )

        assert response.status_code == 401
        db_session.refresh(test_user)
        assert test_user.password_hash == original_hash

    def test_change_password_sends_notice(self, client, test_user, auth_headers):
        with patch("sports_passport.routers.auth.send_password_changed_email") as send:
            client.put(
                "/api/auth/password",
                json={"current_password": "testpassword123", "new_password": "newpassword456"},
                headers=auth_headers,
            )
        send.assert_called_once_with(test_user.email)

    def test_token_without_version_claim_still_works(self, client, test_user):
        """Logins issued before the deploy must survive it."""
        token = create_access_token(data={"sub": test_user.email})
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200

    def test_change_password_wrong_current_password(self, client, auth_headers):
        response = client.put(
            "/api/auth/password",
            json={"current_password": "wrongpassword", "new_password": "newpassword456"},
            headers=auth_headers,
        )
        assert response.status_code == 401

    def test_change_password_too_short(self, client, auth_headers):
        response = client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "short"},
            headers=auth_headers,
        )
        assert response.status_code == 422

    def test_change_password_requires_auth(self, client):
        response = client.put(
            "/api/auth/password",
            json={"current_password": "testpassword123", "new_password": "newpassword456"},
        )
        assert response.status_code == 401


class TestForgotPassword:
    """Tests for POST /api/auth/forgot-password."""

    def test_forgot_password_existing_email_creates_token(self, client, test_user, db_session):
        response = client.post("/api/auth/forgot-password", json={"email": test_user.email})
        assert response.status_code == 200

        tokens = (
            db_session.query(PasswordResetToken)
            .filter(PasswordResetToken.user_id == test_user.id)
            .all()
        )
        assert len(tokens) == 1
        assert tokens[0].used is False

    def test_forgot_password_ignores_case(self, client, test_user, db_session):
        client.post("/api/auth/forgot-password", json={"email": test_user.email.upper()})
        assert db_session.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == test_user.id
        ).count() == 1

    def test_forgot_password_unknown_email_no_token(self, client, db_session):
        response = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        assert response.status_code == 200
        assert db_session.query(PasswordResetToken).count() == 0

    def test_forgot_password_invalidates_previous_token(self, client, test_user, db_session):
        client.post("/api/auth/forgot-password", json={"email": test_user.email})
        client.post("/api/auth/forgot-password", json={"email": test_user.email})

        tokens = (
            db_session.query(PasswordResetToken)
            .filter(PasswordResetToken.user_id == test_user.id)
            .all()
        )
        assert len(tokens) == 1


class TestForgotPasswordDelivery:
    def test_handler_only_schedules_the_work(self, client, test_user):
        """Account lookup and send stay out of the request, so timing says nothing."""
        with patch("sports_passport.routers.password_reset._issue_reset_token") as task:
            for email in (test_user.email, "nobody@example.com"):
                assert client.post(
                    "/api/auth/forgot-password", json={"email": email}
                ).status_code == 200
        assert [c.args for c in task.call_args_list] == [
            (test_user.email,),
            ("nobody@example.com",),
        ]

    def test_token_is_committed_before_the_send(self, client, test_user, db_session):
        """No write transaction may be open while waiting on the mail server."""
        open_during_send = []
        task_session = TestingSessionLocal()

        with (
            patch(
                "sports_passport.routers.password_reset.SessionLocal",
                return_value=task_session,
            ),
            patch(
                "sports_passport.routers.password_reset.send_reset_email",
                side_effect=lambda **_: open_during_send.append(task_session.in_transaction()),
            ),
        ):
            client.post("/api/auth/forgot-password", json={"email": test_user.email})

        assert open_during_send == [False]

    def test_failed_send_tolerates_an_already_deleted_token(
        self, client, test_user, db_session
    ):
        """A password change can remove the token while the send is still hanging."""

        def delete_then_fail(**_):
            db_session.query(PasswordResetToken).delete()
            db_session.commit()
            raise requests.Timeout("slow")

        with patch(
            "sports_passport.routers.password_reset.send_reset_email",
            side_effect=delete_then_fail,
        ):
            response = client.post("/api/auth/forgot-password", json={"email": test_user.email})

        assert response.status_code == 200
        assert db_session.query(PasswordResetToken).count() == 0

    def test_network_failure_discards_the_token(self, client, test_user, db_session):
        with patch(
            "sports_passport.routers.password_reset.send_reset_email",
            side_effect=requests.ConnectionError("down"),
        ):
            response = client.post("/api/auth/forgot-password", json={"email": test_user.email})

        assert response.status_code == 200
        assert db_session.query(PasswordResetToken).count() == 0


class TestResetEmails:
    def test_emails_carry_nothing_the_registrant_typed(self, monkeypatch):
        """Anyone can register any address, so the name must not reach the mail."""
        monkeypatch.setattr(settings, "mailtrap_api_key", "test-key")
        with patch("sports_passport.services.email.mt.MailtrapClient") as mailtrap:
            send_reset_email("a@example.com", "https://app.example/reset")
            send_password_changed_email("a@example.com")

        sent = [call.args[0] for call in mailtrap.return_value.send.call_args_list]
        assert len(sent) == 2
        for mail in sent:
            assert mail.to[0].name is None
            assert mail.text.startswith("Hi,")


class TestResetPassword:
    """Tests for POST /api/auth/reset-password."""

    def _create_token(self, db_session, user, *, used=False, expired=False):
        raw_token = "raw-test-token"
        expires_at = datetime.now(UTC) + (
            timedelta(minutes=-5) if expired else timedelta(minutes=15)
        )
        token = PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_token(raw_token),
            expires_at=expires_at,
            used=used,
        )
        db_session.add(token)
        db_session.commit()
        return raw_token

    def test_reset_password_success(self, client, test_user, db_session):
        raw_token = self._create_token(db_session, test_user)

        response = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "brandnewpassword"},
        )
        assert response.status_code == 200

        login = client.post(
            "/api/auth/login",
            data={"username": test_user.email, "password": "brandnewpassword"},
        )
        assert login.status_code == 200

        token = db_session.query(PasswordResetToken).filter(PasswordResetToken.user_id == test_user.id).first()
        assert token.used is True

    def test_reset_password_revokes_tokens_and_sends_notice(
        self, client, test_user, db_session, auth_headers
    ):
        raw_token = self._create_token(db_session, test_user)

        with patch(
            "sports_passport.routers.password_reset.send_password_changed_email"
        ) as send:
            client.post(
                "/api/auth/reset-password",
                json={"token": raw_token, "new_password": "brandnewpassword"},
            )

        assert client.get("/api/auth/me", headers=auth_headers).status_code == 401
        send.assert_called_once_with(test_user.email)

    def test_reset_password_expired_token(self, client, test_user, db_session):
        raw_token = self._create_token(db_session, test_user, expired=True)

        response = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "brandnewpassword"},
        )
        assert response.status_code == 400

    def test_reset_password_used_token(self, client, test_user, db_session):
        raw_token = self._create_token(db_session, test_user, used=True)

        response = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "brandnewpassword"},
        )
        assert response.status_code == 400

    def test_reset_password_invalid_token(self, client):
        response = client.post(
            "/api/auth/reset-password",
            json={"token": "not-a-real-token", "new_password": "brandnewpassword"},
        )
        assert response.status_code == 400

    def test_reset_password_rejects_token_that_expires_before_the_claim(
        self, client, test_user, db_session
    ):
        """The initial SELECT and the atomic claim UPDATE both check expiry
        against a freshly-taken timestamp — a token that was still valid at
        the SELECT but expires before the claim (e.g. during password
        hashing) must not be honored."""
        raw_token = self._create_token(db_session, test_user)
        token = db_session.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == test_user.id
        ).first()

        select_time = token.expires_at - timedelta(milliseconds=1)
        claim_time = token.expires_at + timedelta(milliseconds=1)
        with patch("sports_passport.routers.password_reset.datetime") as mock_datetime:
            mock_datetime.now.side_effect = [select_time, claim_time]
            response = client.post(
                "/api/auth/reset-password",
                json={"token": raw_token, "new_password": "brandnewpassword"},
            )

        assert response.status_code == 400
        db_session.refresh(token)
        assert token.used is False

    def test_reset_password_rejects_second_redemption(self, client, test_user, db_session):
        """The token claim is an atomic UPDATE...WHERE used=false, not a
        read-then-later-write — a second request with the same token must be
        rejected even though the first request's read-side check would also
        have passed for it (guards the fix for the check-then-use race)."""
        raw_token = self._create_token(db_session, test_user)

        first = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "brandnewpassword"},
        )
        assert first.status_code == 200

        second = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "anotherpassword"},
        )
        assert second.status_code == 400

    def test_reset_password_too_short(self, client, test_user, db_session):
        raw_token = self._create_token(db_session, test_user)

        response = client.post(
            "/api/auth/reset-password",
            json={"token": raw_token, "new_password": "short"},
        )
        assert response.status_code == 422
