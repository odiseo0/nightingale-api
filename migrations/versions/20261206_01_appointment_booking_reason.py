"""Add optional owner booking reason to appointments."""

from alembic import op


revision = "20261206_01"
down_revision = "20261127_04"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE nightingale.appointments
        ADD COLUMN booking_reason text NULL,
        ADD CONSTRAINT ck_appointments_booking_reason_nonblank
            CHECK (booking_reason IS NULL OR length(btrim(booking_reason)) BETWEEN 1 AND 240)
        """
    )


def downgrade():
    op.execute(
        """
        ALTER TABLE nightingale.appointments
        DROP CONSTRAINT ck_appointments_booking_reason_nonblank,
        DROP COLUMN booking_reason
        """
    )
