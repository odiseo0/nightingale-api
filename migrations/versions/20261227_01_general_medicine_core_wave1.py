"""General medicine core Wave 1 (D59-D61): ICD-10 diagnoses, CD-O02 credentials,
REP/CST/REF documents, general physical exams, and specialty='general' templates.

Revision ID: 20261227_01
Revises: 20261226_01
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261227_01"
down_revision: str | Sequence[str] | None = "20261226_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_DOC_TYPES = (
    "'prescription', 'diagnostic_order', 'parent_guidance', "
    "'informed_consent', 'vaccination_certificate'"
)
_NEW_DOC_TYPES = (
    f"{_OLD_DOC_TYPES}, 'medical_leave', 'medical_certificate', 'specialist_referral'"
)

_OLD_COPY_KINDS = (
    "'pharmacy', 'patient', 'diagnostic_order', 'parent_guidance', "
    "'informed_consent', 'vaccination_certificate'"
)
_NEW_COPY_KINDS = (
    f"{_OLD_COPY_KINDS}, 'medical_leave', 'medical_certificate', 'specialist_referral'"
)

_PREV_TIMELINE_TYPES = (
    "encounter",
    "note",
    "measurement",
    "immunization",
    "antecedent",
    "condition",
    "allergy_intolerance",
    "declared_medication",
    "care_plan",
    "diagnostic_report",
    "specialty_record",
    "clinical_document",
    "pediatric_physical_exam",
    "pediatric_adolescent_assessment",
    "pediatric_development_assessment",
    "pediatric_screening",
)
_NEW_TIMELINE_TYPES = (
    *_PREV_TIMELINE_TYPES,
    "encounter_diagnosis",
    "general_physical_exam",
)

_PREV_TIMELINE_PAIRS = """((entry_type='encounter' AND source_section='encounters')
     OR (entry_type='note' AND source_section='notes')
     OR (entry_type='measurement' AND source_section='measurements')
     OR (entry_type='immunization' AND source_section='immunizations')
     OR (entry_type='antecedent' AND source_section='antecedents')
     OR (entry_type='condition' AND source_section='conditions')
     OR (entry_type='allergy_intolerance' AND source_section='allergies')
     OR (entry_type='declared_medication' AND source_section='declared_medications')
     OR (entry_type='care_plan' AND source_section='care_plans')
     OR (entry_type='diagnostic_report' AND source_section='diagnostic_reports')
     OR (entry_type='specialty_record' AND source_section='specialty_templates')
     OR (entry_type='clinical_document' AND source_section='clinical_documents')
     OR (entry_type='pediatric_physical_exam' AND source_section='encounters')
     OR (entry_type='pediatric_adolescent_assessment' AND source_section='encounters')
     OR (entry_type='pediatric_development_assessment' AND source_section='encounters')
     OR (entry_type='pediatric_screening' AND source_section='encounters'))"""

_NEW_TIMELINE_PAIRS = """((entry_type='encounter' AND source_section='encounters')
     OR (entry_type='encounter_diagnosis' AND source_section='encounters')
     OR (entry_type='note' AND source_section='notes')
     OR (entry_type='measurement' AND source_section='measurements')
     OR (entry_type='immunization' AND source_section='immunizations')
     OR (entry_type='antecedent' AND source_section='antecedents')
     OR (entry_type='condition' AND source_section='conditions')
     OR (entry_type='allergy_intolerance' AND source_section='allergies')
     OR (entry_type='declared_medication' AND source_section='declared_medications')
     OR (entry_type='care_plan' AND source_section='care_plans')
     OR (entry_type='diagnostic_report' AND source_section='diagnostic_reports')
     OR (entry_type='specialty_record' AND source_section='specialty_templates')
     OR (entry_type='clinical_document' AND source_section='clinical_documents')
     OR (entry_type='pediatric_physical_exam' AND source_section='encounters')
     OR (entry_type='general_physical_exam' AND source_section='encounters')
     OR (entry_type='pediatric_adolescent_assessment' AND source_section='encounters')
     OR (entry_type='pediatric_development_assessment' AND source_section='encounters')
     OR (entry_type='pediatric_screening' AND source_section='encounters'))"""

_GEN_SYSTEMS = (
    ("general_appearance", "gen"),
    ("head_ent", "hent"),
    ("neck_thyroid", "neck"),
    ("cardiopulmonary", "cp"),
    ("abdomen", "abd"),
    ("genitourinary", "gu"),
    ("musculoskeletal_extremities", "msk"),
    ("neurological_skin", "neuro"),
)


def _gen_system_columns(pfx: str, *, with_defaults: bool) -> str:
    default_sql = " DEFAULT 'not_examined'" if with_defaults else ""
    parts: list[str] = []
    for name, short in _GEN_SYSTEMS:
        parts.append(
            f"{name}_status text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_{short}_st "
            f"CHECK ({name}_status IN ('not_examined','normal','abnormal'))"
        )
        parts.append(
            f"{name}_note text "
            f"CONSTRAINT ck_{pfx}_{short}_nt "
            f"CHECK ({name}_note IS NULL OR ({name}_status <> 'not_examined' AND btrim({name}_note) <> '' AND length({name}_note) <= 1000))"
        )
    return ",\n            ".join(parts)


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


def _replace_timeline_constraint(name: str, check_sql: str) -> None:
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline DROP CONSTRAINT IF EXISTS {name}"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline ADD CONSTRAINT {name} CHECK ({check_sql})"
    )


def _replace_specialty_check(allowed_sql: str) -> None:
    for table in ("specialty_templates", "specialty_template_histories"):
        op.execute(f"""
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT conname
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE n.nspname = 'nightingale'
                      AND t.relname = '{table}'
                      AND c.contype = 'c'
                      AND pg_get_constraintdef(c.oid) LIKE '%specialty%'
                LOOP
                    EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
                END LOOP;
            END $$;
        """)
        op.execute(
            f"ALTER TABLE nightingale.{table} "
            f"ADD CONSTRAINT {table}_specialty_check CHECK (specialty IN ({allowed_sql}))"
        )


def upgrade() -> None:
    # 1. patient_conditions & patient_condition_histories (T02)
    op.execute("""
        ALTER TABLE nightingale.patient_conditions
            ADD COLUMN icd10_code text
                CONSTRAINT ck_conditions_icd10_code
                CHECK (icd10_code IS NULL OR icd10_code ~ '^[A-Z][0-9]{2}(\\.[0-9])?$'),
            ADD COLUMN icd10_display text
                CONSTRAINT ck_conditions_icd10_display
                CHECK (icd10_display IS NULL OR (btrim(icd10_display) <> '' AND length(icd10_display) <= 300)),
            ADD CONSTRAINT ck_conditions_icd10_pair
                CHECK (icd10_code IS NOT NULL OR icd10_display IS NULL),
            ADD CONSTRAINT uq_patient_conditions_account_id_patient
                UNIQUE (account_id, id, patient_id)
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_condition_histories
            ADD COLUMN icd10_code text,
            ADD COLUMN icd10_display text
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_condition() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT count(*) INTO entries FROM nightingale.patient_condition_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT version INTO current_version FROM nightingale.patient_conditions WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (
                SELECT count(*) FROM nightingale.patient_conditions c
                JOIN nightingale.patient_condition_histories h
                  ON h.account_id=c.account_id AND h.id=c.id AND h.version=c.version
                WHERE c.account_id=NEW.account_id AND c.id=NEW.id
                  AND c.name=h.name
                  AND c.icd10_code IS NOT DISTINCT FROM h.icd10_code
                  AND c.icd10_display IS NOT DISTINCT FROM h.icd10_display
                  AND c.clinical_status=h.clinical_status
                  AND c.verification_status=h.verification_status
                  AND c.onset_date IS NOT DISTINCT FROM h.onset_date
                  AND c.abatement_date IS NOT DISTINCT FROM h.abatement_date
                  AND c.source_type=h.source_type
                  AND c.correction_reason IS NOT DISTINCT FROM h.correction_reason
            )<>1 THEN
                RAISE EXCEPTION 'Condition and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)

    # 2. encounter_diagnoses & encounter_diagnosis_histories (T02)
    op.execute("""
        CREATE TABLE nightingale.encounter_diagnoses (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid NOT NULL,
            condition_id uuid,
            icd10_code text CONSTRAINT ck_enc_diag_icd10_code CHECK (icd10_code IS NULL OR icd10_code ~ '^[A-Z][0-9]{2}(\\.[0-9])?$'),
            icd10_display text CONSTRAINT ck_enc_diag_icd10_display CHECK (icd10_display IS NULL OR (btrim(icd10_display) <> '' AND length(icd10_display) <= 300)),
            label text NOT NULL CONSTRAINT ck_enc_diag_label CHECK (btrim(label) <> '' AND length(label) <= 300),
            diagnosis_role text NOT NULL DEFAULT 'primary' CONSTRAINT ck_enc_diag_role CHECK (diagnosis_role IN ('primary', 'secondary')),
            is_adolescent_confidential boolean NOT NULL DEFAULT false,
            record_status text NOT NULL DEFAULT 'valid' CONSTRAINT ck_enc_diag_status CHECK (record_status IN ('valid', 'entered-in-error')),
            correction_reason text CONSTRAINT ck_enc_diag_correction CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            CONSTRAINT ck_enc_diag_icd10_pair CHECK (icd10_code IS NOT NULL OR icd10_display IS NULL),
            CONSTRAINT uq_enc_diag_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_enc_diag_patient FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_diag_encounter FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_diag_condition FOREIGN KEY (account_id, condition_id, patient_id) REFERENCES nightingale.patient_conditions(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_diag_created_by FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_diag_updated_by FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)
    op.execute("""
        CREATE TABLE nightingale.encounter_diagnosis_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid NOT NULL,
            condition_id uuid,
            icd10_code text,
            icd10_display text,
            label text NOT NULL,
            diagnosis_role text NOT NULL,
            is_adolescent_confidential boolean NOT NULL,
            record_status text NOT NULL,
            correction_reason text,
            version integer NOT NULL CHECK (version >= 1),
            action text NOT NULL CONSTRAINT ck_enc_diagh_action CHECK (action IN ('created', 'updated', 'invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            CONSTRAINT fk_enc_diagh_diag FOREIGN KEY (account_id, id) REFERENCES nightingale.encounter_diagnoses(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_diagh_receipt FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)
    op.execute("""
        ALTER TABLE nightingale.encounter_diagnoses
            ADD CONSTRAINT fk_enc_diag_current_version
            FOREIGN KEY (account_id, id, version)
            REFERENCES nightingale.encounter_diagnosis_histories(account_id, id, version)
            DEFERRABLE INITIALLY DEFERRED
    """)
    op.execute("""
        CREATE INDEX ix_enc_diag_patient
            ON nightingale.encounter_diagnoses (account_id, patient_id, encounter_id, record_status, created_at, id)
    """)
    op.execute("""
        CREATE INDEX ix_enc_diagh_receipt
            ON nightingale.encounter_diagnosis_histories (account_id, actor_user_id, operation_id)
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_encounter_diagnosis() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer; max_history_version integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.encounter_diagnoses
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,max_history_version FROM nightingale.encounter_diagnosis_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR max_history_version IS DISTINCT FROM current_version
                OR (SELECT count(*) FROM nightingale.encounter_diagnoses d
                    JOIN nightingale.encounter_diagnosis_histories h
                      ON h.account_id=d.account_id AND h.id=d.id AND h.version=d.version
                    WHERE d.account_id=NEW.account_id AND d.id=NEW.id
                    AND ROW(h.patient_id,h.encounter_id,h.condition_id,h.icd10_code,h.icd10_display,h.label,h.diagnosis_role,h.is_adolescent_confidential,h.record_status,h.correction_reason)
                        IS NOT DISTINCT FROM ROW(d.patient_id,d.encounter_id,d.condition_id,d.icd10_code,d.icd10_display,d.label,d.diagnosis_role,d.is_adolescent_confidential,d.record_status,d.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Encounter diagnosis and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_encounter_diagnosis() FROM PUBLIC"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_encounter_diagnosis_current "
        "AFTER INSERT OR UPDATE ON nightingale.encounter_diagnoses "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_encounter_diagnosis()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_encounter_diagnosis_history "
        "AFTER INSERT ON nightingale.encounter_diagnosis_histories "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_encounter_diagnosis()"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.encounter_diagnoses "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.encounter_diagnosis_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.encounter_diagnoses TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.encounter_diagnosis_histories TO nightingale_runtime"
    )

    # 3. professionals credentials CD-O02 (T03)
    op.execute("""
        ALTER TABLE nightingale.professionals
            ADD COLUMN license_mpps text
                CONSTRAINT ck_professionals_license_mpps
                CHECK (license_mpps IS NULL OR (btrim(license_mpps) <> '' AND length(license_mpps) <= 80)),
            ADD COLUMN medical_board_number text
                CONSTRAINT ck_professionals_medical_board
                CHECK (medical_board_number IS NULL OR (btrim(medical_board_number) <> '' AND length(medical_board_number) <= 80)),
            ADD COLUMN specialty_title text
                CONSTRAINT ck_professionals_specialty_title
                CHECK (specialty_title IS NULL OR (btrim(specialty_title) <> '' AND length(specialty_title) <= 160)),
            ADD COLUMN professional_subtitle text
                CONSTRAINT ck_professionals_subtitle
                CHECK (professional_subtitle IS NULL OR (btrim(professional_subtitle) <> '' AND length(professional_subtitle) <= 200))
    """)

    # 4. clinical_documents + 1:1 satellite tables for REP/CST/REF (T04 & T05)
    _replace_doc_type_check(_NEW_DOC_TYPES)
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
        CREATE TABLE nightingale.medical_leave_details (
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            document_type text NOT NULL DEFAULT 'medical_leave' CONSTRAINT ck_mld_doc_type CHECK (document_type = 'medical_leave'),
            scope text NOT NULL CONSTRAINT ck_mld_scope CHECK (scope IN ('work', 'school', 'physical_activity', 'other')),
            start_date date NOT NULL,
            end_date date NOT NULL,
            rest_days integer NOT NULL CONSTRAINT ck_mld_rest_days CHECK (rest_days >= 1 AND rest_days <= 365),
            include_diagnosis boolean NOT NULL DEFAULT false,
            diagnosis_text text CONSTRAINT ck_mld_diag CHECK (diagnosis_text IS NULL OR (btrim(diagnosis_text) <> '' AND length(diagnosis_text) <= 300)),
            recommendations text CONSTRAINT ck_mld_rec CHECK (recommendations IS NULL OR (btrim(recommendations) <> '' AND length(recommendations) <= 2000)),
            PRIMARY KEY (account_id, document_id),
            CONSTRAINT ck_mld_dates CHECK (end_date >= start_date AND rest_days = (end_date - start_date) + 1),
            CONSTRAINT ck_mld_diag_required CHECK (include_diagnosis = (diagnosis_text IS NOT NULL)),
            CONSTRAINT fk_mld_document FOREIGN KEY (document_id, account_id, document_type) REFERENCES nightingale.clinical_documents(id, account_id, document_type) ON DELETE RESTRICT
        )
    """)
    op.execute("""
        CREATE TABLE nightingale.medical_certificate_details (
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            document_type text NOT NULL DEFAULT 'medical_certificate' CONSTRAINT ck_mcd_doc_type CHECK (document_type = 'medical_certificate'),
            purpose text NOT NULL CONSTRAINT ck_mcd_purpose CHECK (btrim(purpose) <> '' AND length(purpose) <= 300),
            certificate_body text NOT NULL CONSTRAINT ck_mcd_body CHECK (btrim(certificate_body) <> '' AND length(certificate_body) <= 4000),
            recipient text CONSTRAINT ck_mcd_recipient CHECK (recipient IS NULL OR (btrim(recipient) <> '' AND length(recipient) <= 200)),
            PRIMARY KEY (account_id, document_id),
            CONSTRAINT fk_mcd_document FOREIGN KEY (document_id, account_id, document_type) REFERENCES nightingale.clinical_documents(id, account_id, document_type) ON DELETE RESTRICT
        )
    """)
    op.execute("""
        CREATE TABLE nightingale.specialist_referral_details (
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            document_type text NOT NULL DEFAULT 'specialist_referral' CONSTRAINT ck_srd_doc_type CHECK (document_type = 'specialist_referral'),
            target_specialty text NOT NULL CONSTRAINT ck_srd_specialty CHECK (btrim(target_specialty) <> '' AND length(target_specialty) <= 160),
            priority text NOT NULL DEFAULT 'routine' CONSTRAINT ck_srd_priority CHECK (priority IN ('routine', 'priority', 'urgent')),
            referral_reason text NOT NULL CONSTRAINT ck_srd_reason CHECK (btrim(referral_reason) <> '' AND length(referral_reason) <= 1000),
            clinical_summary text CONSTRAINT ck_srd_summary CHECK (clinical_summary IS NULL OR (btrim(clinical_summary) <> '' AND length(clinical_summary) <= 4000)),
            studies_summary text CONSTRAINT ck_srd_studies CHECK (studies_summary IS NULL OR (btrim(studies_summary) <> '' AND length(studies_summary) <= 2000)),
            target_professional_name text CONSTRAINT ck_srd_target_prof CHECK (target_professional_name IS NULL OR (btrim(target_professional_name) <> '' AND length(target_professional_name) <= 200)),
            PRIMARY KEY (account_id, document_id),
            CONSTRAINT fk_srd_document FOREIGN KEY (document_id, account_id, document_type) REFERENCES nightingale.clinical_documents(id, account_id, document_type) ON DELETE RESTRICT
        )
    """)
    for table in (
        "medical_leave_details",
        "medical_certificate_details",
        "specialist_referral_details",
    ):
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE ON nightingale.{table} TO nightingale_runtime"
        )

    # 5. general_physical_exams & general_physical_exam_histories (T06)
    op.execute(f"""
        CREATE TABLE nightingale.general_physical_exams (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            examined_at timestamptz NOT NULL CHECK (isfinite(examined_at)),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            {_gen_system_columns("gen_pe", with_defaults=True)},
            summary_notes text CONSTRAINT ck_gen_pe_summary CHECK (summary_notes IS NULL OR (btrim(summary_notes) <> '' AND length(summary_notes) <= 2000)),
            record_status text NOT NULL DEFAULT 'valid' CONSTRAINT ck_gen_pe_status CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text CONSTRAINT ck_gen_pe_correction CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            CONSTRAINT uq_gen_pe_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_gen_pe_patient FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_gen_pe_encounter FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_gen_pe_created_by FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_gen_pe_updated_by FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)
    op.execute(f"""
        CREATE TABLE nightingale.general_physical_exam_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            examined_at timestamptz NOT NULL CHECK (isfinite(examined_at)),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            {_gen_system_columns("gen_peh", with_defaults=False)},
            summary_notes text CONSTRAINT ck_gen_peh_summary CHECK (summary_notes IS NULL OR (btrim(summary_notes) <> '' AND length(summary_notes) <= 2000)),
            record_status text NOT NULL CONSTRAINT ck_gen_peh_status CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text CONSTRAINT ck_gen_peh_correction CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            version integer NOT NULL CHECK (version >= 1),
            action text NOT NULL CONSTRAINT ck_gen_peh_action CHECK (action IN ('created','updated','invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            CONSTRAINT fk_gen_peh_exam FOREIGN KEY (account_id, id) REFERENCES nightingale.general_physical_exams(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_gen_peh_receipt FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)
    op.execute("""
        ALTER TABLE nightingale.general_physical_exams
            ADD CONSTRAINT fk_gen_pe_current_version
            FOREIGN KEY (account_id, id, version)
            REFERENCES nightingale.general_physical_exam_histories(account_id, id, version)
            DEFERRABLE INITIALLY DEFERRED
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_gen_pe_active_encounter
            ON nightingale.general_physical_exams (account_id, encounter_id)
            WHERE encounter_id IS NOT NULL AND record_status = 'valid'
    """)
    op.execute("""
        CREATE INDEX ix_gen_pe_patient
            ON nightingale.general_physical_exams (account_id, patient_id, record_status, examined_at DESC, id)
    """)
    op.execute("""
        CREATE INDEX ix_gen_peh_receipt
            ON nightingale.general_physical_exam_histories (account_id, actor_user_id, operation_id)
    """)

    parity_cols = (
        "patient_id",
        "encounter_id",
        "examined_at",
        "captured_at_local",
        *(
            col
            for name, _ in _GEN_SYSTEMS
            for col in (f"{name}_status", f"{name}_note")
        ),
        "summary_notes",
        "record_status",
        "correction_reason",
    )
    h_row = ", ".join(f"h.{col}" for col in parity_cols)
    e_row = ", ".join(f"e.{col}" for col in parity_cols)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION nightingale.check_general_physical_exam() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer; max_history_version integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.general_physical_exams
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,max_history_version FROM nightingale.general_physical_exam_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR max_history_version IS DISTINCT FROM current_version
                OR (SELECT count(*) FROM nightingale.general_physical_exams e
                    JOIN nightingale.general_physical_exam_histories h
                      ON h.account_id=e.account_id AND h.id=e.id AND h.version=e.version
                    WHERE e.account_id=NEW.account_id AND e.id=NEW.id
                    AND ROW({h_row}) IS NOT DISTINCT FROM ROW({e_row}))<>1 THEN
                RAISE EXCEPTION 'General physical exam and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_general_physical_exam() FROM PUBLIC"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_general_physical_exam_current "
        "AFTER INSERT OR UPDATE ON nightingale.general_physical_exams "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_general_physical_exam()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_general_physical_exam_history "
        "AFTER INSERT ON nightingale.general_physical_exam_histories "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_general_physical_exam()"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.general_physical_exams "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.general_physical_exam_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.general_physical_exams TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.general_physical_exam_histories TO nightingale_runtime"
    )

    # 6. patient_clinical_timeline widening (T02 & T06)
    _replace_timeline_constraint(
        "patient_clinical_timeline_check1", _NEW_TIMELINE_PAIRS
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _NEW_TIMELINE_TYPES)})",
    )

    # 7. specialty_templates & specialty_template_histories (T07)
    _replace_specialty_check("'general', 'dentistry', 'pediatrics'")


def downgrade() -> None:
    # 7. specialty_templates & specialty_template_histories
    op.execute("""
        DELETE FROM nightingale.patient_clinical_timeline t
        USING nightingale.specialty_records r, nightingale.specialty_templates tpl
        WHERE t.account_id = r.account_id AND t.entry_type = 'specialty_record' AND t.entry_id = r.id
          AND r.account_id = tpl.account_id AND r.template_id = tpl.id
          AND tpl.specialty = 'general'
    """)
    op.execute(
        "ALTER TABLE nightingale.specialty_record_histories DISABLE TRIGGER guard_history"
    )
    op.execute(
        "ALTER TABLE nightingale.specialty_template_histories DISABLE TRIGGER guard_history"
    )
    op.execute("""
        DELETE FROM nightingale.specialty_record_values v
        USING nightingale.specialty_records r, nightingale.specialty_templates t
        WHERE v.account_id = r.account_id AND v.record_id = r.id
          AND r.account_id = t.account_id AND r.template_id = t.id
          AND t.specialty = 'general'
    """)
    op.execute("""
        DELETE FROM nightingale.specialty_record_histories h
        USING nightingale.specialty_templates t
        WHERE h.account_id = t.account_id AND h.template_id = t.id
          AND t.specialty = 'general'
    """)
    op.execute("""
        DELETE FROM nightingale.specialty_records r
        USING nightingale.specialty_templates t
        WHERE r.account_id = t.account_id AND r.template_id = t.id
          AND t.specialty = 'general'
    """)
    op.execute("""
        DELETE FROM nightingale.specialty_template_fields f
        USING nightingale.specialty_templates t
        WHERE f.account_id = t.account_id AND f.template_id = t.id
          AND t.specialty = 'general'
    """)
    op.execute(
        "DELETE FROM nightingale.specialty_template_histories WHERE specialty = 'general'"
    )
    op.execute(
        "DELETE FROM nightingale.specialty_templates WHERE specialty = 'general'"
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute(
        "ALTER TABLE nightingale.specialty_template_histories ENABLE TRIGGER guard_history"
    )
    op.execute(
        "ALTER TABLE nightingale.specialty_record_histories ENABLE TRIGGER guard_history"
    )
    _replace_specialty_check("'dentistry', 'pediatrics'")

    # 6. patient_clinical_timeline
    op.execute(
        "DELETE FROM nightingale.patient_clinical_timeline "
        "WHERE entry_type IN ('encounter_diagnosis', 'general_physical_exam')"
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_check1", _PREV_TIMELINE_PAIRS
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _PREV_TIMELINE_TYPES)})",
    )

    # 5. general_physical_exams
    op.execute("DROP TABLE nightingale.general_physical_exams CASCADE")
    op.execute("DROP TABLE nightingale.general_physical_exam_histories")
    op.execute("DROP FUNCTION nightingale.check_general_physical_exam()")

    # 4. clinical_documents 1:1 satellite tables & checks
    for table in (
        "specialist_referral_details",
        "medical_certificate_details",
        "medical_leave_details",
    ):
        op.execute(f"DROP TABLE nightingale.{table}")
    op.execute("""
        DELETE FROM nightingale.patient_document_grants g
        USING nightingale.clinical_documents d
        WHERE g.account_id = d.account_id AND g.document_id = d.id
          AND d.document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')
    """)
    op.execute("""
        DELETE FROM nightingale.clinical_document_artifacts a
        USING nightingale.clinical_documents d
        WHERE a.account_id = d.account_id AND a.document_id = d.id
          AND d.document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')
    """)
    op.execute("""
        DELETE FROM nightingale.clinical_document_histories h
        USING nightingale.clinical_documents d
        WHERE h.account_id = d.account_id AND h.document_id = d.id
          AND d.document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')
    """)
    op.execute(
        "DELETE FROM nightingale.clinical_document_sequences "
        "WHERE document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')"
    )
    op.execute("""
        DELETE FROM nightingale.patient_clinical_timeline t
        USING nightingale.clinical_documents d
        WHERE t.account_id = d.account_id AND t.entry_type = 'clinical_document' AND t.entry_id = d.id
          AND d.document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')
    """)
    op.execute("""
        UPDATE nightingale.clinical_documents
        SET supersedes_document_id = NULL, superseded_by_document_id = NULL
        WHERE document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')
    """)
    op.execute(
        "DELETE FROM nightingale.clinical_documents "
        "WHERE document_type IN ('medical_leave', 'medical_certificate', 'specialist_referral')"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        "DROP CONSTRAINT IF EXISTS ck_clinical_document_sequences_type"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_document_sequences "
        f"ADD CONSTRAINT ck_clinical_document_sequences_type CHECK (document_type IN ({_OLD_DOC_TYPES}))"
    )
    _replace_copy_kind_check(_OLD_COPY_KINDS)
    _replace_doc_type_check(_OLD_DOC_TYPES)

    # 3. professionals credentials CD-O02
    op.execute("""
        ALTER TABLE nightingale.professionals
            DROP CONSTRAINT ck_professionals_subtitle,
            DROP CONSTRAINT ck_professionals_specialty_title,
            DROP CONSTRAINT ck_professionals_medical_board,
            DROP CONSTRAINT ck_professionals_license_mpps,
            DROP COLUMN professional_subtitle,
            DROP COLUMN specialty_title,
            DROP COLUMN medical_board_number,
            DROP COLUMN license_mpps
    """)

    # 2. encounter_diagnoses
    op.execute("DROP TABLE nightingale.encounter_diagnoses CASCADE")
    op.execute("DROP TABLE nightingale.encounter_diagnosis_histories")
    op.execute("DROP FUNCTION nightingale.check_encounter_diagnosis()")

    # 1. patient_conditions & patient_condition_histories
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_condition() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer; review_status text;
        BEGIN
            SELECT count(*) INTO entries FROM nightingale.patient_condition_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT version INTO current_version FROM nightingale.patient_conditions WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.patient_conditions c JOIN nightingale.patient_condition_histories h ON h.account_id=c.account_id AND h.id=c.id AND h.version=c.version WHERE c.account_id=NEW.account_id AND c.id=NEW.id AND c.name=h.name AND c.clinical_status=h.clinical_status AND c.verification_status=h.verification_status AND c.onset_date IS NOT DISTINCT FROM h.onset_date AND c.abatement_date IS NOT DISTINCT FROM h.abatement_date AND c.source_type=h.source_type AND c.correction_reason IS NOT DISTINCT FROM h.correction_reason)<>1 THEN
                RAISE EXCEPTION 'Condition and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_condition_histories
            DROP COLUMN icd10_display,
            DROP COLUMN icd10_code
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_conditions
            DROP CONSTRAINT uq_patient_conditions_account_id_patient,
            DROP CONSTRAINT ck_conditions_icd10_pair,
            DROP CONSTRAINT ck_conditions_icd10_display,
            DROP CONSTRAINT ck_conditions_icd10_code,
            DROP COLUMN icd10_display,
            DROP COLUMN icd10_code
    """)
