"""Bounds on `skip` / `limit` across the list endpoints."""
import pytest

from sports_passport.core.pagination import MAX_ATTENDANCE_PAGE_SIZE, MAX_PAGE_SIZE

ROUTES = [
    ("/api/games/", MAX_PAGE_SIZE),
    ("/api/games/search/?q=al", MAX_PAGE_SIZE),
    ("/api/games/team/{team_id}", MAX_PAGE_SIZE),
    ("/api/teams/", MAX_PAGE_SIZE),
    ("/api/admin/users", MAX_PAGE_SIZE),
    ("/api/attendance/", MAX_ATTENDANCE_PAGE_SIZE),
]


@pytest.mark.parametrize(("route", "maximum"), ROUTES)
def test_skip_and_limit_are_bounded(client, admin_headers, sample_teams, route, maximum):
    url = route.format(team_id=sample_teams[0].id)

    def get(**params):
        # Merged by hand: passing params= would replace a query already in the URL.
        query = "&".join(f"{k}={v}" for k, v in params.items())
        separator = "&" if "?" in url else "?"
        return client.get(f"{url}{separator}{query}", headers=admin_headers).status_code

    assert get(limit=1) == 200
    assert get(limit=maximum) == 200
    for bad in (-1, 0, maximum + 1, 10**20):
        assert get(limit=bad) == 422, f"limit={bad}"
    for bad in (-1, 10**20):
        assert get(skip=bad) == 422, f"skip={bad}"
