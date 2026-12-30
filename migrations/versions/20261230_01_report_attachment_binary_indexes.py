"""Replace legacy (account_id, sha256) uniqueness with (account_id, storage_key) for multipart attachments.

Revision ID: 20261230_01
Revises: 20261229_02
Create Date: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_01"
down_revision: str | Sequence[str] | None = "20261229_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Legacy index uq_report_attachments_storage_key was created on (account_id, sha256),
    # which blocked two patients or a post-invalidation re-upload from storing identical files.
    # D66 enforces idempotency by attachment_id + sha256 and assigns a unique storage_key per upload.
    op.execute("DROP INDEX IF EXISTS nightingale.uq_report_attachments_storage_key")
    op.execute("""
        CREATE UNIQUE INDEX uq_report_attachments_storage_key
            ON nightingale.report_attachments (account_id, storage_key)
    """)
    op.execute("""
        CREATE INDEX ix_report_attachments_account_sha256
            ON nightingale.report_attachments (account_id, sha256)
    """)
    op.execute("""
        CREATE INDEX ix_operation_receipts_attachment_uploads
            ON nightingale.operation_receipts (account_id, entity_key)
            WHERE action = 'UploadReportAttachment'
              AND entity_type = 'report_attachment'
              AND status = 'accepted'
    """)
    op.execute("""
        ALTER TABLE nightingale.report_attachments
            ADD CONSTRAINT ck_report_attachments_byte_size_max
                CHECK (byte_size <= 15728640)
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM nightingale.report_attachments
                GROUP BY account_id, sha256
                HAVING count(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade 20261230_01: duplicate (account_id, sha256) rows exist in report_attachments'
                    USING ERRCODE = '23505';
            END IF;
        END; $$
    """)
    op.execute("""
        ALTER TABLE nightingale.report_attachments
            DROP CONSTRAINT IF EXISTS ck_report_attachments_byte_size_max
    """)
    op.execute(
        "DROP INDEX IF EXISTS nightingale.ix_operation_receipts_attachment_uploads"
    )
    op.execute("DROP INDEX IF EXISTS nightingale.ix_report_attachments_account_sha256")
    op.execute("DROP INDEX IF EXISTS nightingale.uq_report_attachments_storage_key")
    op.execute("""
        CREATE UNIQUE INDEX uq_report_attachments_storage_key
            ON nightingale.report_attachments (account_id, sha256)
    """)
