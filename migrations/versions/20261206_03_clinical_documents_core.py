"""clinical documents core tables, permissions, timeline and sequences

Revision ID: 20261206_03
Revises: 20261206_02
Create Date: 2026-12-06 14:00:00
"""

from alembic import op

revision = "20261206_03"
down_revision = "20261206_02"
branch_labels = None
depends_on = None

GRANTS = (
    ("clinical_documents", "SELECT,INSERT,UPDATE"),
    ("prescription_items", "SELECT,INSERT,UPDATE,DELETE"),
    ("diagnostic_order_items", "SELECT,INSERT,UPDATE,DELETE"),
    ("clinical_document_histories", "SELECT,INSERT"),
    ("clinical_document_sequences", "SELECT,INSERT,UPDATE"),
    ("clinical_document_artifacts", "SELECT,INSERT,UPDATE"),
    ("patient_document_grants", "SELECT,INSERT,UPDATE"),
)

PREVIOUS_AUDIENCES = (
    "members",
    "owner",
    "clinical_profile",
    "clinical_conditions",
    "clinical_allergies",
    "clinical_encounters",
    "clinical_notes",
    "clinical_measurements",
    "clinical_immunizations",
    "clinical_antecedents",
    "clinical_declared_medications",
    "clinical_care_plans",
    "clinical_diagnostic_reports",
    "clinical_specialty_templates",
    "billing",
)
AUDIENCES = (*PREVIOUS_AUDIENCES, "clinical_documents")

PREVIOUS_ENTRY_TYPES = (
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
)
ENTRY_TYPES = (*PREVIOUS_ENTRY_TYPES, "clinical_document")

PREVIOUS_SECTIONS = (
    "encounters",
    "notes",
    "measurements",
    "immunizations",
    "antecedents",
    "conditions",
    "allergies",
    "declared_medications",
    "care_plans",
    "diagnostic_reports",
    "specialty_templates",
)
SECTIONS = (*PREVIOUS_SECTIONS, "clinical_documents")

PREVIOUS_PAIRS = """((entry_type='encounter' AND source_section='encounters')
     OR (entry_type='note' AND source_section='notes')
     OR (entry_type='measurement' AND source_section='measurements')
     OR (entry_type='immunization' AND source_section='immunizations')
     OR (entry_type='antecedent' AND source_section='antecedents')
     OR (entry_type='condition' AND source_section='conditions')
     OR (entry_type='allergy_intolerance' AND source_section='allergies')
     OR (entry_type='declared_medication' AND source_section='declared_medications')
     OR (entry_type='care_plan' AND source_section='care_plans')
     OR (entry_type='diagnostic_report' AND source_section='diagnostic_reports')
     OR (entry_type='specialty_record' AND source_section='specialty_templates'))"""

PAIRS = """((entry_type='encounter' AND source_section='encounters')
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
     OR (entry_type='clinical_document' AND source_section='clinical_documents'))"""


def _replace_timeline_constraint(name: str, check_sql: str) -> None:
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline DROP CONSTRAINT {name}"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline ADD CONSTRAINT {name} CHECK ({check_sql})"
    )


def upgrade():
    statements = """
        CREATE TABLE nightingale.clinical_documents (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            document_type text NOT NULL,
            status text NOT NULL DEFAULT 'draft',
            appointment_id uuid,
            encounter_id uuid,
            professional_id uuid,
            draft_author_user_id uuid NOT NULL REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            issued_by_user_id uuid REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            document_number text,
            issued_at timestamptz,
            issued_date date,
            issued_time_zone text,
            general_instructions text,
            clinical_reason text,
            header_snapshot_json jsonb,
            professional_snapshot_json jsonb,
            patient_snapshot_json jsonb,
            template_version text NOT NULL DEFAULT 'v1',
            qr_token_hash text,
            supersedes_document_id uuid REFERENCES nightingale.clinical_documents(id) ON DELETE RESTRICT,
            superseded_by_document_id uuid REFERENCES nightingale.clinical_documents(id) ON DELETE RESTRICT,
            voided_at timestamptz,
            void_reason text,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            version integer NOT NULL DEFAULT 1,
            FOREIGN KEY (account_id, patient_id)
                REFERENCES nightingale.account_patients(account_id, patient_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (account_id, appointment_id, patient_id)
                REFERENCES nightingale.appointments(account_id, id, patient_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (account_id, encounter_id, patient_id)
                REFERENCES nightingale.clinical_encounters(account_id, id, patient_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (account_id, professional_id)
                REFERENCES nightingale.account_professionals(account_id, professional_id)
                ON DELETE RESTRICT,
            CONSTRAINT uq_clinical_documents_id_account UNIQUE (id, account_id),
            CONSTRAINT uq_clinical_documents_id_account_type UNIQUE (id, account_id, document_type),
            CONSTRAINT ck_clinical_documents_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_clinical_documents_type CHECK (
                document_type IN ('prescription', 'diagnostic_order')
            ),
            CONSTRAINT ck_clinical_documents_status CHECK (
                status IN ('draft', 'issued', 'superseded', 'voided')
            ),
            CONSTRAINT ck_clinical_documents_general_instructions CHECK (
                general_instructions IS NULL OR btrim(general_instructions) <> ''
            ),
            CONSTRAINT ck_clinical_documents_clinical_reason CHECK (
                clinical_reason IS NULL OR btrim(clinical_reason) <> ''
            ),
            CONSTRAINT ck_clinical_documents_template_version CHECK (
                btrim(template_version) <> ''
            ),
            CONSTRAINT ck_clinical_documents_qr_token_hash CHECK (
                qr_token_hash IS NULL OR qr_token_hash ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_clinical_documents_issued_at_finite CHECK (
                issued_at IS NULL OR isfinite(issued_at)
            ),
            CONSTRAINT ck_clinical_documents_voided_at_finite CHECK (
                voided_at IS NULL OR isfinite(voided_at)
            ),
            CONSTRAINT ck_clinical_documents_issued_fields CHECK (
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
            ),
            CONSTRAINT ck_clinical_documents_diagnostic_reason_issued CHECK (
                status = 'draft' OR document_type <> 'diagnostic_order' OR clinical_reason IS NOT NULL
            ),
            CONSTRAINT ck_clinical_documents_voided_fields CHECK (
                status <> 'voided' OR (voided_at IS NOT NULL AND void_reason IS NOT NULL AND btrim(void_reason) <> '')
            ),
            CONSTRAINT ck_clinical_documents_created_at_finite CHECK (isfinite(created_at)),
            CONSTRAINT ck_clinical_documents_updated_at_finite CHECK (
                isfinite(updated_at) AND updated_at >= created_at
            ),
            CONSTRAINT ck_clinical_documents_version CHECK (version > 0)
        );
        CREATE UNIQUE INDEX uq_clinical_documents_number
            ON nightingale.clinical_documents (account_id, document_number)
            WHERE document_number IS NOT NULL;
        CREATE UNIQUE INDEX uq_clinical_documents_qr_hash
            ON nightingale.clinical_documents (qr_token_hash)
            WHERE qr_token_hash IS NOT NULL;
        CREATE INDEX ix_clinical_documents_patient
            ON nightingale.clinical_documents (account_id, patient_id, created_at DESC);
        CREATE INDEX ix_clinical_documents_status
            ON nightingale.clinical_documents (account_id, status, created_at DESC);

        CREATE TABLE nightingale.prescription_items (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            document_type text NOT NULL DEFAULT 'prescription',
            position integer NOT NULL,
            medication_name text NOT NULL,
            strength text,
            dosage_form text,
            dosage_instructions text NOT NULL,
            route text,
            frequency text,
            duration text,
            quantity text,
            item_notes text,
            FOREIGN KEY (document_id, account_id, document_type)
                REFERENCES nightingale.clinical_documents(id, account_id, document_type)
                ON DELETE RESTRICT,
            CONSTRAINT uq_prescription_items_doc_position UNIQUE (document_id, position),
            CONSTRAINT ck_prescription_items_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_prescription_items_type CHECK (document_type = 'prescription'),
            CONSTRAINT ck_prescription_items_position CHECK (position > 0),
            CONSTRAINT ck_prescription_items_medication_name CHECK (btrim(medication_name) <> ''),
            CONSTRAINT ck_prescription_items_dosage_instructions CHECK (btrim(dosage_instructions) <> '')
        );
        CREATE INDEX ix_prescription_items_document
            ON nightingale.prescription_items (document_id, position);

        CREATE TABLE nightingale.diagnostic_order_items (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            document_type text NOT NULL DEFAULT 'diagnostic_order',
            position integer NOT NULL,
            exam_name text NOT NULL,
            item_notes text,
            FOREIGN KEY (document_id, account_id, document_type)
                REFERENCES nightingale.clinical_documents(id, account_id, document_type)
                ON DELETE RESTRICT,
            CONSTRAINT uq_diagnostic_order_items_doc_position UNIQUE (document_id, position),
            CONSTRAINT ck_diagnostic_order_items_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_diagnostic_order_items_type CHECK (document_type = 'diagnostic_order'),
            CONSTRAINT ck_diagnostic_order_items_position CHECK (position > 0),
            CONSTRAINT ck_diagnostic_order_items_exam_name CHECK (btrim(exam_name) <> '')
        );
        CREATE INDEX ix_diagnostic_order_items_document
            ON nightingale.diagnostic_order_items (document_id, position);

        CREATE TABLE nightingale.clinical_document_histories (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            version integer NOT NULL,
            event_kind text NOT NULL,
            actor_user_id uuid NOT NULL REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            operation_id uuid,
            snapshot_json jsonb NOT NULL,
            reason text,
            occurred_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (document_id, account_id)
                REFERENCES nightingale.clinical_documents(id, account_id)
                ON DELETE RESTRICT,
            CONSTRAINT ck_clinical_document_histories_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_clinical_document_histories_version CHECK (version > 0),
            CONSTRAINT ck_clinical_document_histories_event_kind CHECK (
                event_kind IN ('created', 'updated', 'issued', 'superseded', 'voided')
            ),
            CONSTRAINT ck_clinical_document_histories_reason CHECK (
                reason IS NULL OR btrim(reason) <> ''
            ),
            CONSTRAINT ck_clinical_document_histories_occurred_at_finite CHECK (isfinite(occurred_at))
        );
        CREATE INDEX ix_clinical_document_histories_document
            ON nightingale.clinical_document_histories (document_id, occurred_at);

        CREATE TABLE nightingale.clinical_document_sequences (
            account_id uuid NOT NULL REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            document_type text NOT NULL,
            sequence_year integer NOT NULL,
            last_value integer NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (account_id, document_type, sequence_year),
            CONSTRAINT ck_clinical_document_sequences_type CHECK (
                document_type IN ('prescription', 'diagnostic_order')
            ),
            CONSTRAINT ck_clinical_document_sequences_year CHECK (sequence_year >= 2020),
            CONSTRAINT ck_clinical_document_sequences_last_value CHECK (last_value >= 0),
            CONSTRAINT ck_clinical_document_sequences_updated_at_finite CHECK (isfinite(updated_at))
        );

        CREATE TABLE nightingale.clinical_document_artifacts (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            document_id uuid NOT NULL,
            copy_kind text NOT NULL,
            template_version text NOT NULL DEFAULT 'v1',
            status text NOT NULL DEFAULT 'pending',
            storage_key text,
            content_type text,
            sha256 text,
            byte_size bigint,
            attempt_count integer NOT NULL DEFAULT 0,
            last_error_code text,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (document_id, account_id)
                REFERENCES nightingale.clinical_documents(id, account_id)
                ON DELETE RESTRICT,
            CONSTRAINT uq_clinical_document_artifacts_copy UNIQUE (document_id, copy_kind, template_version),
            CONSTRAINT ck_clinical_document_artifacts_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_clinical_document_artifacts_copy_kind CHECK (
                copy_kind IN ('pharmacy', 'patient', 'diagnostic_order')
            ),
            CONSTRAINT ck_clinical_document_artifacts_status CHECK (
                status IN ('pending', 'ready', 'failed')
            ),
            CONSTRAINT ck_clinical_document_artifacts_sha256 CHECK (
                sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_clinical_document_artifacts_byte_size CHECK (
                byte_size IS NULL OR byte_size >= 0
            ),
            CONSTRAINT ck_clinical_document_artifacts_attempt_count CHECK (attempt_count >= 0),
            CONSTRAINT ck_clinical_document_artifacts_created_at_finite CHECK (isfinite(created_at)),
            CONSTRAINT ck_clinical_document_artifacts_updated_at_finite CHECK (
                isfinite(updated_at) AND updated_at >= created_at
            )
        );
        CREATE INDEX ix_clinical_document_artifacts_document
            ON nightingale.clinical_document_artifacts (document_id, copy_kind);

        CREATE TABLE nightingale.patient_document_grants (
            id uuid PRIMARY KEY,
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            document_id uuid NOT NULL,
            appointment_id uuid,
            secret_hash text NOT NULL,
            actions text[] NOT NULL,
            expires_at timestamptz,
            revoked_at timestamptz,
            created_by_user_id uuid NOT NULL REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (account_id, patient_id)
                REFERENCES nightingale.account_patients(account_id, patient_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (document_id, account_id)
                REFERENCES nightingale.clinical_documents(id, account_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (account_id, appointment_id, patient_id)
                REFERENCES nightingale.appointments(account_id, id, patient_id)
                ON DELETE RESTRICT,
            CONSTRAINT uq_patient_document_grants_secret_hash UNIQUE (secret_hash),
            CONSTRAINT ck_patient_document_grants_uuidv7 CHECK (
                substring(id::text from 15 for 1)='7'
                AND substring(id::text from 20 for 1) IN ('8','9','a','b')
            ),
            CONSTRAINT ck_patient_document_grants_secret_hash CHECK (
                secret_hash ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_patient_document_grants_actions CHECK (
                cardinality(actions) > 0 AND actions <@ ARRAY['read_document', 'download_pdf']::text[]
            ),
            CONSTRAINT ck_patient_document_grants_expires_at_finite CHECK (
                expires_at IS NULL OR isfinite(expires_at)
            ),
            CONSTRAINT ck_patient_document_grants_revoked_at_finite CHECK (
                revoked_at IS NULL OR isfinite(revoked_at)
            ),
            CONSTRAINT ck_patient_document_grants_created_at_finite CHECK (isfinite(created_at)),
            CONSTRAINT ck_patient_document_grants_updated_at_finite CHECK (
                isfinite(updated_at) AND updated_at >= created_at
            )
        );
        CREATE INDEX ix_patient_document_grants_document
            ON nightingale.patient_document_grants (document_id, created_at DESC);

        ALTER TABLE nightingale.account_memberships
            ADD COLUMN clinical_documents_read_access text NOT NULL DEFAULT 'none'
                CONSTRAINT ck_account_memberships_clinical_documents_read
                CHECK (clinical_documents_read_access IN ('none', 'granted')),
            ADD COLUMN clinical_documents_draft_access text NOT NULL DEFAULT 'none'
                CONSTRAINT ck_account_memberships_clinical_documents_draft
                CHECK (clinical_documents_draft_access IN ('none', 'granted'))
    """

    for statement in statements.split(";"):
        if statement.strip():
            op.execute(statement)

    op.execute(
        "ALTER TABLE nightingale.change_log DROP CONSTRAINT change_log_audience_check"
    )
    audiences = ",".join(f"'{item}'" for item in AUDIENCES)
    op.execute(
        f"ALTER TABLE nightingale.change_log ADD CONSTRAINT change_log_audience_check CHECK (audience IN ({audiences}))"
    )

    _replace_timeline_constraint("patient_clinical_timeline_check1", PAIRS)
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(item) for item in ENTRY_TYPES)})",
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_source_section_check",
        f"source_section IN ({','.join(repr(item) for item in SECTIONS)})",
    )

    for table, privileges in GRANTS:
        op.execute(f"GRANT {privileges} ON nightingale.{table} TO nightingale_runtime")


def downgrade():
    for table, privileges in GRANTS:
        op.execute(
            f"REVOKE {privileges} ON nightingale.{table} FROM nightingale_runtime"
        )

    _replace_timeline_constraint("patient_clinical_timeline_check1", PREVIOUS_PAIRS)
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(item) for item in PREVIOUS_ENTRY_TYPES)})",
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_source_section_check",
        f"source_section IN ({','.join(repr(item) for item in PREVIOUS_SECTIONS)})",
    )

    op.execute(
        "ALTER TABLE nightingale.change_log DROP CONSTRAINT change_log_audience_check"
    )
    previous_audiences = ",".join(f"'{item}'" for item in PREVIOUS_AUDIENCES)
    op.execute(
        f"ALTER TABLE nightingale.change_log ADD CONSTRAINT change_log_audience_check CHECK (audience IN ({previous_audiences}))"
    )

    op.execute(
        """
        ALTER TABLE nightingale.account_memberships
            DROP COLUMN clinical_documents_draft_access,
            DROP COLUMN clinical_documents_read_access
        """
    )

    op.execute("DROP TABLE nightingale.patient_document_grants")
    op.execute("DROP TABLE nightingale.clinical_document_artifacts")
    op.execute("DROP TABLE nightingale.clinical_document_sequences")
    op.execute("DROP TABLE nightingale.clinical_document_histories")
    op.execute("DROP TABLE nightingale.diagnostic_order_items")
    op.execute("DROP TABLE nightingale.prescription_items")
    op.execute("DROP TABLE nightingale.clinical_documents")
