"""add evidence_note column to patient_payments for staff_entry payments

Revision ID: 20261223_01
Revises: 20261221_08
Create Date: 2026-12-23 10:00:00
"""

from alembic import op

revision = "20261223_01"
down_revision = "20261221_08"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        ADD COLUMN evidence_note text
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        ADD CONSTRAINT ck_patient_payments_evidence_note_nonempty
        CHECK (evidence_note IS NULL OR btrim(evidence_note) <> '')
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        ADD CONSTRAINT ck_patient_payments_evidence_note_origin
        CHECK (origin = 'staff_entry' OR evidence_note IS NULL)
        """
    )


def downgrade():
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        DROP CONSTRAINT ck_patient_payments_evidence_note_origin
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        DROP CONSTRAINT ck_patient_payments_evidence_note_nonempty
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.patient_payments
        DROP COLUMN evidence_note
        """
    )
