"""Add typed dental imaging metadata to diagnostic_results and CON informed consents to clinical_documents.

Revision ID: 20261213_08
Revises: 20261213_07
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "20261213_08"
down_revision: str | Sequence[str] | None = "20261213_07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IMAGING_MODALITIES = (
    "'periapical','bitewing','panoramic','cbct','intraoral_photo','extraoral_photo'"
)


def _replace_check(
    table: str, column: str, constraint_name: str, check_sql: str
) -> None:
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
                  AND pg_get_constraintdef(c.oid) LIKE '%{column}%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%clinical_reason%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%qr_token_hash%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
    """)
    op.execute(
        f"ALTER TABLE nightingale.{table} ADD CONSTRAINT {constraint_name} CHECK ({check_sql})"
    )


def upgrade() -> None:
    for table in ("diagnostic_reports", "diagnostic_report_histories"):
        op.add_column(
            table,
            sa.Column("imaging_modality", sa.Text(), nullable=True),
            schema="nightingale",
        )
        op.add_column(
            table,
            sa.Column("teeth_fdi", ARRAY(sa.SmallInteger()), nullable=True),
            schema="nightingale",
        )
        op.create_check_constraint(
            f"{table}_imaging_modality_check",
            table,
            f"imaging_modality IS NULL OR (report_kind = 'imaging' AND imaging_modality IN ({_IMAGING_MODALITIES}))",
            schema="nightingale",
        )
        op.create_check_constraint(
            f"{table}_teeth_fdi_nonempty_check",
            table,
            "teeth_fdi IS NULL OR cardinality(teeth_fdi) >= 1",
            schema="nightingale",
        )

    op.add_column(
        "clinical_documents",
        sa.Column("procedure_name", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "clinical_documents",
        sa.Column("teeth_fdi", ARRAY(sa.SmallInteger()), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "clinical_documents",
        sa.Column("specific_risks", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        "clinical_documents",
        sa.Column("alternatives_discussed", sa.Text(), nullable=True),
        schema="nightingale",
    )

    _replace_check(
        "clinical_documents",
        "document_type",
        "clinical_documents_document_type_check",
        "document_type IN ('prescription', 'diagnostic_order', 'parent_guidance', 'informed_consent')",
    )
    _replace_check(
        "clinical_document_artifacts",
        "copy_kind",
        "clinical_document_artifacts_copy_kind_check",
        "copy_kind IN ('pharmacy', 'patient', 'diagnostic_order', 'parent_guidance', 'informed_consent')",
    )
    op.create_check_constraint(
        "clinical_documents_informed_consent_fields_check",
        "clinical_documents",
        "document_type <> 'informed_consent' OR (procedure_name IS NOT NULL AND btrim(procedure_name) <> '' AND specific_risks IS NOT NULL AND btrim(specific_risks) <> '')",
        schema="nightingale",
    )


def downgrade() -> None:
    op.drop_constraint(
        "clinical_documents_informed_consent_fields_check",
        "clinical_documents",
        schema="nightingale",
        type_="check",
    )
    _replace_check(
        "clinical_document_artifacts",
        "copy_kind",
        "clinical_document_artifacts_copy_kind_check",
        "copy_kind IN ('pharmacy', 'patient', 'diagnostic_order', 'parent_guidance')",
    )
    _replace_check(
        "clinical_documents",
        "document_type",
        "clinical_documents_document_type_check",
        "document_type IN ('prescription', 'diagnostic_order', 'parent_guidance')",
    )
    for col in (
        "alternatives_discussed",
        "specific_risks",
        "teeth_fdi",
        "procedure_name",
    ):
        op.drop_column("clinical_documents", col, schema="nightingale")

    for table in ("diagnostic_report_histories", "diagnostic_reports"):
        op.drop_constraint(
            f"{table}_teeth_fdi_nonempty_check",
            table,
            schema="nightingale",
            type_="check",
        )
        op.drop_constraint(
            f"{table}_imaging_modality_check",
            table,
            schema="nightingale",
            type_="check",
        )
        op.drop_column(table, "teeth_fdi", schema="nightingale")
        op.drop_column(table, "imaging_modality", schema="nightingale")
