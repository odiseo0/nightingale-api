"""Add pg_trgm GIN indexes on vademecum search_text columns.

Revision ID: 20261218_01
Revises: 20261216_02
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20261218_01"
down_revision: Union[str, Sequence[str], None] = "20261216_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA nightingale")
    op.execute(
        "CREATE INDEX ix_vademecum_products_search_trgm "
        "ON nightingale.vademecum_products USING gin (search_text nightingale.gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_vademecum_monographs_search_trgm "
        "ON nightingale.vademecum_monographs USING gin (search_text nightingale.gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS nightingale.ix_vademecum_monographs_search_trgm")
    op.execute("DROP INDEX IF EXISTS nightingale.ix_vademecum_products_search_trgm")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
