# SP2 Open Issues

Known data gaps and defects, discovered while importing the attendance history from
`Bronner Sporting Venues - Raw Sportspassport.csv` (2026-07-15). Each issue lists the
specifics needed to fix it without re-deriving the investigation.

## 1. Attended games that cannot be logged (2)

The attendance-history imports (user_id 2) from
`Bronner Sporting Venues - Raw Sportspassport.csv` (161 rows) and
`Bronner Sporting Venues - Unlogged Events.csv` (69 rows) matched every row to a
game in the DB except these 2, which have no `games` row to attach attendance to:

| # | Date | Game | Venue | Final | Blocker |
|---|------|------|-------|-------|---------|
| 1 | 2015-05-10 | New York City FC @ New York Red Bulls | Red Bull Arena | Red Bulls 2, NYCFC 1 | ~~MLS league not in DB~~ — **resolved 2026-08-01, see 1b** |
| 2 | 2025-03-23 | Tampa Bay Rays @ New York Yankees — **spring training** | George M. Steinbrenner Field | — | No spring-training data — **won't fix, see 1c** |

Row 1 is now logged; **row 2 is permanently deferred (won't fix) — see 1c.**

### 1a. MLB postseason games — **RESOLVED 2026-07-15**

Two attended games were originally blocked here (2003 World Series Game 1 and
2017 ALCS Game 5, both at Yankee Stadium). Retrosheet turned out to publish
postseason gamelogs in the same fixed-field CSV format as the season files
(glws/gllc/gldv/glwc.zip — one all-years file per series type). Added
`MlbAdapter.import_postseason(start_season, end_season)` (wired into
`import_historical`, unit-tested), backfilled 1970–2025 into the live DB —
**1,483 postseason games, 0 errors** — and logged attendance on both games.
Pre-1970 postseason (back to the 1903 World Series) is available in the same
files if regular-season coverage is ever extended earlier.

### 1b. MLS not supported (row 1) — **RESOLVED 2026-08-01**

Seeded an `MLS` league and built `services/adapters/mls.py` on two sources split at
a hard season boundary, then logged attendance for user_id 2 on the game above
(attendance id 238, game id 500952 — NYCFC @ NY Red Bulls 1-2 at Red Bull Arena,
Harrison NJ). See `docs/SP2_data_sources.md` for the source research.

- **2013-present: American Soccer Analysis** (`app.americansocceranalysis.com`,
  free, keyless) is authoritative for teams, venues, games and sync. One request
  per season returns the complete slate, `date_time_utc` is genuinely UTC
  (cross-checked against ESPN), and `stadia` carries latitude/longitude directly —
  the only source in this project that supplies venue coordinates, so the modern
  era needed no hand-built seed.
- **1996-2012: the Kaggle "Major League Soccer Dataset"** (josephvm) fills the
  17 seasons ASA does not reach. Validated against ASA on the 2013-2022 overlap:
  counts match exactly for 2013-2021 and all 3,687 Kaggle rows find an ASA twin
  (2022 is partial in Kaggle — 281 of 489 — since the dataset stops mid-season).
  Of the 3,602 rows left below 2013, one is the 2004 All-Star exhibition, giving
  the 3,601 imported.

Imported **9,333 games (3,601 Kaggle + 5,732 ASA), 33 teams, 75 venues, 0 errors**,
seasons 1996-2026 continuous, **0 venues without coordinates**. Verified against a
pre-import backup (`sports_passport.pre-mls.db`, gitignored): no pre-existing game
or attendance row changed, `integrity_check` and `foreign_key_check` clean.

Three things worth knowing about the result:

- **The Kaggle era is date-only** (`has_time=False`, 3,601 rows). Its `time (utc)`
  column is present on only 73% of rows and, where present, agrees with ASA exactly
  80.6% of the time — the remainder scatters ±30-210 minutes, which is noise, not a
  timezone offset. Its `date` column is the *local* game day, confirmed because
  93.5% of games kicking off 00:00-05:59 UTC carry a Kaggle date one day earlier;
  reading it as UTC would have shifted every late kickoff forward a day, the bug
  class of issues #5 and #7.
- **474 games have no venue** — 453 from 2001-2003, where the Kaggle file carries
  almost none (2002 has zero). ESPN has the identical hole, suggesting a common
  origin, so it is not fixable from either source. Those games are still logged and
  searchable; they just contribute nothing to venue stamps or the map.
- **No upcoming fixtures.** Every ASA game has status `FullTime` — ASA publishes
  results, not schedules. So MLS shows completed games only, unlike CFB/CBB/NHL.
  ESPN does carry MLS fixtures if this ever matters; a rolling ~30-day window would
  be a legitimately non-bulk use of it.

Two limitations accepted rather than fixed, both recorded in `mls.py`'s docstring:

- **Venue aliases key on ASA's current stadium name.** `KAGGLE_VENUE_ALIASES` maps
  e.g. `"Rio Tinto Stadium" -> "America First Field"`, so the next naming-rights
  change makes the target stop matching and a re-import mints a separate `kaggle-`
  row for that building. Keying on a stable physical-venue id would prevent it —
  the way `nhl_arenas.csv` keys on team+era — but neither MLS source publishes one,
  which is exactly why the name is the key.
- **`neutral_site` is always False for 2013+**, because ASA has no such field. The
  Kaggle era detects it from the venue string, where it marks 4 games.

### 1c. MLB spring training (row 2) — **WON'T FIX, permanently deferred 2026-08-10**

- Neither data path covers spring training: Retrosheet game logs are regular season
  only, and the MLB Stats API sync deliberately skips exhibition games —
  `STATSAPI_GAME_TYPES` in `backend/sports_passport/services/adapters/mlb.py` maps
  only `R/F/D/L/W` and drops gameType `S` (spring training).
- **Decision**: spring training will not be added to the passport. It doesn't fit
  the regular-season/postseason model the rest of the app assumes, and only one
  attended game is affected. This closes the "undecided" status permanently —
  don't re-litigate this on the next open-issues pass.
- The technical path, if this is ever revisited: the MLB Stats API schedule
  endpoint does return spring-training games (`gameType=S`), so the fix would be
  adding `"S": "spring"` to `STATSAPI_GAME_TYPES` (plus a `season_type='spring'`
  convention) and fetching the specific dates needed — small "since date" queries
  are compliant; bulk backfill via the Stats API is not (SP2_data_sources.md).
  Spring-training venues (e.g. Steinbrenner Field) would also be new `venues` rows.
- The 2025-03-23 Rays @ Yankees game stays permanently unloggable for user_id 2.

## 2. Can't tell CFB and CBB teams apart in the all-leagues view — **RESOLVED 2026-07-25**

When browsing/searching teams with the league filter set to all leagues, college
football and college basketball teams were indistinguishable: the same school appeared
twice with the same name (e.g. two "Alabama Crimson Tide" entries — one CFB, one CBB)
and nothing in the list indicated which league a given entry belonged to. Noted
2026-07-15.

Partly addressed by the frontend rebuild — omnibox results are grouped under a
league header (`Omnibox.tsx`) and TeamDetail prints the league code — but the
"Your teams" chips on Find and the game rows on My log still showed nothing but
a name and a logo, and a school's CFB and CBB rows often share both.

**Fix**: `TeamBadge` renders a small basketball marker on the bottom-right corner
of the team icon when `leagueCode === 'CBB'`, ringed in `var(--panel)` so it stays
legible over a busy logo. The marker is absolutely positioned inside a wrapper the
size of the badge, so no layout box changes; the slight overhang is kept under the
6px badge-to-name gap used by the tightest rows. Every surface that shows a team
icon goes through `TeamBadge`, so the one change covers Find, the omnibox, My log
and TeamDetail. CFB is left unmarked — it's the default reading of a college team
here, and marking only the exception keeps the lists quiet.

## 3. MLB team naming: "St. Louis Browns" is really the Cardinals — **RESOLVED 2026-07-15**

Fixed in `MLBAdapter.import_teams` (parse era start dates before sorting instead of
lexicographic string sort) and `import_teams` re-run against the live DB. All four
rows below now carry their current-era names (SLN → Cardinals, PHI → Phillies,
CLE → Guardians); the SLA row (the real 1902–1953 Browns) was untouched, and the
full test suite passed (158/158 at the time of this fix; see the PR description
for the current count). "Sacramento Athletics" turned out to be exactly
what Retrosheet's CurrentNames.csv provides for the ATH era — source data, not a bug.

Known nuance of the one-row-per-Retrosheet-code design: a code's games from *all*
eras display under the latest era's name (e.g. 2018 Cleveland games render as
"Guardians"). Era-accurate names would need one team row per era row, which
Retrosheet provides — only worth doing if it ever bothers anyone.

Original write-up follows for reference.

### Symptom

The Cardinals' team row (`teams.id = 173`, `source_team_id = 'SLN'`, `last_season = NULL`)
is named **"St. Louis Browns" / nickname "Browns"** — the franchise's 1882 founding name.
All 8,900+ SLN games across every era display under that name; e.g. the logged
2018-09-28 game at Wrigley Field (game id 300635, Retrosheet id `20180928_SLN_CHN_0`)
renders as "St. Louis Browns @ Chicago Cubs" instead of "St. Louis Cardinals".
The game rows themselves are correct — this is purely a team-name defect.

Note there is *also* a legitimate "St. Louis Browns" row (`teams.id = 135`,
`source_team_id = 'SLA'`, 1902–1953, the AL franchise that became the Orioles).
Any fix must not touch that row.

### Other franchises affected (all `last_season IS NULL` rows checked 2026-07-15)

| teams.id | source_team_id | Current name in DB | Should be |
|----------|----------------|--------------------|-----------|
| 173 | SLN | St. Louis Browns | St. Louis Cardinals |
| 166 | PHI | Philadelphia Quakers | Philadelphia Phillies |
| 144 | CLE | Cleveland Indians | Cleveland Guardians |
| 165 | ATH | Sacramento Athletics | Athletics (verify vs. Retrosheet's city/era data) |

### Root cause

`MLBAdapter.import_teams` (`backend/sports_passport/services/adapters/mlb.py:109`)
picks each team code's "latest" era row by sorting the era rows **lexicographically on a
`M/D/YYYY` date string**:

```python
code_rows.sort(key=lambda r: r[7])  # ascending by start date  <-- string sort, not date sort
latest = code_rows[-1]
```

`"5/2/1882"` (Browns era) sorts *after* `"4/19/1900"` (Cardinals era) because `'5' > '4'`,
so the 1882 era wins and its name is written to the team row. Same mechanism for
PHI (Quakers era starts in May). CLE/ATH should be re-verified after the sort is fixed —
they may have an additional wrinkle (e.g. import ran against older source data).

### Fix

1. Parse `r[7]` to a real date before sorting (e.g. `_parse_mdy(...)`), or sort on
   `(year, month, day)`.
2. Re-run `import_teams` for MLB — `upsert_team` is keyed on `(source, source_team_id)`
   so the existing rows update in place; no game rows change.
3. Verify the four rows above, and confirm era-scoped rows with `last_season` set
   render correctly (they should, since they don't participate in the "latest era" sort).

## 4. Ruff B008: `Depends()` in argument defaults (admin router) — **RESOLVED 2026-08-01**

CodeRabbit's PR #3 review flagged `Depends(get_db)` / `Depends(get_current_admin_user)`
as function-call-in-default-argument (Ruff B008) on the `sync-all` endpoint. Left as-is
at the time: it's the existing pattern across every endpoint in `admin.py` (and the
other routers), not something newly introduced by that PR, so fixing it there alone
would be inconsistent without a codebase-wide pass.

Resolved by configuring the rule rather than rewriting the routers, when ruff was
adopted. `Depends()`-in-defaults *is* FastAPI's dependency-injection design, so the
finding was a false positive on every endpoint in the app — the codebase-wide pass
would have been churn that made the code less idiomatic. `pyproject.toml` now sets
`[tool.ruff.lint.flake8-bugbear] extend-immutable-calls` for `fastapi.Depends`,
`Query`, `Path`, `Body`, `Header`, `File` and `Form`, which silences those callables
specifically while B008 stays on for genuine mutable-default bugs elsewhere.

## 5. CFB (and other late-kickoff) games displaying a day late — **RESOLVED 2026-07-17**

Some games with late US kickoffs (e.g. a 7:30 PM ET Saturday game, which is after
midnight UTC) displayed as the day *after* they were actually played — reported
example: Alabama @ LSU, played Sat 2024-11-09, showing as "Nov 10, 2024".

The DB data was correct (`start_date` for that game is genuinely `2024-11-10
00:30:00` UTC — 7:30 PM ET on Nov 9). Two compounding bugs caused the wrong display:

1. The API serialized naive `datetime` fields (`start_date`, and
   `first_game_date`/`last_game_date` in attendance stats) without a UTC marker
   (e.g. `"2024-11-10T00:30:00"`, no `Z`/offset). Per the JS Date spec, a
   date-time string with no offset is parsed as the *browser's local time*, not
   UTC — so the absolute instant itself was wrong on any client not running in
   the UTC timezone, before timezone-of-display even entered the picture.
2. The frontend then always rendered dates in UTC to avoid rolling back the
   `has_time=false` bulk-imported rows (old Retrosheet MLB data, which only
   carry a naive midnight-UTC date with no real kickoff time) — but UTC is one
   calendar day ahead of the correct US game day for any kickoff after ~7-8 PM
   Eastern.

**Fix**: `naive_utc_isoformat` (`backend/sports_passport/core/serializers.py`)
attaches an explicit UTC offset when serializing these fields, applied via
`field_serializer` on `GameBase`/`GameListResponse.start_date` and
`AttendanceStats.first_game_date`/`last_game_date`. The frontend
(`frontend/src/utils/format.ts`) now renders `has_time=true` games in the
viewer's own local timezone (no explicit `timeZone` override) and keeps
`has_time=false` rows pinned to UTC. Very late West Coast/Hawaii kickoffs that
themselves cross midnight in the viewer's local timezone still show a day late —
**won't fix**, see issue #7's "Known remaining issue".

## 6. `alembic upgrade head` fails from every database state — **RESOLVED 2026-07-23**

Discovered 2026-07-23 while verifying the attendance unique-constraint migration
(`f3a9d4b6c281`) on branch `opencode-fixes-7-23`.

The initial migration `9182bb4bc1d2` ("initial multi-league schema") is an empty
`pass` stub — the schema has only ever been created by
`Base.metadata.create_all()` at import time in `main.py`, with every later
migration `ALTER TABLE`-ing on top of it. That leaves two authorities for one
schema: `create_all` always builds the *current* models, while `alembic_version`
records a history that never created anything. Migrations then fail in both
directions — "no such table" on an empty database, "already exists" on a
populated one.

Reproduced 2026-07-23 by scripted runs against each real state:

| State | Where it exists | Failure |
|---|---|---|
| empty database | fresh deploy / new volume | `no such table: teams` at `9182bb4bc1d2 → b4c9e1f7a2d3` |
| stamped `c8e2f4a6b1d9` | `backend/deploy_sports_passport.db` | `table sync_state already exists` |
| stamped `a7e4c2f1b3d6` | `backend/sports_passport.db` (live dev DB) | `table password_reset_tokens already exists` |
| stamped `e2f5b8c3d4a1` | prior head | `index uq_user_game_attendance already exists` |

- The Dockerfile runs `alembic upgrade head && uvicorn ...`, so a container
  whose database is in any of these states will not start.
- The last row is a regression from this branch's `f3a9d4b6c281`: the index it
  creates is also built by `create_all` from the model's `__table_args__`. It
  survives a first container deploy only because migrations run before uvicorn
  imports `main.py` — ordering luck, not a guarantee.
### Fix applied (2026-07-23)

1. `sports_passport/db/migration_guards.py` — `has_table` / `has_column` /
   `has_index`, introspecting via `sa.inspect(op.get_bind())`. It lives in the
   app package because `backend/alembic/` has no `__init__.py`, so
   `from alembic.guards import ...` would resolve to the installed library.
2. `9182bb4bc1d2` backfilled with the real `create_table` calls for the six
   base tables, as of that revision (no `logo_url`, no venue coordinates, no
   `sync_state`, no `password_reset_tokens`, no attendance unique index).
3. All six later revisions made create-if-absent. Downgrades left unguarded —
   a downgrade is deliberate and should fail loudly.
4. `d1f3a7c9e5b2` corrected: it declared `sync_state.league_id` unique as a
   table constraint, but the model spells it `unique=True, index=True`, i.e. a
   unique index — so a migration-built database did not match a create_all-built
   one. Caught by the new schema-parity test, not by inspection.
5. `create_all()` removed from `main.py`. Alembic now owns the schema outright;
   a fresh database needs `alembic upgrade head` first (Docker already does it).
6. `tests/test_migrations.py` pins convergence from all five known states, that
   a populated database keeps its rows, and that a migration-built schema
   matches the models.
7. **A sixth state, missed on the first pass and found 2026-07-25** (via
   CodeRabbit on PR #6): a database *stamped at `9182bb4bc1d2` with no tables*.
   This is the wreckage the old chain left on every fresh deploy — the empty
   `pass` stub committed and stamped, then `b4c9e1f7a2d3` died at the first
   ALTER. Backfilling the root does not rescue it: Alembic sees such a database
   as already past that revision and restarts at `b4c9e1f7a2d3`, which meets a
   `teams` table nobody created. The table definitions therefore moved to
   `sports_passport/db/base_schema.py`, and `b4c9e1f7a2d3` calls
   `create_base_schema()` before altering anything. The original test matrix
   covered "empty and unstamped" but never "stamped and empty", which is why it
   went unnoticed.

   Note the deliberate boundary: an empty database *manually* stamped at some
   mid-chain revision still fails, and should. That is operator error, and
   silently reconstructing a schema underneath it would hide the mistake rather
   than surface it.
8. Two more drifts caught once the parity check was widened to compare column
   defaults and foreign keys, not just names and types: `sync_state.enabled`
   and `password_reset_tokens.used` carry a `server_default` in their
   migrations that the models never declared. The models now declare it, so
   `create_all` matches both the migrations and every live database — the
   alternative, dropping it from the migrations, would need a SQLite table
   rebuild to change a column default on databases that already have it.

**Applied to the live database** (496,382 games / 237 attendance rows): backed
up first with SQLite's own `.backup` (WAL-safe, unlike `cp`), rehearsed on the
copy, then upgraded `e2f5b8c3d4a1 → f3a9d4b6c281`. Row counts, per-user
attendance, `integrity_check` and `foreign_key_check` all identical afterwards;
the only changes are the version stamp and the new unique index. Backup kept at
`backend/sports_passport.pre-f3a9d4b6c281.db` (gitignored).

## 7. NBA and NFL `start_date` held Eastern, not UTC — **RESOLVED 2026-08-01**

Raised by CodeRabbit on PR #9. `games.start_date` is documented as UTC
(`SP2_plan.md` §3), `core/serializers.py` stamps a UTC offset on it, and the
frontend renders `has_time = true` rows in the viewer's timezone (issue #5).
Two bulk paths broke that contract by writing a naive **US Eastern** wall
clock into the column: the NBA Kaggle `Games.csv` (`gameDate`) and nflverse
(`gameday` + `gametime`). NFL was the wider gap — it was never recorded here,
and `nfl.py`'s docstring described storing Eastern as-is as a deliberate
"good enough" allowance, which stopped being true once issue #5 made the API
assert an explicit UTC offset.

### What the source data actually is

The original write-up assumed the NBA times were *arena-local*. They are not,
and the distinction matters: converting arena-local would have been three
hours wrong for every western venue. Two independent checks, both against the
loaded database:

- Modal tip-off by venue timezone, NBA 1996+: Eastern arenas 19:00/19:30,
  Central 20:00/20:30, Mountain 21:00, Pacific 22:00/22:30 — every zone peaks
  at 7:00–7:30pm *local*, expressed in Eastern. Stable across 1996–2004,
  2005–2014 and 2015–2025.
- NFL west-coast home games cluster at 16:05/16:25, i.e. the 1:05/1:25pm PT
  windows in Eastern.

Confirmed against ESPN on two real rows:

| Game | Stored (before) | ESPN | Stored (after) |
|---|---|---|---|
| `22500795` Pacers @ Wizards (ET venue) | `2026-02-19 19:00` | `2026-02-20T00:00Z` | `2026-02-20 00:00` |
| `22500696` Pistons @ Warriors (PT venue) | `2026-01-30 22:00` | `2026-01-31T03:00Z` | `2026-01-31 03:00` |

The Warriors row is the decisive one: 22:00 is 10:00pm **Eastern**, not
10:00pm Pacific.

### Fix

`services/adapters/local_time.py` — `to_utc(naive, zone=EASTERN)`, using
`zoneinfo` so the DST offset is the one in effect on that date. Applied in
`nfl.py::_parse_start` and `nba.py::_upsert_row`. No per-venue timezone data
is involved, because neither source needs it; the venue timezone column
floated in the original write-up would have been both more work and, for
these two sources, wrong.

`FIRST_SEASON_WITH_REAL_TIMES` also moved 1969 → 1996. The CSV has no real
tip-offs before then: every season 1969–1995 carries one or two distinct
clock values for the *entire year* (almost all 7:00 or 8:00pm), while 1996+
has 20–29 distinct tip-offs a season. Those 26,425 rows now go in with
`has_time = False` at naive midnight, so the UI shows their date and stops
implying a precision the source never had. NBA `has_time = 1` rows therefore
drop 66,319 → 39,894.

Backfill: migration `c4d8e2a1f7b3`, applied to the live database
(496,382 games / 237 attendance rows) after a WAL-safe `.backup` rehearsal;
row counts, attendance, `integrity_check` and `foreign_key_check` all
identical afterwards. Backup at `backend/sports_passport.pre-c4d8e2a1f7b3.db`
(gitignored). The migration is deliberately **not reversible** — the pre-1996
placeholder times it discards are not recoverable.

### Verified effect on what users see

The frontend renders dates only (it has no clock-time formatter at all), so
the check that matters is whether any game's displayed calendar day moved.
Across all 80,820 NBA + NFL rows:

| Viewer timezone | Displayed date changed |
|---|---|
| US Eastern | 14 |
| US Central | 11 |
| US Pacific | 6 |
| Sydney | 28,005 |

All 237 attended games are unchanged in every US zone. The 14 Eastern changes
are all October preseason games played abroad (NBA Global Games) that
genuinely tip between 00:00 and 02:00 ET. The Sydney column is the bug being
fixed: viewers east of UTC were seeing tens of thousands of games on the
wrong day.

NBA's rate of "ET-rendered date differs from the venue-local game day" is now
0.03%, against CBB 0.13% and CFB 0.58% — i.e. in line with the leagues that
were already storing UTC correctly.

### Known remaining issue — **WON'T FIX, permanently deferred 2026-10-06**

The residual is issue #5's unchanged edge case, now shared uniformly by every
league: a game that crosses midnight in the *viewer's* timezone displays on
the following calendar day, because the frontend renders in viewer-local time
and the app has no notion of the venue's local "game day". A late West Coast
game viewed from the East Coast is the common instance; the 14 rows above are
the extreme one. Closing it properly means displaying each game's date in its
*venue's* timezone rather than the viewer's — which is the point at which a
real timezone column on `venues` would earn its keep.

**Decision**: the app will keep rendering in the viewer's timezone. Only a
handful of late games are affected, each by exactly one day, and the fix needs
a timezone on every venue plus a second rendering path. This is closed; don't
re-litigate it on the next open-issues pass.

Two smaller things:

- ~~CFB set `has_time=True` unconditionally where CBB gates on `startTimeTbd`,
  so unscheduled games published CFBD's midnight-ET placeholder as though it
  were a real kickoff.~~ **Fixed 2026-10-06**: `cfb.py` now reads CFBD's
  `startTimeTBD` and parks those games date-only (noon UTC, issue #8) on their
  Eastern game day. 252 of 2026's 888 games are TBD as of that date, and the
  nightly whole-season sync corrects them in place. Only two earlier games
  carry the flag (CFBD ids 401249415 in 2020 and 401643703 in 2024). Nightly sync
  never re-imports those seasons, and the 2024 placeholder showed a day early
  west of Eastern, so migration `1c7a62f94269` fixes both directly.
- NBA seasons 1973 and 1975 have 17 and 24 distinct clock values against 1–2
  for every other pre-1996 season, so the Kaggle source may carry partially
  real times for those two years. They fall below the 1996 cutoff and are
  treated as time-less like the rest.

## 8. Date-only games sat at midnight, one bug away from displaying a day early — **RESOLVED 2026-08-01**

A `has_time=False` row carries a calendar game day and no real kickoff, so its
time-of-day is a storage detail. Midnight was the wrong default for it.

Midnight UTC only ever displayed correctly because the frontend pins
`has_time=False` rows to UTC (`displayTimeZone` in `frontend/src/utils/format.ts`).
That pin is one line, and *every* consumer has to remember it: a new component, a
CSV export, a chart, a third-party reader of the API. Forget it anywhere and
midnight UTC renders as the **previous calendar day** everywhere west of
Greenwich — which is the entire United States. The data was correct; it was
correct by convention rather than by construction, and the convention had no
enforcement.

**Fix**: `local_time.date_only()` parks date-only games at **noon** UTC
(`DATE_ONLY_HOUR = 12`), which lands on the right calendar day for every offset
from UTC-11 through UTC+11. A consumer that forgets the pin now gets the right
answer anyway. The helper is shared, so the choice lives in one place rather than
being restated in each adapter — MLB, NFL, NBA and CBB all call it, and MLS was
built on it.

Migration `a9f2c7e4b8d1` moved every existing date-only row. It cannot change a
displayed date by construction: it only rewrites the time *within* each row's
existing UTC date, and those rows render on that UTC date. Verified against a
pre-migration backup of the live database (496,412 games / 237 attendance rows):

| Check | Result |
|---|---|
| Games whose UTC calendar date changed | **0** |
| Games whose `has_time` changed | **0** |
| `has_time=True` rows whose instant moved | **0** |
| Date-only rows now at `12:00:00` | 206,990 of 206,990 |

Row counts, attendance, `integrity_check` and `foreign_key_check` all identical
afterwards. Backup at `backend/sports_passport.pre-a9f2c7e4b8d1.db` (gitignored).

The downgrade returns every date-only row to midnight uniformly. That is exact
for all but 15 CBB rows, which sat at 17:00 rather than midnight — CBBD noon-ET
placeholders on `startTimeTbd` games. They were never real tip-off times, which
is why those rows are `has_time=False` to begin with.

**Note this does not close issue #5's edge case**, which is about `has_time=True`
rows and is unaffected: a game crossing midnight in the *viewer's* timezone still
displays on the following day. That one is won't-fix — see #7.

---

## 9. NFL team eras: reused abbreviations and single-span coverage — open (cosmetic)

Introduced 2026-08-01 by the NFL 1970–1998 backfill (SP2_plan.md Phase 11), which
adds 7 pre-merger-era team identities alongside the 35 nflverse ones. Both points
are recorded here rather than treated as defects: games are attributed correctly
in every case, and the fixes are schema changes, not adapter changes.

**a. Five abbreviations now appear twice in the NFL.** The pre-1999 era reuses codes
the league later reassigned, so `teams.abbreviation` is no longer unique per league:

| Abbreviation | Historical holder | Modern holder |
|---|---|---|
| `BAL` | Baltimore Colts (1953–83) | Baltimore Ravens |
| `STL` | St. Louis Cardinals (1960–87) | St. Louis Rams |
| `HOU` | Houston Oilers (1960–96) | Houston Texans |
| `TEN` | Tennessee Oilers (1997–98) | Tennessee Titans |
| `LA` | Los Angeles Raiders (1982–94) | Los Angeles Rams |

This is historically accurate — those clubs really did carry those codes — and the
column has no uniqueness constraint, being display-only (`TeamBadge` initials and
the like). The identity key is `teams.source_team_id`, which stays unique; `nfl.py`'s
`_team_lookup` is keyed on it for exactly this reason, and keying it on the
abbreviation instead is the bug this table exists to warn about. The visible
consequence is that a team badge alone no longer disambiguates an era.

**b. A team's era is one `(first_season, last_season)` span, so a club that used one
identity in two separate stretches reads as continuous.** Two cases, both NFL:

- `OAK` — Oakland Raiders, 1970–81 and 1995–2019. The Los Angeles years between
  are carried by their own `LA-RAIDERS` row, so no game is misfiled, but the
  Oakland row claims 1970–2019.
- `CLE` — Cleveland Browns, with the 1996–98 hiatus (the franchise moved to
  Baltimore; the modern Browns are the 1999 revival) shown as unbroken.

Closing this needs a `team_seasons`-style table holding multiple ranges per team,
which no other league currently needs. `nfl.py`'s `import_teams` clamps
`first_season` so it only ever moves earlier — without that, re-importing a range
nflverse owns would silently reset the 31 clubs the backfill widened.

## 10. `alembic check` reports drift on `sync_state` — **RESOLVED 2026-08-10**

Noticed 2026-08-01 while adding ruff/pyright. `uv run alembic check` against a
long-lived local `backend/sports_passport.db` fails with:

```text
Detected removed unique constraint 'uq_sync_state_league' on 'sync_state'
Detected changed index 'ix_sync_state_league_id' on 'sync_state': unique=False to unique=True
```

**This is not a migration/model mismatch, and nothing needs fixing in the code.**
A database built by `alembic upgrade head` matches the models exactly — verified by
running `alembic check` against a freshly migrated file ("No new upgrade operations
detected"), and pinned continuously by `tests/test_migrations.py`.

The two shapes both enforce uniqueness on `league_id`; they differ only in how it is
spelled:

| | `sync_state.league_id` uniqueness |
|---|---|
| Models + migration `d1f3a7c9e5b2` | `CREATE UNIQUE INDEX ix_sync_state_league_id` |
| Old local dev databases | `CONSTRAINT uq_sync_state_league UNIQUE (league_id)` plus a **non**-unique index |

The second form is residue of issue #6: those files were built by the `create_all()`
that used to run at startup, from a model revision that declared the constraint in
`__table_args__`. `d1f3a7c9e5b2` is guarded with `has_table('sync_state')`, so it
returns early on exactly those databases and never restates the index — which is
deliberate (rewriting it would rebuild the table on a live database to no functional
end), and is why the old spelling survives.

Consequences, all minor:

- `alembic check` is not usable as a pre-commit/CI gate until every developer
  database is reset or migrated past this. Use `tests/test_migrations.py` instead —
  it asserts the same property and is not affected.
- `--autogenerate` run against such a database emits a spurious
  drop-constraint/recreate-index pair. Delete it from the generated migration.

To tell which shape a given database has:

```sql
SELECT sql FROM sqlite_master WHERE name = 'ix_sync_state_league_id';
-- "CREATE UNIQUE INDEX ..." = current;  "CREATE INDEX ..." = the old shape
```

To clear it locally, rebuild from migrations (`cd backend && rm sports_passport.db &&
uv run alembic upgrade head`, then re-import). The production volume predates the
`create_all()` removal, so assume it has the old shape until that query says
otherwise — check it there before ever trusting `alembic check` in CI.

### Fix applied (2026-08-10)

Rather than leave this as permanent residue, migration `e7a4c9d2b5f1` normalizes
any database still in the old shape. SQLite can't `ALTER` a table to drop a named
`UNIQUE` constraint in place, so it rebuilds `sync_state` via Alembic batch mode
(`recreate='always'`): reflect the table, drop `uq_sync_state_league`, drop the
non-unique `ix_sync_state_league_id`, recreate it as `unique=True`, copy the data
across, swap the table in. Guarded to no-op on any database already in the current
shape (every database built by `create_all` after issue #6, or by this migration
itself), so it's safe to run everywhere, including fresh databases.

Verified against the live database (a pulled prod copy, 522,182 games / 240
attendance rows / 7 sync_state rows) after a WAL-safe `.backup` rehearsal: row
counts across every table, `integrity_check`, and `foreign_key_check` all
identical before and after; `alembic check` now reports "No new upgrade
operations detected." Backup kept at
`backend/data/sports_passport.pre-sync-state-fix.db` (gitignored).

### Deployed (2026-08-10)

Shipped as PR #17, reviewed by an independent subagent pass (no correctness
issues; a few non-blocking style notes on the downgrade's missing `has_table`
guard and test coverage breadth), merged to `main`.

Merging triggered `deploy-staging.yml` automatically (push-to-`main`, via the
self-hosted runner on the staging host) — confirmed from the container's own
boot log (`Running upgrade a9f2c7e4b8d1 -> e7a4c9d2b5f1`), then independently
re-verified inside the running container: `integrity_check` ok, empty
`foreign_key_check`, `sync_state` rebuilt to the single-unique-index shape,
`alembic check` clean.

`deploy-prod.yml` (manual `workflow_dispatch`) was then run against Oracle.
Same verification, run directly against the production container rather than
inferred from the workflow's own log: migration ran on boot, `integrity_check`
ok, empty `foreign_key_check`, row counts intact and moving forward normally
(522,192 games / 241 attendance rows / 7 sync_state rows — one game and one
attendance row ahead of the pre-deploy snapshot above, from normal sync
activity in between), `sync_state` in the correct shape, `alembic check`
clean, `/health` OK.

Issue closed everywhere — dev, staging, and production now agree on the
schema.

`tests/test_migrations.py::test_upgrade_normalizes_old_sync_state_constraint`
reproduces the old shape by hand (since `create_all` only ever builds the
already-fixed shape, the normal fixture path can't produce it) and pins that the
migration fixes it without touching data.

---

## 11. Every venue sat on its city's centroid, not its own site — **RESOLVED 2026-08-03**

`scripts/geocode_venues.py` geocoded venues by city+state, on the reasoning
stated in its own docstring: *"City-level precision is all the venue map
needs."* That held while the Atlas was a fixed continental overview. It stopped
holding the moment the map learned to zoom (`8-3-26-map-fixes`), because every
venue in a city resolved to one point.

**50 of the 63 attended venues were on a city centroid.** New York was the
worst: both Yankee Stadiums, Citi Field and a Madison Square Garden row all sat
at `40.7127, -74.0060` — City Hall, which is none of them. Chicago and Atlanta
had the same pile. The symptom is invisible at continental scale and obvious at
40x, which is why it survived this long.

The script now geocodes the venue itself. Each name candidate — an alias if we
have one, the name as stored, the name with our own suffixes stripped
(Retrosheet's `Yankee Stadium II`, our `(Norman, OK)`) — is tried against the
city and then against the state alone, and the first hit within
`MAX_DRIFT_KM` (100km) of the city centroid wins.

Three details worth keeping:

- **The state-only tier does more work than the aliases.** Our `city` is the
  postal town, and OSM often files a ground under a different one — Michie
  Stadium is at West Point, which OSM calls Town of Highlands. Dropping the
  city is what resolves those.
- **The distance guard is not optional.** Without a yardstick, the state tier
  will happily answer "Memorial Stadium" with one three states over. The city
  centroid is looked up first precisely so there is something to measure
  against, and it remains the fallback.
- **Re-runs never overwrite a building-level placement.** Only NULL
  coordinates and coordinates that *are* a known city centroid are touched, so
  the hand-verified seed CSVs (`nfl_stadiums`, `nhl_arenas`, `nba_arenas`,
  `mls_stadiums`), the ASA API's building-precise coordinates, and anything
  already resolved by name are all left alone.

  Note this does **not** mean a re-run reports nothing to do. A venue that
  fell back to its city centroid is indistinguishable from one that was never
  tried, so every fallback is re-attempted on each run — `--all` reports ~538
  to place indefinitely. That is by design (a venue OSM gains later will be
  picked up) and costs nothing, since every lookup is already cached and the
  values rewritten are the same ones. Only the attended set converges to
  `0 venue(s) to place`, because all 63 of those resolved by name.

`NAME_ALIASES` covers four buildings OSM files under another name: a
naming-rights era we didn't follow (`High Point Solutions` → SHI,
`Kroger Field` → Commonwealth), an abbreviation of ours
(`DKR-Texas Memorial Stadium`), and one demolished ground — the Georgia Dome,
aliased to the successor built ~200m away on the adjacent site, which is the
convention `venue_seed.py` already documents for demolished grounds.

Result: all 50 placed at building level, 0 city fallbacks. The only attended
venues still sharing coordinates are the three Yankee Stadium rows, which are
genuinely one site (the original stood across the street) and are separated
visually by the map's fan-out.

`--all` was then run over the whole table (1662 venues, ~80 minutes at the
policy's 1 req/sec): **1125 venue-level · 529 city fallback · 8 unresolved**,
and coverage is now 1962/2196 venues with coordinates. The fallbacks are
overwhelmingly small-college grounds OSM has never heard of (Harley Knosher
Bowl, Jahna Field, Gold Mine Gym); they keep the centroid they already had, so
nothing regressed. The attended 63 were untouched by that run and remain
building-level.

**A misspelled city defeats the distance guard.** The guard measures a
candidate against the city centroid, so when the *city* is wrong both are
wrong together and agree. `Orlando City Stadium` was filed under
`Orlanda, FL` and landed at `26.32, -81.69` — southwest Florida, 250km out.
Correcting the city and re-placing it fixed it. Two such typos exist in the
venues table:

| Venue | City as stored | Effect |
|---|---|---|
| Orlando City Stadium | `Orlanda`, FL | 250km misplacement — **fixed at the source, see below** |
| Lambeau Field | `Greenbay`, WI | none; the venue name resolved correctly anyway |

Both come from CFBD's `/venues`, so a re-import used to reintroduce them. There
is no general defence available here: a same-state check wouldn't have caught it
(26.32/-81.69 *is* in Florida).

**Durable fix (2026-10-06).** `venue_seed.CITY_CORRECTIONS` maps
`(city, state)` typos to the real name, and CFB `import_venues` applies it. To
look for others, every CFBD city was compared against the other sources' cities in
the same state. These two are the only typos. The other near-matches are
legitimate (`Saint Louis` / `St. Louis`, `North Easton` / `South Easton`), so
they're left alone. Orlando City Stadium is now in `venue_coordinates.csv`, at
the MLS row's coordinates for the same building (Inter&Co Stadium), so it can't
lose its placement again. Migration `1c7a62f94269` fixes the existing rows,
because the nightly CFB sync never re-reads `/venues`.

A caveat on scope: quality outside the US is visibly poorer, since neither the
name nor the city disambiguates well — `London Stadium` resolved ~13km off and
`Rogers Centre` (Toronto) not at all. None of these are plotted; the Atlas
projection is continental US only.

### Propagating this to staging and production

The result is exported rather than re-derived. `scripts/export_venue_coords.py`
writes the 1432 building-level placements to
`sports_passport/data/seed/venue_coordinates.csv` (72KB, committed, inside the
package so the bind-mount can't shadow it), and
`scripts/load_venue_coords.py` applies them anywhere else. Staging and
production never talk to Nominatim.

Two reasons this is an export rather than "run the script there too":

- **~3,500 throttled requests, over an hour, per environment**, to derive an
  answer we already have and have checked.
- **`geocode_venues.py` would silently do nothing on a fresh environment.**
  Its `needs_placing` guard recognises a city centroid by looking the value up
  in the geocode cache, and that cache lives in the bind-mount volume — not in
  the image. Where the cache is thin, no venue is selected and the run reports
  `0 venue(s) to place` and exits 0. The loader has no such dependency: it
  matches on `(source, source_venue_id)` and assigns unconditionally, so
  "unchanged" genuinely means the database already agrees.

Venues in the file that a target database lacks are counted and reported, not
treated as errors — environments legitimately differ in which imports they have
run. `tests/test_venue_coords.py` pins the two properties that actually break in
production: the CSV resolves from the package rather than the CWD, and matching
is on the natural key rather than the autoincrement `venues.id`, which does not
survive the trip between databases.

**Re-export whenever geocoding is re-run**, or the environments drift apart.

## 12. Ruff UP037 vs. circular model imports (Python 3.14 upgrade) — **RESOLVED 2026-08-09**

The Python 3.14 upgrade (PR #16) mechanically unquoted every `Mapped["ClassName"]`
type annotation across the models — safe under 3.14 for a class that's a real,
already-bound name, which is why ruff (UP037), pyright, and all 357 tests stayed
green. It wasn't safe for the models specifically:
`League`/`Team`/`Game`/`Venue`/`User`/`UserGameAttendance` form a fully-connected
reference cycle (`Game` needs `League`/`Team`/`Venue`/`UserGameAttendance`, `League`
needs `Team`/`Game`, etc.), so every cross-model relationship import in every one of
these files is `TYPE_CHECKING`-only — a real top-level import would be circular.
Caught by an independent code-review subagent's pass over the PR, then verified
directly:

```python
>>> import sports_passport.models.game as g
>>> g.Game.__annotations__
NameError: name 'League' is not defined
```

**Why this passed every check.** SQLAlchemy's `relationship()` resolves its target
from the explicit string argument (`relationship("League", ...)`), never from the
type annotation — so `configure_mappers()` and every ORM operation are unaffected
either way. Python 3.14 (PEP 649) defers evaluating annotations until something
actually asks for them; nothing in this codebase currently calls `get_type_hints()`
or touches a model's `__annotations__`, so the broken reference sat dormant. The
moment anything does — introspection, a future serializer, a debugger — it raises
`NameError`, because `League` was never bound as a real name in `game.py`'s module
namespace (it only exists inside the `if TYPE_CHECKING:` block, which never
executes at runtime).

**Fix**: re-quoted the affected annotations (`Mapped["League"]`, not
`Mapped[League]`) across all seven model files. That reintroduced the UP037
finding ruff had just "fixed" — but scattering `# noqa: UP037` across ~15 lines
was its own mess, so `pyproject.toml`'s `[tool.ruff.lint.per-file-ignores]` now
excludes UP037 for `sports_passport/models/*.py` wholesale, with the reasoning
written once instead of per line. `tests/test_migrations.py` and the full suite
stay green; a standalone check (`ClassName.__annotations__` on every model,
`configure_mappers()`) is not itself pinned by any test — worth adding if this
class of bug recurs.

**Not fixed, and deliberately out of scope**: the actual root cause is that these
one-class-per-file models are circular at all. The clean fix — merging the
interdependent models into a single file, so nothing needs `TYPE_CHECKING` or
quoting — would touch the ~33 files across the codebase that import from
`sports_passport.models.<name>` directly rather than the package root, entirely to
unblock a lint rule. Revisit only if another 3.14-style migration hits the same
wall, or if the models package is restructured for an unrelated reason anyway.

## 13. MLB venues synced under a bare name, no city/state/coordinates — **RESOLVED 2026-09-02**

**Symptom.** An attendance entry at Truist Park (2026-08-28) showed no location. On
production the game pointed at a `venues` row keyed `retrosheet` / `Truist Park` with
null city, state and coordinates, while the same building already existed as
`retrosheet` / `ATL03` ("Suntrust Park", Atlanta GA, geocoded). 13 of the 30 current
parks were in the same state, each carrying 60–75 orphaned 2026 games: Yankee Stadium,
Angel Stadium, Busch Stadium, Truist Park, American Family Field, Daikin Park, loanDepot
park, Oracle Park, Rate Field, Globe Life Field, UNIQLO Field at Dodger Stadium,
T-Mobile Park, Sutter Health Park.

**Root cause.** `sync_recent` learns a venue only from the MLB Stats API, which reports
the park's *current* name and nothing else. City/state come solely from Retrosheet's
`parkcode.txt` during historical backfill and coordinates solely from
`venue_coordinates.csv`, both keyed on the Retrosheet park id — so a synced row only
ever gets a location if the sync bridge maps its name onto that park id. The bridge
matched on normalized name, and Retrosheet lags naming-rights renames by years
(ATL03 is still "Suntrust Park", SEA03 "Safeco Field", SFO03 "AT&T Park", HOU03
"Minute Maid Park", ...). Every miss fell back to a raw-name row, logged nightly as
`MLB sync: venue 'Truist Park' has no active Retrosheet park match`.

**Fix.** `mlb.py` now bridges on the Stats API **venue id** first
(`STATSAPI_VENUE_PARK_IDS`, a hand-verified map of the 30 current parks plus the
temporary/neutral-site parks the backfill has seen), falling back to the name match
only for a venue not in the map. The id never changes with the sign on the building.
No data migration is needed: the existing `_reconcile_legacy_venue` step runs on the
next nightly sync, reassigns every game on a raw-name row onto the park-id row, deletes
the raw row, and renames the canonical row to the current name — so the Truist Park
entry lands on ATL03 with Atlanta GA and coordinates on its own after deploy.

**Follow-up gap — RESOLVED 2026-10-06.** Retrosheet's `parkcode.txt` has no row at
all for six parks: `SAC01` Sutter Health Park, `TAM02` Steinbrenner Field, `MEX02`
Estadio Alfredo Harp Helu, `BST01` Bristol Motor Speedway, `SEO01` Gocheok Sky Dome
and `BIR01` Rickwood Field. They merged onto their park-id rows but had no
city/state/coordinates, and the backfill had named four of them by bare park id.
`data/seed/mlb_parks.csv` now supplies all six, with each coordinate checked
against Nominatim. `mlb.py` falls back to it on the backfill path when
`parkcode.txt` has no row, and applies it on the sync path. `parkcode.txt` stays
authoritative on the backfill path for every park it lists. Migration `1c7a62f94269`
fills the existing rows. That's needed because only SAC01 is still synced nightly. It
also sets their `country`: the model's `"USA"` default had stamped that on Seoul and
Mexico City.

The same migration merges leftover raw-name rows. Syncs before the id bridge had
filed one-off parks under their API name; on the dev DB, for example,
`Estadio Alfredo Harp Helu` and `Journey Bank Ballpark` sat beside MEX02 and WIL02.
`_reconcile_legacy_venue` only merges a park when it is synced again, which these
parks never are, so the migration moves their games onto the park-id row and
deletes the duplicate.

**Still open: Las Vegas Ballpark** (Stats API venue 5355, six Athletics home games
in June 2026). Retrosheet hasn't assigned it a park id yet (`parkcode.txt` only
has `LAS01`, Cashman Field, 1996), so it can't go in `STATSAPI_VENUE_PARK_IDS` or
`mlb_parks.csv` without inventing an id. Until it gets one, it stays a raw-name row
with no location. Once Retrosheet publishes the 2026 game logs, add the id to both.
The raw row then merges the next time the park is synced. If it never is, merge it
with a data migration, the way `1c7a62f94269` does.

## 14. CFB nightly sync permanently stuck in "error" on an untracked opponent — **RESOLVED 2026-09-21**

**Symptom.** Production's `sync_state` row for CFB had `last_status = error` every
night since 2026-08-13, `last_error = "game 401907702: unmatched team Rocky Mountain @
University of Mary"`, and `last_success_at` frozen at that same date — even though the
same nightly run was upserting ~3,600 other games without issue. Found while auditing
prod on 2026-09-21 (`sync_state` queried directly, since neither this error nor CFB's
NBA-adjacent counterpart below ever reached Sentry — see #15's symptom for why).

**Root cause.** `CfbAdapter.import_teams` (`services/adapters/cfb.py`) only ever asked
CFBD for `classification=fbs` and `classification=fcs` teams. CFBD's own **unfiltered**
`/teams` (1,933 schools, verified live against the production API key) already carries
both opponents — `id 2826 "Rocky Mountain"` (`classification: null`) and `id 559
"University of Mary"` (`classification: "ii"`) — because CFBD's game data occasionally
includes an FBS team's Division II/III or NAIA "money game", which `import_season`'s
unmatched-team check (correctly, per its own comment) records rather than silently
drops. Two things made one such game permanent rather than a one-night blip:

1. `sync_recent` re-imports the **entire season** every run (CFBD's `/games` has no
   date filter — already documented in `sync_recent`'s own comment), so the same
   unmatched game reappeared every single night rather than aging out.
2. `run_sync_for_league` (`services/scheduler.py`) marks a league `error` whenever
   `result.errors` is non-empty, and `compute_since` only advances the adaptive lookback
   window after a `success` — so one permanently-unmatched game pinned the window at
   2026-08-13 forever, on top of masking the league's actual (healthy) status.

**Fix.**

1. `import_teams` gained a third best-effort pass over CFBD's unfiltered `/teams`,
   the same pattern already used for the FCS pass — any team not already seen from the
   FBS/FCS pulls is upserted with `classification="other"` as its fallback.
2. Fixed a latent bug the above surfaced: `_upsert_team_row` computed
   `team_data.get("classification", default_classification)` — `dict.get`'s default only
   fires on a *missing* key, and CFBD sends `classification: null` (a present key) for
   an unclassified school, so the fallback never actually applied. Now
   `team_data.get("classification") or default_classification`.
3. `sync_recent` now calls `import_teams()` itself before its season loop, rather than
   relying on a separate historical/admin import to have already seen a given opponent.
   The nightly scheduler only ever calls `sync_recent`, never `import_teams` directly, so
   without this a newly-scheduled money game against a school CFBD hadn't been asked
   about yet would have reproduced this exact bug again under a different school's name.

Regression coverage in `tests/test_cfb_adapter.py`: the classification-default fix
(`TestCfbImportTeams`), `import_season` resolving a below-FCS opponent pulled in by the
catch-all pass, and `sync_recent` resolving one on its own with no prior `import_teams`
call. Full suite (381 tests), `ruff check` and `pyright` all clean.

## 15. NBA sync source dead again — ESPN's hidden scoreboard now Akamai-blocked too — **RESOLVED 2026-09-23**

**Symptom.** Same audit that found #14 above showed NBA's `sync_state` stuck on
`last_status = error` since 2026-08-04, `last_error` a `403 Forbidden` from ESPN's
scoreboard endpoint. Reproduced live, today, with a direct request from **both** the
Oracle production container and the `docker31` staging host:

```text
status 403
<HTML><TITLE>Access Denied</TITLE>...
Reference #18.90f6d517.1790028853.74d90ad7  https://errors.edgesuite.net/...
```

`errors.edgesuite.net` is Akamai's bot-management block page — the identical signature
`nba.py`'s own module docstring already recorded for `stats.nba.com`/`cdn.nba.com`
being abandoned in 2026-08-01. This is the **second** NBA live-data source in a row to
get Akamai-blocked from this project's hosts, and it isn't host-specific (both hosts
hit it), so a header/UA change or a different IP won't fix it — the endpoint itself is
now closed to non-browser traffic from here.

**Why this stayed invisible.** Unlike a raised exception, both this and #14 are
adapter-internal: `nba.py`'s `sync_recent` catches `httpx.HTTPError` per-day and appends
to `result.errors` (`nba.py:486`) rather than re-raising, so nothing reaches
`logger.exception` and nothing reaches Sentry — only `sync_state.last_error` recorded
it. Confirmed via `sentry issue list bronner/sportspassport2-backend` (90d, all
statuses): zero issues mention CFB or NBA; the only issue on file is an unrelated,
already-resolved-itself CBB `ConnectError` blip. Worth knowing generally: a `SyncState`
row going red is currently the *only* signal for either of these — Sentry won't show it.

**Fix — moved hosts, not sources (2026-09-23; open until a prod nightly goes green).**
The block is per-*hostname*, not per-API: `site.api.espn.com` 403s for every client
(verified again from a residential connection with a browser UA, and it hits NHL's
scoreboard there too), but **`site.web.api.espn.com`** serves the identical
`/apis/site/v2/.../scoreboard` payload with a 200 — all 15 games on 2026-04-12, same
`season`/`venue.id`/`status`/competitor shape the parser already reads, with the app's
own `SportsPassport/0.2` UA. So `settings.espn_api_url` now points there and nothing in
`nba.py`'s parsing changed. Override on a host without a deploy via
`ESPN_API_URL=https://site.web.api.espn.com/apis/site/v2/sports`.

The earlier plan to move to TheSportsDB was dropped: its free key truncates
(3 of 15 games for a full slate; `lookup_all_teams` answers with a demo soccer league),
so it was never actually free for this use. Free sources that also answered on
2026-09-23, should this host close too: ESPN's `sports.core.api.espn.com` (same data,
paginated `$ref`s), Yahoo's `api-secure.sports.yahoo.com` scoreboard, theScore's
`api.thescore.com`. Still blocked: `cdn.nba.com`, `stats.nba.com`, Sofascore.

The invisibility is fixed separately and for every league: `run_sync_for_league` now
`logger.error`s whenever an adapter returns a non-empty `result.errors` without
raising, and ERROR-level records reach Sentry through its default logging integration.

**Verified 2026-09-23 after deploy (#23):** `site.web.api.espn.com` returns 200 with all
15 games for 2026-04-12 from inside both the Oracle and `docker31` containers. A manual
`run_sync_for_league(db, "NBA")` on each host went `success` with 0 errors, backfilling
2026-08-02 onward (offseason, so 0 games), and `sync_state` is green on both.

## 16. CFB pulled every NCAA division; nightly sync timing out on Saturdays — **RESOLVED 2026-10-06**

**Symptom.** Two Sentry `ReadTimeout`s from `adapters/cfb.py` in `_get`
(SPORTSPASSPORT2-BACKEND-G 2026-09-27, -H 2026-10-04), both at the 01:00 nightly run
after a college football Saturday. Each one costs that night's whole CFB sync.

**Root cause.** `import_season` sent `division: "fbs"` to CFBD's `/games`. The
parameter is called `classification` (verified against CFBD's OpenAPI spec, 2026-10-04),
and CFBD silently ignores the unknown one, so every season pull returned all NCAA
divisions. 2025: ~3,900 games instead of 934. Combined with the existing whole-season
nightly re-sync (no date filter on `/games`), the response outgrew the 30 s default
read timeout under game-night load. The bug dates from the scaffold (82bd7f9) and the
historical backfill shares `import_season`, so it affected every season.

**Same bug on `/teams`.** `import_teams` asked `/teams` for `classification: "fcs"`, but
`/teams` takes only `conference` and `year`. Live-verified 2026-10-06: with or without
the param it returns the same 1,933 schools (138 `fbs`, 128 `fcs`, 170 `ii`, 246 `iii`,
1,251 `null`). The "FCS" pass therefore upserted every school and defaulted the 1,251
nulls to `fcs`. That is the whole of prod's 1,379 `fcs` tags (1,251 + 128), and it
left #14's catch-all pass with nothing to do.

This also recasts #14 twice over. "Rocky Mountain @ University of Mary" was a D-II/NAIA
game that only arrived because of the ignored `/games` filter, not an FBS money game.
And both schools were already in the ignored-filter "FCS" pull, so what actually fixed
#14 was `sync_recent` calling `import_teams` (its fix item 3), not the catch-all pass.

**Fix.** `classification: "fbs"` on `/games` (live-verified: returns every game with at
least one FBS team, FBS-vs-FCS included, and nothing else) and a 60 s CFB timeout.
`import_teams` now makes one unfiltered `/teams` pull after `/teams/fbs`: each school
keeps CFBD's own classification, and unclassified ones get `other`. Regression tests pin
both requests' parameters, since the mocked `_get` can't notice an ignored filter.

**Prod data audit (read-only, 2026-10-04).** 56,096 CFB games. Compared per season
against CFBD's `classification=fbs` IDs (37 calls): **27,409 games are out of scope**
(2003–2026; 1990–2002 are clean), 28,687 in scope, and no in-scope game is missing.
Attendance rows on the out-of-scope set: **0** (169 CFB attendance rows total).
Team classification can't be used to pick the delete set: it's CFBD's *current*
level, not the game-season's, and on prod it is also wrong (the 1,379 `fcs` tags
above). The first `sync_recent` after deploy re-tags existing rows, because
`upsert_team` overwrites classification.
After cleanup only 269 CFB teams would have games; the rest stay in the team list
because `list_teams` doesn't filter on having games.

**Prod cleanup (2026-10-06).** Fix deployed in #25. With the container stopped and a
`.backup` taken (`data/sports_passport.pre-cfb-cleanup.db`), the same per-season
comparison against CFBD deleted the 27,409 out-of-scope games. The run would have aborted
on any failed fetch or any attendance on the delete set; there was none. `import_teams` then
re-tagged CFB teams to CFBD's own values: 138 `fbs`, 128 `fcs`, 170 `ii`, 246 `iii`,
1,251 `other`. Afterwards: 28,687 CFB games, each season matching CFBD's FBS count; 269
CFB teams with games; integrity and foreign-key checks clean; no orphaned attendance.

---

## 17. CFB games through 2000 displaying a day early — **RESOLVED 2026-12-31**

The 2000 Orange Bowl (Alabama at Michigan, Jan 1) showed as Dec 31, 1999. CFBD has no
kickoff times before the 2001 season and sends the game day as midnight UTC with
`startTimeTBD: false`, so the importer stored a real instant that every US timezone
renders on the previous day. Every CFB game of 1990–2000 was affected.

Saturday 2001-10-20 (51 games) had the same problem, sent as midnight Eastern.

**Fix.** The adapter stores those rows date-only (noon UTC, `has_time=False`), and
migration `a41c9e7d2b60` converts the rows already stored. Seasons from 2001 are
otherwise left alone: there, midnight UTC is a real evening kickoff.

**Prod (2026-12-31).** With the container stopped and a backup taken
(`data/sports_passport.pre-cfb-dates-final.db`), the migration's update was applied to a
copy and uploaded: 7,271 games changed, none moved to another date. `alembic_version` was
left at `5d8e3b1a9c47` because the deployed code predates the migration; it reruns as a
no-op on the next deploy.

**Still open.** A few other 2001+ games carry a midnight-Eastern (04:00/05:00 UTC) time
with `startTimeTBD: false`. Some are real late kickoffs out west, so they are left alone.
