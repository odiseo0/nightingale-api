"""Add enabled_specialty_modules to accounts (D31)."""

from alembic import op


revision = "20261211_01"
down_revision = "20261206_03"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE nightingale.accounts
        ADD COLUMN enabled_specialty_modules text[] NOT NULL DEFAULT ARRAY[]::text[],
        ADD CONSTRAINT ck_accounts_specialty_modules_allowed
            CHECK (
                enabled_specialty_modules <@ ARRAY[
                    'pediatrics',
                    'dentistry',
                    'neonatology',
                    'adolescent_medicine',
                    'orthodontics',
                    'endodontics',
                    'pediatric_dentistry'
                ]::text[]
            ),
        ADD CONSTRAINT ck_accounts_specialty_modules_parents
            CHECK (
                (NOT ('neonatology' = ANY(enabled_specialty_modules)) OR 'pediatrics' = ANY(enabled_specialty_modules))
                AND (NOT ('adolescent_medicine' = ANY(enabled_specialty_modules)) OR 'pediatrics' = ANY(enabled_specialty_modules))
                AND (NOT ('orthodontics' = ANY(enabled_specialty_modules)) OR 'dentistry' = ANY(enabled_specialty_modules))
                AND (NOT ('endodontics' = ANY(enabled_specialty_modules)) OR 'dentistry' = ANY(enabled_specialty_modules))
            )
        """
    )


def downgrade():
    op.execute(
        """
        ALTER TABLE nightingale.accounts
        DROP CONSTRAINT ck_accounts_specialty_modules_parents,
        DROP CONSTRAINT ck_accounts_specialty_modules_allowed,
        DROP COLUMN enabled_specialty_modules
        """
    )
