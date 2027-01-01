"""Bounds for `skip` / `limit` query parameters.

SQLite reads a negative LIMIT as "no limit", and an integer past 64 bits raises
OverflowError, so neither may reach a query unchecked.
"""
from typing import Annotated

from fastapi import Query

MAX_PAGE_SIZE = 1000
# Everything one person has attended comes back in one response.
MAX_ATTENDANCE_PAGE_SIZE = 10000

Skip = Annotated[int, Query(ge=0, le=10_000_000)]
Limit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
AttendanceLimit = Annotated[int, Query(ge=1, le=MAX_ATTENDANCE_PAGE_SIZE)]
