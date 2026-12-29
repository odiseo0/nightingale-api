"""Extend care_plans with dental 5 biological phases, Plan A/B/C alternatives, and provisionals.

Revision ID: 20261213_06
Revises: 20261213_05
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "20261213_06"
down_revision: str | Sequence[str] | None = "20261213_05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _add_columns(table: str) -> None:
    op.add_column(
        table,
        sa.Column("treatment_phase", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        table,
        sa.Column("clinical_lifecycle_status", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        table,
        sa.Column("alternative_group_id", UUID(as_uuid=True), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        table,
        sa.Column("alternative_label", sa.Text(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        table,
        sa.Column("is_selected_alternative", sa.Boolean(), nullable=True),
        schema="nightingale",
    )
    op.add_column(
        table,
        sa.Column("provisional_due_date", sa.Text(), nullable=True),
        schema="nightingale",
    )

    op.create_check_constraint(
        f"{table}_treatment_phase_check",
        table,
        "treatment_phase IS NULL OR treatment_phase IN ('1_urgency','2_hygienic_periodontal','3_restorative_endodontic','4_rehabilitation_prosthetic_orthodontic','5_maintenance')",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_clinical_lifecycle_status_check",
        table,
        "clinical_lifecycle_status IS NULL OR clinical_lifecycle_status IN ('proposed','approved','in_progress_provisional','completed','interrupted')",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_alternative_group_uuidv7_check",
        table,
        "alternative_group_id IS NULL OR uuid_extract_version(alternative_group_id) IS NOT DISTINCT FROM 7",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_alternative_label_check",
        table,
        "alternative_label IS NULL OR alternative_label IN ('plan_a','plan_b','plan_c')",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_alternative_coupling_check",
        table,
        "(alternative_label IS NULL AND is_selected_alternative IS NULL) OR alternative_group_id IS NOT NULL",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_provisional_due_date_format_check",
        table,
        r"provisional_due_date IS NULL OR provisional_due_date ~ '^\d{4}(-\d{2}(-\d{2})?)?$'",
        schema="nightingale",
    )
    op.create_check_constraint(
        f"{table}_provisional_due_date_status_check",
        table,
        "provisional_due_date IS NULL OR clinical_lifecycle_status = 'in_progress_provisional'",
        schema="nightingale",
    )


def _drop_columns(table: str) -> None:
    for constraint in (
        f"{table}_provisional_due_date_status_check",
        f"{table}_provisional_due_date_format_check",
        f"{table}_alternative_coupling_check",
        f"{table}_alternative_label_check",
        f"{table}_alternative_group_uuidv7_check",
        f"{table}_clinical_lifecycle_status_check",
        f"{table}_treatment_phase_check",
    ):
        op.drop_constraint(constraint, table, schema="nightingale", type_="check")
    for col in (
        "provisional_due_date",
        "is_selected_alternative",
        "alternative_label",
        "alternative_group_id",
        "clinical_lifecycle_status",
        "treatment_phase",
    ):
        op.drop_column(table, col, schema="nightingale")


def upgrade() -> None:
    _add_columns("care_plans")
    _add_columns("care_plan_histories")

    op.execute(
        "CREATE UNIQUE INDEX uq_care_plans_alternative_label "
        "ON nightingale.care_plans (account_id, patient_id, alternative_group_id, alternative_label) "
        "WHERE record_status = 'valid' AND alternative_group_id IS NOT NULL AND alternative_label IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_care_plans_selected_alternative "
        "ON nightingale.care_plans (account_id, patient_id, alternative_group_id) "
        "WHERE record_status = 'valid' AND alternative_group_id IS NOT NULL AND is_selected_alternative IS TRUE"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS nightingale.uq_care_plans_selected_alternative")
    op.execute("DROP INDEX IF EXISTS nightingale.uq_care_plans_alternative_label")
    _drop_columns("care_plan_histories")
    _drop_columns("care_plans")
