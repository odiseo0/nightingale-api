"""Add encounter formal closure (D62) and append-only clinical_encounter_addenda (Wave 3).

Revision ID: 20261227_03
Revises: 20261227_02
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261227_03"
down_revision: str | Sequence[str] | None = "20261227_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_ENCOUNTER_ACTIONS = "'created','updated','invalidated'"
_NEW_ENCOUNTER_ACTIONS = "'created','updated','closed','invalidated'"

_PREV_TIMELINE_TYPES = (
    "encounter",
    "encounter_diagnosis",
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
    "general_physical_exam",
    "pediatric_adolescent_assessment",
    "pediatric_development_assessment",
    "pediatric_screening",
)
_NEW_TIMELINE_TYPES = (*_PREV_TIMELINE_TYPES, "clinical_encounter_addendum")

_PREV_TIMELINE_PAIRS = """((entry_type='encounter' AND source_section='encounters')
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

_NEW_TIMELINE_PAIRS = """((entry_type='encounter' AND source_section='encounters')
     OR (entry_type='encounter_diagnosis' AND source_section='encounters')
     OR (entry_type='clinical_encounter_addendum' AND source_section='encounters')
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


def _replace_timeline_constraint(name: str, check_sql: str) -> None:
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline DROP CONSTRAINT IF EXISTS {name}"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline ADD CONSTRAINT {name} CHECK ({check_sql})"
    )


def _replace_history_action_check(allowed_sql: str) -> None:
    op.execute("""
        DO $$
        DECLARE
            constraint_name text;
        BEGIN
            FOR constraint_name IN
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                WHERE nsp.nspname = 'nightingale'
                  AND rel.relname = 'clinical_encounter_histories'
                  AND con.contype = 'c'
                  AND con.conkey = ARRAY[(
                      SELECT att.attnum
                      FROM pg_attribute att
                      WHERE att.attrelid = rel.oid
                        AND att.attname = 'action'
                        AND NOT att.attisdropped
                  )]
            LOOP
                EXECUTE format(
                    'ALTER TABLE nightingale.clinical_encounter_histories DROP CONSTRAINT %I',
                    constraint_name
                );
            END LOOP;
        END;
        $$;
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_encounter_histories "
        f"ADD CONSTRAINT ck_ench_action CHECK (action IN ({allowed_sql}))"
    )


def upgrade() -> None:
    op.execute("""
        ALTER TABLE nightingale.clinical_encounters
            ADD COLUMN clinical_lock_status text NOT NULL DEFAULT 'open'
                CONSTRAINT ck_encounters_lock_status
                CHECK (clinical_lock_status IN ('open','closed')),
            ADD COLUMN closed_at timestamptz
                CONSTRAINT ck_encounters_closed_at_finite
                CHECK (closed_at IS NULL OR isfinite(closed_at)),
            ADD COLUMN closed_by_user_id uuid,
            ADD CONSTRAINT ck_encounters_closure_fields
                CHECK (
                    (clinical_lock_status = 'open' AND closed_at IS NULL AND closed_by_user_id IS NULL)
                    OR (clinical_lock_status = 'closed' AND closed_at IS NOT NULL AND closed_by_user_id IS NOT NULL)
                ),
            ADD CONSTRAINT ck_encounters_closed_bounds
                CHECK (closed_at IS NULL OR closed_at BETWEEN created_at AND updated_at),
            ADD CONSTRAINT fk_encounters_closed_by
                FOREIGN KEY (account_id, closed_by_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT
    """)

    op.execute("""
        ALTER TABLE nightingale.clinical_encounter_histories
            ADD COLUMN clinical_lock_status text NOT NULL DEFAULT 'open'
                CONSTRAINT ck_ench_lock_status
                CHECK (clinical_lock_status IN ('open','closed')),
            ADD COLUMN closed_at timestamptz
                CONSTRAINT ck_ench_closed_at_finite
                CHECK (closed_at IS NULL OR isfinite(closed_at)),
            ADD COLUMN closed_by_user_id uuid,
            ADD CONSTRAINT ck_ench_closure_fields
                CHECK (
                    (clinical_lock_status = 'open' AND closed_at IS NULL AND closed_by_user_id IS NULL)
                    OR (clinical_lock_status = 'closed' AND closed_at IS NOT NULL AND closed_by_user_id IS NOT NULL)
                ),
            ADD CONSTRAINT ck_ench_closed_bounds
                CHECK (closed_at IS NULL OR closed_at <= changed_at)
    """)
    op.execute(
        "ALTER TABLE nightingale.clinical_encounter_histories "
        "ALTER COLUMN clinical_lock_status DROP DEFAULT"
    )
    _replace_history_action_check(_NEW_ENCOUNTER_ACTIONS)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_clinical_encounter() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer; max_history_version integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.clinical_encounters
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,max_history_version FROM nightingale.clinical_encounter_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR max_history_version IS DISTINCT FROM current_version
                OR (SELECT count(*) FROM nightingale.clinical_encounters e
                    JOIN nightingale.clinical_encounter_histories h ON h.account_id=e.account_id AND h.id=e.id AND h.version=e.version
                    WHERE e.account_id=NEW.account_id AND e.id=NEW.id
                    AND ROW(h.patient_id,h.appointment_id,h.attending_professional_id,h.assistant_user_id,h.occurred_at,h.ended_at,h.captured_at_local,h.reason,h.reason_source_type,h.history_present_illness,h.findings,h.assessment,h.indications,h.encounter_kind,h.informant_contact_id,h.ice_ideas,h.ice_concerns,h.ice_expectations,h.why_now_note,h.socrates_summary,h.is_adolescent_confidential,h.record_status,h.correction_reason,h.clinical_lock_status,h.closed_at,h.closed_by_user_id)
                        IS NOT DISTINCT FROM ROW(e.patient_id,e.appointment_id,e.attending_professional_id,e.assistant_user_id,e.occurred_at,e.ended_at,e.captured_at_local,e.reason,e.reason_source_type,e.history_present_illness,e.findings,e.assessment,e.indications,e.encounter_kind,e.informant_contact_id,e.ice_ideas,e.ice_concerns,e.ice_expectations,e.why_now_note,e.socrates_summary,e.is_adolescent_confidential,e.record_status,e.correction_reason,e.clinical_lock_status,e.closed_at,e.closed_by_user_id))<>1 THEN
                RAISE EXCEPTION 'Clinical encounter and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_encounter() FROM PUBLIC"
    )

    op.execute("""
        CREATE TABLE nightingale.clinical_encounter_addenda (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid NOT NULL,
            body text NOT NULL CONSTRAINT ck_enc_addenda_body CHECK (btrim(body) <> '' AND length(body) <= 4000),
            captured_at_local timestamptz CONSTRAINT ck_enc_addenda_captured_finite CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            is_adolescent_confidential boolean NOT NULL DEFAULT false,
            author_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(created_at)),
            version integer NOT NULL DEFAULT 1 CHECK (version = 1),
            CONSTRAINT uq_enc_addenda_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_enc_addenda_patient FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_addenda_encounter FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_addenda_author FOREIGN KEY (account_id, author_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_enc_addenda_receipt FOREIGN KEY (account_id, author_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)
    op.execute("""
        CREATE INDEX ix_enc_addenda_patient
            ON nightingale.clinical_encounter_addenda (account_id, patient_id, created_at, id)
    """)
    op.execute("""
        CREATE INDEX ix_enc_addenda_encounter
            ON nightingale.clinical_encounter_addenda (account_id, encounter_id, created_at, id)
    """)
    op.execute("""
        CREATE INDEX ix_enc_addenda_receipt
            ON nightingale.clinical_encounter_addenda (account_id, author_user_id, operation_id)
    """)
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.clinical_encounter_addenda "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.clinical_encounter_addenda TO nightingale_runtime"
    )

    _replace_timeline_constraint(
        "patient_clinical_timeline_check1", _NEW_TIMELINE_PAIRS
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _NEW_TIMELINE_TYPES)})",
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM nightingale.patient_clinical_timeline "
        "WHERE entry_type = 'clinical_encounter_addendum'"
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_check1", _PREV_TIMELINE_PAIRS
    )
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _PREV_TIMELINE_TYPES)})",
    )

    op.execute("DROP TABLE nightingale.clinical_encounter_addenda")

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_clinical_encounter() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.clinical_encounters
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.clinical_encounter_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.clinical_encounters e
                    JOIN nightingale.clinical_encounter_histories h ON h.account_id=e.account_id AND h.id=e.id AND h.version=e.version
                    WHERE e.account_id=NEW.account_id AND e.id=NEW.id
                    AND ROW(h.patient_id,h.appointment_id,h.attending_professional_id,h.assistant_user_id,h.occurred_at,h.ended_at,h.captured_at_local,h.reason,h.reason_source_type,h.history_present_illness,h.findings,h.assessment,h.indications,h.encounter_kind,h.informant_contact_id,h.ice_ideas,h.ice_concerns,h.ice_expectations,h.why_now_note,h.socrates_summary,h.is_adolescent_confidential,h.record_status,h.correction_reason)
                        IS NOT DISTINCT FROM ROW(e.patient_id,e.appointment_id,e.attending_professional_id,e.assistant_user_id,e.occurred_at,e.ended_at,e.captured_at_local,e.reason,e.reason_source_type,e.history_present_illness,e.findings,e.assessment,e.indications,e.encounter_kind,e.informant_contact_id,e.ice_ideas,e.ice_concerns,e.ice_expectations,e.why_now_note,e.socrates_summary,e.is_adolescent_confidential,e.record_status,e.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Clinical encounter and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_encounter() FROM PUBLIC"
    )

    _replace_history_action_check(_OLD_ENCOUNTER_ACTIONS)
    op.execute("""
        ALTER TABLE nightingale.clinical_encounter_histories
            DROP CONSTRAINT ck_ench_closed_bounds,
            DROP CONSTRAINT ck_ench_closure_fields,
            DROP CONSTRAINT ck_ench_closed_at_finite,
            DROP CONSTRAINT ck_ench_lock_status,
            DROP COLUMN closed_by_user_id,
            DROP COLUMN closed_at,
            DROP COLUMN clinical_lock_status
    """)
    op.execute("""
        ALTER TABLE nightingale.clinical_encounters
            DROP CONSTRAINT fk_encounters_closed_by,
            DROP CONSTRAINT ck_encounters_closed_bounds,
            DROP CONSTRAINT ck_encounters_closure_fields,
            DROP CONSTRAINT ck_encounters_closed_at_finite,
            DROP CONSTRAINT ck_encounters_lock_status,
            DROP COLUMN closed_by_user_id,
            DROP COLUMN closed_at,
            DROP COLUMN clinical_lock_status
    """)
