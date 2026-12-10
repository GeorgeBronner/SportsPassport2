"""add users.token_version

Revision ID: 5d8e3b1a9c47
Revises: 1c7a62f94269
Create Date: 2026-12-10 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

from sports_passport.db.migration_guards import has_column


# revision identifiers, used by Alembic.
revision = '5d8e3b1a9c47'
down_revision = '1c7a62f94269'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not has_column('users', 'token_version'):
        op.add_column(
            'users',
            sa.Column('token_version', sa.Integer(), server_default=sa.text('0'), nullable=False),
        )


def downgrade() -> None:
    op.drop_column('users', 'token_version')
