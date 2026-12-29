"""Harden specialty audit findings: document sequences/QR checks, immunization trigger, pediatric dev FKs/indexes/triggers, and preexisting odontogram trigger.

Revision ID: 20261216_01
Revises: 20261215_01
Create Date: 2026-12-16
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261216_01"
down_revision: str | Sequence[str] | None = "20261215_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend clinical_document_sequences to allow parent_guidance and informed_consent.
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "DROP CONSTRAINT IF EXISTS ck_clinical_document_sequences_type"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "ADD CONSTRAINT ck_clinical_document_sequences_type "
        "CHECK (document_type IN ('prescription', 'diagnostic_order', 'parent_guidance', 'informed_consent'))"
    )

    # 2. Ensure diagnostic order reason check exists and exempt informed_consent from public QR requirement.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'nightingale'
                  AND t.relname = 'clinical_documents'
                  AND c.conname = 'ck_clinical_documents_diagnostic_reason_issued'
            ) THEN
                ALTER TABLE nightingale.clinical_documents
                    ADD CONSTRAINT ck_clinical_documents_diagnostic_reason_issued
                    CHECK (status = 'draft' OR document_type <> 'diagnostic_order' OR clinical_reason IS NOT NULL);
            END IF;
        END $$;
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_documents "
        "DROP CONSTRAINT IF EXISTS ck_clinical_documents_issued_fields"
    )
    op.execute("""
        ALTER TABLE nightingale.clinical_documents
        ADD CONSTRAINT ck_clinical_documents_issued_fields CHECK (
            status = 'draft' OR (
                professional_id IS NOT NULL
                AND issued_by_user_id IS NOT NULL
                AND document_number IS NOT NULL
                AND issued_at IS NOT NULL
                AND issued_date IS NOT NULL
                AND issued_time_zone IS NOT NULL
                AND header_snapshot_json IS NOT NULL
                AND professional_snapshot_json IS NOT NULL
                AND patient_snapshot_json IS NOT NULL
                AND (document_type = 'informed_consent' OR qr_token_hash IS NOT NULL)
            )
        )
    """)

    # 3. Update check_patient_immunization() to include extended pediatric columns.
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_immunization() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_immunizations WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_immunization_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (
                SELECT count(*) FROM nightingale.patient_immunizations i
                JOIN nightingale.patient_immunization_histories h
                  ON h.account_id=i.account_id AND h.id=i.id AND h.version=i.version
                WHERE i.account_id=NEW.account_id AND i.id=NEW.id
                  AND ROW(
                      h.patient_id, h.encounter_id, h.vaccine_name, h.occurrence_date,
                      h.record_kind, h.source_type, h.captured_at_local, h.product_name,
                      h.dose_description, h.lot_number, h.route, h.body_site,
                      h.location_text, h.administrator_name, h.record_status, h.correction_reason,
                      h.cvx_code, h.manufacturer, h.expiration_date, h.funding_source,
                      h.adverse_event_note, h.contraindication_note
                  ) IS NOT DISTINCT FROM ROW(
                      i.patient_id, i.encounter_id, i.vaccine_name, i.occurrence_date,
                      i.record_kind, i.source_type, i.captured_at_local, i.product_name,
                      i.dose_description, i.lot_number, i.route, i.body_site,
                      i.location_text, i.administrator_name, i.record_status, i.correction_reason,
                      i.cvx_code, i.manufacturer, i.expiration_date, i.funding_source,
                      i.adverse_event_note, i.contraindication_note
                  )
            )<>1 THEN
                RAISE EXCEPTION 'Patient immunization and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)

    # 4. Harden pediatric_development_assessments and pediatric_screenings (FKs, indexes, triggers).
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessments "
        "ADD CONSTRAINT uq_pda_account_id UNIQUE (account_id, id)"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings "
        "ADD CONSTRAINT uq_ps_account_id UNIQUE (account_id, id)"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessments "
        "ADD CONSTRAINT fk_pda_patient FOREIGN KEY (account_id, patient_id) "
        "REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings "
        "ADD CONSTRAINT fk_ps_patient FOREIGN KEY (account_id, patient_id) "
        "REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessment_histories "
        "ADD CONSTRAINT fk_pdah_current FOREIGN KEY (account_id, id) "
        "REFERENCES nightingale.pediatric_development_assessments(account_id, id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screening_histories "
        "ADD CONSTRAINT fk_psh_current FOREIGN KEY (account_id, id) "
        "REFERENCES nightingale.pediatric_screenings(account_id, id) ON DELETE RESTRICT"
    )
    op.execute(
        "CREATE INDEX ix_pda_patient_list "
        "ON nightingale.pediatric_development_assessments(account_id, patient_id, record_status, assessed_at DESC, id)"
    )
    op.execute(
        "CREATE INDEX ix_ps_patient_list "
        "ON nightingale.pediatric_screenings(account_id, patient_id, record_status, screened_at DESC, id)"
    )
    op.execute(
        "CREATE INDEX ix_pdah_receipt "
        "ON nightingale.pediatric_development_assessment_histories(account_id, actor_user_id, operation_id)"
    )
    op.execute(
        "CREATE INDEX ix_psh_receipt "
        "ON nightingale.pediatric_screening_histories(account_id, actor_user_id, operation_id)"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity "
        "BEFORE UPDATE ON nightingale.pediatric_development_assessments "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity "
        "BEFORE UPDATE ON nightingale.pediatric_screenings "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history "
        "BEFORE UPDATE OR DELETE ON nightingale.pediatric_development_assessment_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "CREATE TRIGGER guard_history "
        "BEFORE UPDATE OR DELETE ON nightingale.pediatric_screening_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )

    # 5. Update guard_dental_preexisting_immutable() to also compare encounter_id & captured_at_local.
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_dental_preexisting_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.layer <> 'preexisting' AND NEW.layer = 'preexisting' THEN
                RAISE EXCEPTION 'Cannot reclassify non-preexisting dental finding into preexisting'
                    USING ERRCODE = 'check_violation';
            END IF;

            IF OLD.layer = 'preexisting' THEN
                IF NOT (
                    OLD.record_status = 'valid'
                    AND NEW.record_status = 'entered-in-error'
                    AND NEW.correction_reason IS NOT NULL
                    AND btrim(NEW.correction_reason) <> ''
                    AND NEW.layer = OLD.layer
                    AND NEW.tooth_fdi = OLD.tooth_fdi
                    AND NEW.surface IS NOT DISTINCT FROM OLD.surface
                    AND NEW.finding_kind = OLD.finding_kind
                    AND NEW.finding_status = OLD.finding_status
                    AND NEW.encounter_id IS NOT DISTINCT FROM OLD.encounter_id
                    AND NEW.captured_at_local IS NOT DISTINCT FROM OLD.captured_at_local
                    AND NEW.note IS NOT DISTINCT FROM OLD.note
                    AND NEW.recorded_date IS NOT DISTINCT FROM OLD.recorded_date
                ) THEN
                    RAISE EXCEPTION 'Preexisting odontogram layer is immutable after creation'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_dental_preexisting_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.layer <> 'preexisting' AND NEW.layer = 'preexisting' THEN
                RAISE EXCEPTION 'Cannot reclassify non-preexisting dental finding into preexisting'
                    USING ERRCODE = 'check_violation';
            END IF;

            IF OLD.layer = 'preexisting' THEN
                IF NOT (
                    OLD.record_status = 'valid'
                    AND NEW.record_status = 'entered-in-error'
                    AND NEW.correction_reason IS NOT NULL
                    AND btrim(NEW.correction_reason) <> ''
                    AND NEW.layer = OLD.layer
                    AND NEW.tooth_fdi = OLD.tooth_fdi
                    AND NEW.surface IS NOT DISTINCT FROM OLD.surface
                    AND NEW.finding_kind = OLD.finding_kind
                    AND NEW.finding_status = OLD.finding_status
                    AND NEW.note IS NOT DISTINCT FROM OLD.note
                    AND NEW.recorded_date IS NOT DISTINCT FROM OLD.recorded_date
                ) THEN
                    RAISE EXCEPTION 'Preexisting odontogram layer is immutable after creation'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
    """)

    op.execute(
        "DROP TRIGGER IF EXISTS guard_history ON nightingale.pediatric_screening_histories"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS guard_history ON nightingale.pediatric_development_assessment_histories"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS guard_clinical_identity ON nightingale.pediatric_screenings"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS guard_clinical_identity ON nightingale.pediatric_development_assessments"
    )
    op.execute("DROP INDEX IF EXISTS nightingale.ix_psh_receipt")
    op.execute("DROP INDEX IF EXISTS nightingale.ix_pdah_receipt")
    op.execute("DROP INDEX IF EXISTS nightingale.ix_ps_patient_list")
    op.execute("DROP INDEX IF EXISTS nightingale.ix_pda_patient_list")
    op.execute(
        "ALTER TABLE nightingale.pediatric_screening_histories DROP CONSTRAINT IF EXISTS fk_psh_current"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessment_histories DROP CONSTRAINT IF EXISTS fk_pdah_current"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings DROP CONSTRAINT IF EXISTS fk_ps_patient"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessments DROP CONSTRAINT IF EXISTS fk_pda_patient"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings DROP CONSTRAINT IF EXISTS uq_ps_account_id"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_development_assessments DROP CONSTRAINT IF EXISTS uq_pda_account_id"
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_immunization() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_immunizations WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_immunization_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.patient_immunizations i JOIN nightingale.patient_immunization_histories h ON h.account_id=i.account_id AND h.id=i.id AND h.version=i.version WHERE i.account_id=NEW.account_id AND i.id=NEW.id AND ROW(h.patient_id,h.encounter_id,h.vaccine_name,h.occurrence_date,h.record_kind,h.source_type,h.captured_at_local,h.product_name,h.dose_description,h.lot_number,h.route,h.body_site,h.location_text,h.administrator_name,h.record_status,h.correction_reason) IS NOT DISTINCT FROM ROW(i.patient_id,i.encounter_id,i.vaccine_name,i.occurrence_date,i.record_kind,i.source_type,i.captured_at_local,i.product_name,i.dose_description,i.lot_number,i.route,i.body_site,i.location_text,i.administrator_name,i.record_status,i.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Patient immunization and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)

    op.execute(
        "ALTER TABLE nightingale.clinical_documents "
        "DROP CONSTRAINT IF EXISTS ck_clinical_documents_issued_fields"
    )
    op.execute("""
        ALTER TABLE nightingale.clinical_documents
        ADD CONSTRAINT ck_clinical_documents_issued_fields CHECK (
            status = 'draft' OR (
                professional_id IS NOT NULL
                AND issued_by_user_id IS NOT NULL
                AND document_number IS NOT NULL
                AND issued_at IS NOT NULL
                AND issued_date IS NOT NULL
                AND issued_time_zone IS NOT NULL
                AND header_snapshot_json IS NOT NULL
                AND professional_snapshot_json IS NOT NULL
                AND patient_snapshot_json IS NOT NULL
                AND qr_token_hash IS NOT NULL
            )
        )
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "DROP CONSTRAINT IF EXISTS ck_clinical_document_sequences_type"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "ADD CONSTRAINT ck_clinical_document_sequences_type "
        "CHECK (document_type IN ('prescription', 'diagnostic_order'))"
    )
