"""
Tests for app-level behaviour: health check, routing fallbacks, CORS config.
"""
from unittest.mock import patch

import pytest
from sqlalchemy.exc import OperationalError

from sports_passport.core.config import settings
from sports_passport.core.queries import contains_pattern


class TestHealthCheck:
    def test_health_ok(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "healthy"}

    def test_health_reports_unhealthy_when_db_unreachable(self, client):
        """Docker restarts on repeated failures, so a process that can't reach
        its database must not report itself healthy."""
        with patch("sports_passport.main.SessionLocal") as mock_session:
            mock_session.return_value.__enter__.return_value.execute.side_effect = (
                OperationalError("SELECT 1", {}, Exception("no such database"))
            )
            response = client.get("/health")
        assert response.status_code == 503


class TestApiRouting:
    def test_unknown_api_path_returns_404(self, client):
        """An unmatched /api route is a broken route, not a client-side one —
        it must not fall through to the SPA shell."""
        response = client.get("/api/definitely-not-a-route")
        assert response.status_code == 404
        assert "text/html" not in response.headers.get("content-type", "")

    def test_bare_api_path_returns_404(self, client):
        """"/api" with nothing after it is no more a client-side route than
        "/api/x" — the prefix check has to cover it too."""
        response = client.get("/api")
        assert response.status_code == 404
        assert "text/html" not in response.headers.get("content-type", "")


class TestCorsConfig:
    def test_cors_origins_are_explicit(self):
        """"*" plus allow_credentials lets any origin make credentialed calls."""
        assert "*" not in settings.cors_origin_list
        assert settings.cors_origin_list

    def test_wildcard_origin_is_rejected_at_config_load(self):
        """A wildcard must fail startup, not be honoured. Configuring it is
        the one way this app could hand any site credentialed API access."""
        import pytest
        from pydantic import ValidationError

        from sports_passport.core.config import Settings

        with pytest.raises(ValidationError):
            Settings(secret_key="x", cors_origins="*")
        with pytest.raises(ValidationError):
            Settings(secret_key="x", cors_origins="http://ok.example, *")

    def test_explicit_origins_still_load(self):
        from sports_passport.core.config import Settings

        s = Settings(secret_key="x", cors_origins="http://a.example, http://b.example")
        assert s.cors_origin_list == ["http://a.example", "http://b.example"]


class TestApiDocs:
    @pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
    def test_docs_are_not_served_by_default(self, client, path):
        """The SPA catch-all may answer these paths, so check what comes back
        rather than the status code."""
        body = client.get(path).text
        assert "swagger-ui" not in body
        assert "redoc" not in body.lower()
        assert '"openapi"' not in body


class TestMetricsEndpoint:
    def test_metrics_requires_auth(self, client):
        response = client.get("/metrics")
        assert response.status_code == 401

    def test_metrics_rejects_non_admin(self, client, auth_headers):
        response = client.get("/metrics", headers=auth_headers)
        assert response.status_code == 403

    def test_metrics_allows_admin(self, client, admin_headers):
        response = client.get("/metrics", headers=admin_headers)
        assert response.status_code == 200


class TestMetricsScrapeToken:
    def test_valid_token_allowed(self, client, monkeypatch):
        from sports_passport.core.config import settings

        monkeypatch.setattr(settings, "metrics_token", "scrape-token")
        response = client.get("/metrics", headers={"Authorization": "Bearer scrape-token"})
        assert response.status_code == 200

    def test_wrong_token_rejected(self, client, monkeypatch):
        from sports_passport.core.config import settings

        monkeypatch.setattr(settings, "metrics_token", "scrape-token")
        response = client.get("/metrics", headers={"Authorization": "Bearer nope"})
        assert response.status_code == 401

    def test_unset_token_not_accepted_as_empty(self, client, monkeypatch):
        from sports_passport.core.config import settings

        monkeypatch.setattr(settings, "metrics_token", "")
        response = client.get("/metrics", headers={"Authorization": "Bearer "})
        assert response.status_code == 401


class TestLikePattern:
    def test_wildcards_are_escaped(self):
        assert contains_pattern("100%") == "%100\\%%"
        assert contains_pattern("a_b") == "%a\\_b%"
        assert contains_pattern("back\\slash") == "%back\\\\slash%"

    def test_plain_term_unchanged(self):
        assert contains_pattern("Alabama") == "%Alabama%"
