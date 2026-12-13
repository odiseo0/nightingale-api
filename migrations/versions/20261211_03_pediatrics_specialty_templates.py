"""Allow pediatrics alongside dentistry in specialty_templates.

Revision ID: 20261211_03
Revises: 20261211_02
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20261211_03"
down_revision: Union[str, Sequence[str], None] = "20261211_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _replace_specialty_check(allowed_sql: str) -> None:
    for table in ("specialty_templates", "specialty_template_histories"):
        op.execute(f"""
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT conname
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE n.nspname = 'nightingale'
                      AND t.relname = '{table}'
                      AND c.contype = 'c'
                      AND pg_get_constraintdef(c.oid) LIKE '%specialty%'
                LOOP
                    EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
                END LOOP;
            END $$;
        """)
        op.execute(
            f"ALTER TABLE nightingale.{table} "
            f"ADD CONSTRAINT {table}_specialty_check CHECK (specialty IN ({allowed_sql}))"
        )


def upgrade() -> None:
    _replace_specialty_check("'dentistry', 'pediatrics'")


def downgrade() -> None:
    _replace_specialty_check("'dentistry'")
