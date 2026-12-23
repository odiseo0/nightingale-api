"""Persist verified source_amount (original VES) on patient_payments (D25).

Revision ID: 20261223_04
Revises: 20261223_03
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "20261223_04"
down_revision = "20261223_03"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "patient_payments",
        sa.Column("source_amount", sa.Numeric(14, 2), nullable=True),
        schema="nightingale",
    )
    op.create_check_constraint(
        "ck_patient_payments_source_amount",
        "patient_payments",
        "source_amount IS NULL OR (source_amount > 0 AND exchange_rate IS NOT NULL)",
        schema="nightingale",
    )
    op.execute(
        """
        CREATE INDEX ix_patient_payment_reports_account_ref
        ON nightingale.patient_payment_reports
            (account_id, declared_reference_last4, created_at DESC, id DESC)
        WHERE declared_reference_last4 IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_audit_events_annul_payment_op
        ON nightingale.audit_events
            (account_id, action, correlation_id)
        WHERE action = 'AnnulPatientPayment'
          AND outcome = 'accepted'
          AND correlation_id IS NOT NULL
        """
    )


def downgrade():
    op.execute("DROP INDEX nightingale.uq_audit_events_annul_payment_op")
    op.execute("DROP INDEX nightingale.ix_patient_payment_reports_account_ref")
    op.drop_constraint(
        "ck_patient_payments_source_amount",
        "patient_payments",
        type_="check",
        schema="nightingale",
    )
    op.drop_column("patient_payments", "source_amount", schema="nightingale")
