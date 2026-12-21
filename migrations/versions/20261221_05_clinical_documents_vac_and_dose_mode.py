"""Add vaccination_certificate (VAC) clinical documents and prescription dose_basis_mode."""

from alembic import op

revision = "20261221_05"
down_revision = "20261221_04"
branch_labels = None
depends_on = None

_OLD_DOC_TYPES = (
    "'prescription', 'diagnostic_order', 'parent_guidance', 'informed_consent'"
)
_NEW_DOC_TYPES = f"{_OLD_DOC_TYPES}, 'vaccination_certificate'"

_OLD_COPY_KINDS = (
    "'pharmacy', 'patient', 'diagnostic_order', 'parent_guidance', 'informed_consent'"
)
_NEW_COPY_KINDS = f"{_OLD_COPY_KINDS}, 'vaccination_certificate'"


def _replace_doc_type_check(allowed_sql: str) -> None:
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
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%procedure_name%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%schedule_profile%'
                  AND pg_get_constraintdef(c.oid) NOT LIKE '%vaccination_snapshot_json%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.clinical_documents DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_documents "
        f"ADD CONSTRAINT clinical_documents_document_type_check CHECK (document_type IN ({allowed_sql}))"
    )


def _replace_copy_kind_check(allowed_sql: str) -> None:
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
                  AND t.relname = 'clinical_document_artifacts'
                  AND c.contype = 'c'
                  AND pg_get_constraintdef(c.oid) LIKE '%copy_kind%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.clinical_document_artifacts DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_document_artifacts "
        f"ADD CONSTRAINT clinical_document_artifacts_copy_kind_check CHECK (copy_kind IN ({allowed_sql}))"
    )


def upgrade() -> None:
    op.execute("""
        ALTER TABLE nightingale.clinical_documents
            ADD COLUMN schedule_profile text
                CONSTRAINT ck_cd_schedule_profile
                CHECK (schedule_profile IS NULL OR schedule_profile IN ('ve_pai_svpp', 'cdc_cdsi')),
            ADD COLUMN guardian_snapshot_json jsonb,
            ADD COLUMN vaccination_snapshot_json jsonb
    """)
    _replace_doc_type_check(_NEW_DOC_TYPES)
    op.execute("""
        ALTER TABLE nightingale.clinical_documents
            ADD CONSTRAINT ck_cd_vac_cols_only
                CHECK (document_type = 'vaccination_certificate' OR (schedule_profile IS NULL AND vaccination_snapshot_json IS NULL)),
            ADD CONSTRAINT ck_cd_vac_snapshot_req
                CHECK (document_type <> 'vaccination_certificate' OR status = 'draft' OR vaccination_snapshot_json IS NOT NULL)
    """)

    _replace_copy_kind_check(_NEW_COPY_KINDS)

    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "DROP CONSTRAINT IF EXISTS ck_clinical_document_sequences_type"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        f"ADD CONSTRAINT ck_clinical_document_sequences_type CHECK (document_type IN ({_NEW_DOC_TYPES}))"
    )

    op.execute("""
        ALTER TABLE nightingale.prescription_items
            ADD COLUMN dose_basis_mode text NOT NULL DEFAULT 'per_day'
                CONSTRAINT ck_rx_items_dose_basis_mode
                CHECK (dose_basis_mode IN ('per_day', 'per_dose'))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE nightingale.prescription_items
            DROP CONSTRAINT ck_rx_items_dose_basis_mode,
            DROP COLUMN dose_basis_mode
    """)

    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "DROP CONSTRAINT IF EXISTS ck_clinical_document_sequences_type"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        f"ADD CONSTRAINT ck_clinical_document_sequences_type CHECK (document_type IN ({_OLD_DOC_TYPES}))"
    )

    _replace_copy_kind_check(_OLD_COPY_KINDS)

    op.execute("""
        ALTER TABLE nightingale.clinical_documents
            DROP CONSTRAINT ck_cd_vac_snapshot_req,
            DROP CONSTRAINT ck_cd_vac_cols_only
    """)
    _replace_doc_type_check(_OLD_DOC_TYPES)
    op.execute("""
        ALTER TABLE nightingale.clinical_documents
            DROP CONSTRAINT ck_cd_schedule_profile,
            DROP COLUMN vaccination_snapshot_json,
            DROP COLUMN guardian_snapshot_json,
            DROP COLUMN schedule_profile
    """)
