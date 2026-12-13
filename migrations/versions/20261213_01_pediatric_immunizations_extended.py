"""Extend patient_immunizations and histories with pediatric CVX/ESAVI traceability.

Revision ID: 20261213_01
Revises: 20261211_03
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261213_01"
down_revision: Union[str, Sequence[str], None] = "20261211_03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("patient_immunizations", "patient_immunization_histories")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column("cvx_code", sa.Text(), nullable=True),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column("manufacturer", sa.Text(), nullable=True),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column("expiration_date", sa.Date(), nullable=True),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column(
                "funding_source",
                sa.Text(),
                nullable=False,
                server_default="unknown",
            ),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column("adverse_event_note", sa.Text(), nullable=True),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column("contraindication_note", sa.Text(), nullable=True),
            schema="nightingale",
        )
        op.create_check_constraint(
            f"{table}_cvx_code_check",
            table,
            "cvx_code IS NULL OR cvx_code ~ '^[0-9]{1,6}$'",
            schema="nightingale",
        )
        op.create_check_constraint(
            f"{table}_funding_source_check",
            table,
            "funding_source IN ('public', 'private', 'unknown')",
            schema="nightingale",
        )
        for col in ("manufacturer", "adverse_event_note", "contraindication_note"):
            op.create_check_constraint(
                f"{table}_{col}_nonblank_check",
                table,
                f"{col} IS NULL OR btrim({col}) <> ''",
                schema="nightingale",
            )


def downgrade() -> None:
    for table in _TABLES:
        for col in ("manufacturer", "adverse_event_note", "contraindication_note"):
            op.drop_constraint(
                f"{table}_{col}_nonblank_check",
                table,
                schema="nightingale",
                type_="check",
            )
        op.drop_constraint(
            f"{table}_funding_source_check",
            table,
            schema="nightingale",
            type_="check",
        )
        op.drop_constraint(
            f"{table}_cvx_code_check",
            table,
            schema="nightingale",
            type_="check",
        )
        for col in (
            "contraindication_note",
            "adverse_event_note",
            "funding_source",
            "expiration_date",
            "manufacturer",
            "cvx_code",
        ):
            op.drop_column(table, col, schema="nightingale")
