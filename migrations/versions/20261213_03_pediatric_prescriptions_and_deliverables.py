"""Extend prescription_items and clinical_documents for pediatric dosing and parent guidance.

Revision ID: 20261213_03
Revises: 20261213_02
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261213_03"
down_revision: str | Sequence[str] | None = "20261213_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _replace_document_type_check(allowed_sql: str) -> None:
    op.execute("""
        DO $$
        DECLARE r record;
        BEGIN
            FOR r IN
                SELECT conname
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'nightingale'
                  AND t.relname = 'clinical_documents'
                  AND c.contype = 'c'
                  AND pg_get_constraintdef(c.oid) LIKE '%document_type%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%clinical_reason%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%qr_token_hash%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.clinical_documents DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_documents "
        f"ADD CONSTRAINT clinical_documents_document_type_check CHECK (document_type IN ({allowed_sql}))"
    )


def upgrade() -> None:
    op.add_column(
        "prescription_items",
        sa.Column("weight_kg_basis", sa.Numeric(5, 2), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "prescription_items",
        sa.Column("mg_per_kg_basis", sa.Numeric(8, 3), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "prescription_items",
        sa.Column(
            "schedule_kind",
            sa.Text(),
            nullable=False,
            server_default="fixed",
        ),
        schema="nightingale",
    )
    op.add_column(
        "prescription_items",
        sa.Column("condition_text", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "prescription_items",
        sa.Column("bottles_count", sa.SmallInteger(), nullable=True),
        schema="nightingale",
    )
    op.create_check_constraint(
        "prescription_items_weight_kg_basis_check",
        "prescription_items",
        "weight_kg_basis IS NULL OR (weight_kg_basis > 0 AND weight_kg_basis <= 300)",
        schema="nightingale",
    )
    op.create_check_constraint(
        "prescription_items_mg_per_kg_basis_check",
        "prescription_items",
        "mg_per_kg_basis IS NULL OR mg_per_kg_basis > 0",
        schema="nightingale",
    )
    op.create_check_constraint(
        "prescription_items_schedule_kind_check",
        "prescription_items",
        "schedule_kind IN ('fixed', 'conditional')",
        schema="nightingale",
    )
    op.create_check_constraint(
        "prescription_items_condition_text_check",
        "prescription_items",
        "(schedule_kind = 'conditional' AND condition_text IS NOT NULL AND btrim(condition_text) <> '') OR schedule_kind = 'fixed'",
        schema="nightingale",
    )
    op.create_check_constraint(
        "prescription_items_bottles_count_check",
        "prescription_items",
        "bottles_count IS NULL OR (bottles_count BETWEEN 1 AND 99)",
        schema="nightingale",
    )

    op.add_column(
        "clinical_documents",
        sa.Column("safety_netting_notes", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "clinical_documents",
        sa.Column("anticipatory_guidance_notes", sa.Text(), nullable=True),
        schema="nightingale",
    )
    _replace_document_type_check(
        "'prescription', 'diagnostic_order', 'parent_guidance'"
    )


def downgrade() -> None:
    _replace_document_type_check("'prescription', 'diagnostic_order'")
    op.drop_column(
        "clinical_documents", "anticipatory_guidance_notes", schema="nightingale"
    )
    op.drop_column("clinical_documents", "safety_netting_notes", schema="nightingale")
    for name in (
        "prescription_items_bottles_count_check",
        "prescription_items_condition_text_check",
        "prescription_items_schedule_kind_check",
        "prescription_items_mg_per_kg_basis_check",
        "prescription_items_weight_kg_basis_check",
    ):
        op.drop_constraint(
            name, "prescription_items", schema="nightingale", type_="check"
        )
    for col in (
        "bottles_count",
        "condition_text",
        "schedule_kind",
        "mg_per_kg_basis",
        "weight_kg_basis",
    ):
        op.drop_column("prescription_items", col, schema="nightingale")
