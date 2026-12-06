"""Add shared communications policy flags to accounts."""

from alembic import op


revision = "20261206_02"
down_revision = "20261206_01"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE nightingale.accounts
        ADD COLUMN reminders_enabled boolean NOT NULL DEFAULT true,
        ADD COLUMN reminder_include_appointment_link boolean NOT NULL DEFAULT true,
        ADD CONSTRAINT ck_accounts_reminder_link_requires_reminders
            CHECK (reminders_enabled OR NOT reminder_include_appointment_link)
        """
    )


def downgrade():
    op.execute(
        """
        ALTER TABLE nightingale.accounts
        DROP CONSTRAINT ck_accounts_reminder_link_requires_reminders,
        DROP COLUMN reminder_include_appointment_link,
        DROP COLUMN reminders_enabled
        """
    )
