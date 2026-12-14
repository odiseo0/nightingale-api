"""Create typed pediatric neurodevelopment assessments and scored screenings tables.

Revision ID: 20261213_02
Revises: 20261213_01
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "20261213_02"
down_revision: Union[str, Sequence[str], None] = "20261213_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SPHERE_STATUS_CHECK = "IN ('expected', 'monitor', 'concern', 'not_evaluated')"
_INSTRUMENT_CHECK = (
    "IN ('mchat_rf', 'asq3', 'phq9a', 'epds', "
    "'newborn_metabolic', 'newborn_hearing', 'newborn_pulse_ox', "
    "'red_reflex', 'visual_acuity', 'audiometry', 'hemoglobin_12m')"
)
_RISK_BAND_CHECK = "IN ('low', 'medium', 'high', 'pass', 'refer', 'not_applicable')"


def upgrade() -> None:
    op.create_table(
        "pediatric_development_assessments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("encounter_id", UUID(as_uuid=True), nullable=True),
        sa.Column("assessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("age_months_at_assessment", sa.SmallInteger(), nullable=False),
        sa.Column("gross_motor_status", sa.Text(), nullable=False),
        sa.Column("fine_motor_status", sa.Text(), nullable=False),
        sa.Column("language_hearing_status", sa.Text(), nullable=False),
        sa.Column("social_adaptive_status", sa.Text(), nullable=False),
        sa.Column(
            "regression_detected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("regression_notes", sa.Text(), nullable=True),
        sa.Column("summary_notes", sa.Text(), nullable=True),
        sa.Column(
            "record_status",
            sa.Text(),
            nullable=False,
            server_default="valid",
        ),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("updated_by_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint(
            "age_months_at_assessment >= 0 AND age_months_at_assessment <= 240",
            name="pda_age_months_check",
        ),
        sa.CheckConstraint(
            f"gross_motor_status {_SPHERE_STATUS_CHECK}",
            name="pda_gross_motor_check",
        ),
        sa.CheckConstraint(
            f"fine_motor_status {_SPHERE_STATUS_CHECK}",
            name="pda_fine_motor_check",
        ),
        sa.CheckConstraint(
            f"language_hearing_status {_SPHERE_STATUS_CHECK}",
            name="pda_language_hearing_check",
        ),
        sa.CheckConstraint(
            f"social_adaptive_status {_SPHERE_STATUS_CHECK}",
            name="pda_social_adaptive_check",
        ),
        sa.CheckConstraint(
            "record_status IN ('valid', 'entered-in-error')",
            name="pda_record_status_check",
        ),
        sa.CheckConstraint("version >= 1", name="pda_version_check"),
        schema="nightingale",
    )

    op.create_table(
        "pediatric_development_assessment_histories",
        sa.Column("account_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("encounter_id", UUID(as_uuid=True), nullable=True),
        sa.Column("assessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("age_months_at_assessment", sa.SmallInteger(), nullable=False),
        sa.Column("gross_motor_status", sa.Text(), nullable=False),
        sa.Column("fine_motor_status", sa.Text(), nullable=False),
        sa.Column("language_hearing_status", sa.Text(), nullable=False),
        sa.Column("social_adaptive_status", sa.Text(), nullable=False),
        sa.Column("regression_detected", sa.Boolean(), nullable=False),
        sa.Column("regression_notes", sa.Text(), nullable=True),
        sa.Column("summary_notes", sa.Text(), nullable=True),
        sa.Column("record_status", sa.Text(), nullable=False),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("actor_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("operation_id", UUID(as_uuid=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('created', 'updated', 'invalidated')",
            name="pdah_action_check",
        ),
        schema="nightingale",
    )

    op.create_table(
        "pediatric_screenings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("encounter_id", UUID(as_uuid=True), nullable=True),
        sa.Column("instrument_code", sa.Text(), nullable=False),
        sa.Column("screened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("risk_band", sa.Text(), nullable=False),
        sa.Column("domain_summary", sa.Text(), nullable=True),
        sa.Column("follow_up_note", sa.Text(), nullable=True),
        sa.Column(
            "record_status",
            sa.Text(),
            nullable=False,
            server_default="valid",
        ),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("updated_by_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint(
            f"instrument_code {_INSTRUMENT_CHECK}",
            name="ps_instrument_code_check",
        ),
        sa.CheckConstraint(
            "raw_score IS NULL OR raw_score >= 0",
            name="ps_raw_score_check",
        ),
        sa.CheckConstraint(
            f"risk_band {_RISK_BAND_CHECK}",
            name="ps_risk_band_check",
        ),
        sa.CheckConstraint(
            "record_status IN ('valid', 'entered-in-error')",
            name="ps_record_status_check",
        ),
        sa.CheckConstraint("version >= 1", name="ps_version_check"),
        schema="nightingale",
    )

    op.create_table(
        "pediatric_screening_histories",
        sa.Column("account_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("patient_id", UUID(as_uuid=True), nullable=False),
        sa.Column("encounter_id", UUID(as_uuid=True), nullable=True),
        sa.Column("instrument_code", sa.Text(), nullable=False),
        sa.Column("screened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_score", sa.Numeric(6, 2), nullable=True),
        sa.Column("risk_band", sa.Text(), nullable=False),
        sa.Column("domain_summary", sa.Text(), nullable=True),
        sa.Column("follow_up_note", sa.Text(), nullable=True),
        sa.Column("record_status", sa.Text(), nullable=False),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("actor_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("operation_id", UUID(as_uuid=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('created', 'updated', 'invalidated')",
            name="psh_action_check",
        ),
        schema="nightingale",
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.pediatric_development_assessments TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.pediatric_development_assessment_histories TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.pediatric_screenings TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.pediatric_screening_histories TO nightingale_runtime"
    )


def downgrade() -> None:
    op.drop_table("pediatric_screening_histories", schema="nightingale")
    op.drop_table("pediatric_screenings", schema="nightingale")
    op.drop_table("pediatric_development_assessment_histories", schema="nightingale")
    op.drop_table("pediatric_development_assessments", schema="nightingale")
