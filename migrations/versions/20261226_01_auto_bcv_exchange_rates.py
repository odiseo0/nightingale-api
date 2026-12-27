"""Allow automatic system-fetched BCV exchange rates without an operator actor.

Revision ID: 20261226_01
Revises: 20261223_04
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_01"
down_revision = "20261223_04"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "bcv_exchange_rates",
        "registered_by",
        existing_type=sa.UUID(),
        nullable=True,
        schema="nightingale",
    )


def downgrade():
    op.execute("DELETE FROM nightingale.bcv_exchange_rates WHERE registered_by IS NULL")
    op.alter_column(
        "bcv_exchange_rates",
        "registered_by",
        existing_type=sa.UUID(),
        nullable=False,
        schema="nightingale",
    )
