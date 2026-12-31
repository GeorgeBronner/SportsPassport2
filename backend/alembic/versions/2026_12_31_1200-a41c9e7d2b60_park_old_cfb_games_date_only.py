"""park pre-2001 CFB games as date-only

CFBD gives no kickoff time through 2000, only the game day as midnight UTC, which
was stored as a real time and displayed a day early. 2001-10-20 has the same
problem with midnight Eastern (open_issues.md #17).

Revision ID: a41c9e7d2b60
Revises: 5d8e3b1a9c47
Create Date: 2026-12-31 12:00:00.000000

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'a41c9e7d2b60'
down_revision = '5d8e3b1a9c47'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE games
        SET start_date = date(start_date) || ' 12:00:00.000000', has_time = 0
        WHERE source = 'cfbd' AND has_time = 1
          AND ((season <= 2000 AND time(start_date) = '00:00:00')
               OR datetime(start_date) = '2001-10-20 04:00:00')
        """
    )


def downgrade() -> None:
    # The rows are indistinguishable from other date-only games afterwards, and
    # restoring midnight would only restore the bug.
    pass
