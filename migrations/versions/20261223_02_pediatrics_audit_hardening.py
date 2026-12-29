"""Pediatrics audit hardening (D54-D58): home_address length, timeline dev/screening,
deferred triggers/FKs on development & screenings, O4 screening fields, and puberty bounds.

Revision ID: 20261223_02
Revises: 20261223_01
Create Date: 2026-12-23
"""

from alembic import op

revision = "20261223_02"
down_revision = "20261223_01"
branch_labels = None
depends_on = None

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
)
_NEW_TIMELINE_TYPES = (
    *_PREV_TIMELINE_TYPES,
    "pediatric_development_assessment",
    "pediatric_screening",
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
     OR (entry_type='pediatric_adolescent_assessment' AND source_section='encounters'))"""

_NEW_TIMELINE_PAIRS = """((entry_type='encounter' AND source_section='encounters')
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

_PREV_INSTRUMENTS = (
    "'mchat_rf', 'asq3', 'phq9a', 'epds', "
    "'newborn_metabolic', 'newborn_hearing', 'newborn_pulse_ox', "
    "'red_reflex', 'visual_acuity', 'audiometry', 'hemoglobin_12m', "
    "'rop_screening', 'headsss'"
)
_NEW_INSTRUMENTS = f"{_PREV_INSTRUMENTS}, 'denver_ii', 'peds'"


def _replace_constraint(table: str, name: str, check_sql: str) -> None:
    op.execute(f"ALTER TABLE nightingale.{table} DROP CONSTRAINT IF EXISTS {name}")
    op.execute(
        f"ALTER TABLE nightingale.{table} ADD CONSTRAINT {name} CHECK ({check_sql})"
    )


def upgrade() -> None:
    # 1. account_patients.home_address <= 500 chars (AUD-56)
    op.execute(
        """
        ALTER TABLE nightingale.account_patients
        ADD CONSTRAINT ck_account_patients_home_addr_len
        CHECK (home_address IS NULL OR length(btrim(home_address)) <= 500)
        """
    )

    # 2. patient_clinical_timeline widening + backfill for dev & screenings (AUD-46)
    _replace_constraint(
        "patient_clinical_timeline",
        "patient_clinical_timeline_check1",
        _NEW_TIMELINE_PAIRS,
    )
    _replace_constraint(
        "patient_clinical_timeline",
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _NEW_TIMELINE_TYPES)})",
    )
    op.execute(
        """
        INSERT INTO nightingale.patient_clinical_timeline (
            account_id, patient_id, entry_type, entry_id, source_section,
            occurred_at, occurrence_date, date_precision, sort_key, accepted_at,
            entity_version, record_status, is_confidential
        )
        SELECT
            account_id, patient_id, 'pediatric_development_assessment', id, 'encounters',
            assessed_at, NULL, 'instant',
            to_char(assessed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'),
            updated_at, version, record_status, false
        FROM nightingale.pediatric_development_assessments
        ON CONFLICT (account_id, patient_id, entry_type, entry_id) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO nightingale.patient_clinical_timeline (
            account_id, patient_id, entry_type, entry_id, source_section,
            occurred_at, occurrence_date, date_precision, sort_key, accepted_at,
            entity_version, record_status, is_confidential
        )
        SELECT
            account_id, patient_id, 'pediatric_screening', id, 'encounters',
            screened_at, NULL, 'instant',
            to_char(screened_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'),
            updated_at, version, record_status, false
        FROM nightingale.pediatric_screenings
        ON CONFLICT (account_id, patient_id, entry_type, entry_id) DO NOTHING
        """
    )

    # 3. Harden pediatric_development_assessments & _histories (AUD-56)
    for table, pfx in (
        ("pediatric_development_assessments", "pda"),
        ("pediatric_development_assessment_histories", "pdah"),
    ):
        op.execute(
            f"""
            ALTER TABLE nightingale.{table}
            ADD CONSTRAINT ck_{pfx}_ms_no_trim_ws CHECK (
                array_to_string(milestones_achieved_codes, '|') !~ '(^\\s|\\s$|\\|\\s|\\s\\|)'
                AND array_to_string(milestones_pending_codes, '|') !~ '(^\\s|\\s$|\\|\\s|\\s\\|)'
            )
            """
        )

    op.execute(
        """
        ALTER TABLE nightingale.pediatric_development_assessments
            ADD CONSTRAINT fk_pda_encounter
                FOREIGN KEY (account_id, encounter_id, patient_id)
                REFERENCES nightingale.clinical_encounters(account_id, id, patient_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_pda_created_by
                FOREIGN KEY (account_id, created_by_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_pda_updated_by
                FOREIGN KEY (account_id, updated_by_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_development_assessment_histories
            ADD CONSTRAINT fk_pdah_actor
                FOREIGN KEY (account_id, actor_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_pdah_receipt
                FOREIGN KEY (account_id, actor_user_id, operation_id)
                REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION nightingale.check_pediatric_development_assessment()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; max_history_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version
                FROM nightingale.pediatric_development_assessments
                WHERE account_id = NEW.account_id AND id = NEW.id;
            SELECT count(*), max(version) INTO entries, max_history_version
                FROM nightingale.pediatric_development_assessment_histories
                WHERE account_id = NEW.account_id AND id = NEW.id;
            IF current_version IS NULL OR entries <> current_version
                OR max_history_version IS DISTINCT FROM current_version
                OR (
                    SELECT count(*)
                    FROM nightingale.pediatric_development_assessments c
                    JOIN nightingale.pediatric_development_assessment_histories h
                      ON h.account_id = c.account_id AND h.id = c.id AND h.version = c.version
                    WHERE c.account_id = NEW.account_id AND c.id = NEW.id
                      AND ROW(
                        h.patient_id, h.encounter_id, h.assessed_at, h.age_months_at_assessment,
                        h.gross_motor_status, h.fine_motor_status, h.language_hearing_status,
                        h.social_adaptive_status, h.regression_detected, h.regression_notes,
                        h.summary_notes, h.milestones_achieved_codes, h.milestones_pending_codes,
                        h.executive_function_notes, h.record_status, h.correction_reason
                      ) IS NOT DISTINCT FROM ROW(
                        c.patient_id, c.encounter_id, c.assessed_at, c.age_months_at_assessment,
                        c.gross_motor_status, c.fine_motor_status, c.language_hearing_status,
                        c.social_adaptive_status, c.regression_detected, c.regression_notes,
                        c.summary_notes, c.milestones_achieved_codes, c.milestones_pending_codes,
                        c.executive_function_notes, c.record_status, c.correction_reason
                      )
                ) <> 1 THEN
                RAISE EXCEPTION 'Pediatric development assessment and history disagree'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END; $$
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_pediatric_development_assessment() FROM PUBLIC"
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_pda_history_parity
        AFTER INSERT OR UPDATE ON nightingale.pediatric_development_assessments
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION nightingale.check_pediatric_development_assessment()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_pdah_history_parity
        AFTER INSERT ON nightingale.pediatric_development_assessment_histories
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION nightingale.check_pediatric_development_assessment()
        """
    )

    # 4. O4 screening columns, instrument check, btrim/uuidv7/isfinite/FKs/trigger (D57, AUD-56)
    _replace_constraint(
        "pediatric_screenings",
        "ps_instrument_code_check",
        f"instrument_code IN ({_NEW_INSTRUMENTS})",
    )
    _replace_constraint(
        "pediatric_screening_histories",
        "ck_psh_instrument_code",
        f"instrument_code IN ({_NEW_INSTRUMENTS})",
    )

    for table, pfx in (
        ("pediatric_screenings", "ps"),
        ("pediatric_screening_histories", "psh"),
    ):
        op.execute(
            f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN self_harm_ideation_positive boolean,
                ADD COLUMN asq3_communication_score smallint,
                ADD COLUMN asq3_gross_motor_score smallint,
                ADD COLUMN asq3_fine_motor_score smallint,
                ADD COLUMN asq3_problem_solving_score smallint,
                ADD COLUMN asq3_personal_social_score smallint,
                ADD CONSTRAINT ck_{pfx}_self_harm_inst CHECK (
                    self_harm_ideation_positive IS NULL
                    OR instrument_code IN ('phq9a', 'epds')
                ),
                ADD CONSTRAINT ck_{pfx}_asq3_comm CHECK (
                    asq3_communication_score IS NULL
                    OR (instrument_code = 'asq3' AND asq3_communication_score BETWEEN 0 AND 60)
                ),
                ADD CONSTRAINT ck_{pfx}_asq3_gross CHECK (
                    asq3_gross_motor_score IS NULL
                    OR (instrument_code = 'asq3' AND asq3_gross_motor_score BETWEEN 0 AND 60)
                ),
                ADD CONSTRAINT ck_{pfx}_asq3_fine CHECK (
                    asq3_fine_motor_score IS NULL
                    OR (instrument_code = 'asq3' AND asq3_fine_motor_score BETWEEN 0 AND 60)
                ),
                ADD CONSTRAINT ck_{pfx}_asq3_prob CHECK (
                    asq3_problem_solving_score IS NULL
                    OR (instrument_code = 'asq3' AND asq3_problem_solving_score BETWEEN 0 AND 60)
                ),
                ADD CONSTRAINT ck_{pfx}_asq3_pers CHECK (
                    asq3_personal_social_score IS NULL
                    OR (instrument_code = 'asq3' AND asq3_personal_social_score BETWEEN 0 AND 60)
                ),
                ADD CONSTRAINT ck_{pfx}_domain_btrim CHECK (
                    domain_summary IS NULL OR btrim(domain_summary) <> ''
                ),
                ADD CONSTRAINT ck_{pfx}_followup_btrim CHECK (
                    follow_up_note IS NULL OR btrim(follow_up_note) <> ''
                ),
                ADD CONSTRAINT ck_{pfx}_corr_btrim CHECK (
                    correction_reason IS NULL OR btrim(correction_reason) <> ''
                ),
                ADD CONSTRAINT ck_{pfx}_screened_finite CHECK (isfinite(screened_at))
            """
        )

    op.execute(
        """
        ALTER TABLE nightingale.pediatric_screenings
            ADD CONSTRAINT ck_ps_id_v7 CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            ADD CONSTRAINT ck_ps_created_finite CHECK (isfinite(created_at)),
            ADD CONSTRAINT ck_ps_updated_finite CHECK (isfinite(updated_at) AND updated_at >= created_at),
            ADD CONSTRAINT fk_ps_encounter
                FOREIGN KEY (account_id, encounter_id, patient_id)
                REFERENCES nightingale.clinical_encounters(account_id, id, patient_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_ps_created_by
                FOREIGN KEY (account_id, created_by_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_ps_updated_by
                FOREIGN KEY (account_id, updated_by_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_screening_histories
            ADD CONSTRAINT ck_psh_changed_finite CHECK (isfinite(changed_at)),
            ADD CONSTRAINT fk_psh_actor
                FOREIGN KEY (account_id, actor_user_id)
                REFERENCES nightingale.account_memberships(account_id, user_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            ADD CONSTRAINT fk_psh_receipt
                FOREIGN KEY (account_id, actor_user_id, operation_id)
                REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION nightingale.check_pediatric_screening()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; max_history_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version
                FROM nightingale.pediatric_screenings
                WHERE account_id = NEW.account_id AND id = NEW.id;
            SELECT count(*), max(version) INTO entries, max_history_version
                FROM nightingale.pediatric_screening_histories
                WHERE account_id = NEW.account_id AND id = NEW.id;
            IF current_version IS NULL OR entries <> current_version
                OR max_history_version IS DISTINCT FROM current_version
                OR (
                    SELECT count(*)
                    FROM nightingale.pediatric_screenings c
                    JOIN nightingale.pediatric_screening_histories h
                      ON h.account_id = c.account_id AND h.id = c.id AND h.version = c.version
                    WHERE c.account_id = NEW.account_id AND c.id = NEW.id
                      AND ROW(
                        h.patient_id, h.encounter_id, h.instrument_code, h.screened_at,
                        h.raw_score, h.risk_band, h.self_harm_ideation_positive,
                        h.asq3_communication_score, h.asq3_gross_motor_score,
                        h.asq3_fine_motor_score, h.asq3_problem_solving_score,
                        h.asq3_personal_social_score, h.domain_summary, h.follow_up_note,
                        h.record_status, h.correction_reason
                      ) IS NOT DISTINCT FROM ROW(
                        c.patient_id, c.encounter_id, c.instrument_code, c.screened_at,
                        c.raw_score, c.risk_band, c.self_harm_ideation_positive,
                        c.asq3_communication_score, c.asq3_gross_motor_score,
                        c.asq3_fine_motor_score, c.asq3_problem_solving_score,
                        c.asq3_personal_social_score, c.domain_summary, c.follow_up_note,
                        c.record_status, c.correction_reason
                      )
                ) <> 1 THEN
                RAISE EXCEPTION 'Pediatric screening and history disagree'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END; $$
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_pediatric_screening() FROM PUBLIC"
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_ps_history_parity
        AFTER INSERT OR UPDATE ON nightingale.pediatric_screenings
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION nightingale.check_pediatric_screening()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_psh_history_parity
        AFTER INSERT ON nightingale.pediatric_screening_histories
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION nightingale.check_pediatric_screening()
        """
    )

    # 5. Precocious puberty lower bound 1.0y on thelarche/pubarche (AUD-29)
    for table, pfx in (
        ("pediatric_adolescent_assessments", "ped_adol"),
        ("pediatric_adolescent_assessment_histories", "ped_adolh"),
    ):
        _replace_constraint(
            table,
            f"ck_{pfx}_thel",
            "thelarche_age_years IS NULL OR thelarche_age_years BETWEEN 1.0 AND 20.0",
        )
        _replace_constraint(
            table,
            f"ck_{pfx}_pub",
            "pubarche_age_years IS NULL OR pubarche_age_years BETWEEN 1.0 AND 20.0",
        )


def downgrade() -> None:
    for table, pfx in (
        ("pediatric_adolescent_assessment_histories", "ped_adolh"),
        ("pediatric_adolescent_assessments", "ped_adol"),
    ):
        _replace_constraint(
            table,
            f"ck_{pfx}_pub",
            "pubarche_age_years IS NULL OR pubarche_age_years BETWEEN 4.0 AND 20.0",
        )
        _replace_constraint(
            table,
            f"ck_{pfx}_thel",
            "thelarche_age_years IS NULL OR thelarche_age_years BETWEEN 4.0 AND 20.0",
        )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_psh_history_parity ON nightingale.pediatric_screening_histories"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ps_history_parity ON nightingale.pediatric_screenings"
    )
    op.execute("DROP FUNCTION IF EXISTS nightingale.check_pediatric_screening()")
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_screening_histories
            DROP CONSTRAINT IF EXISTS fk_psh_receipt,
            DROP CONSTRAINT IF EXISTS fk_psh_actor,
            DROP CONSTRAINT IF EXISTS ck_psh_changed_finite
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_screenings
            DROP CONSTRAINT IF EXISTS fk_ps_updated_by,
            DROP CONSTRAINT IF EXISTS fk_ps_created_by,
            DROP CONSTRAINT IF EXISTS fk_ps_encounter,
            DROP CONSTRAINT IF EXISTS ck_ps_updated_finite,
            DROP CONSTRAINT IF EXISTS ck_ps_created_finite,
            DROP CONSTRAINT IF EXISTS ck_ps_id_v7
        """
    )
    for table, pfx in (
        ("pediatric_screening_histories", "psh"),
        ("pediatric_screenings", "ps"),
    ):
        op.execute(
            f"""
            ALTER TABLE nightingale.{table}
                DROP CONSTRAINT IF EXISTS ck_{pfx}_screened_finite,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_corr_btrim,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_followup_btrim,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_domain_btrim,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_asq3_pers,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_asq3_prob,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_asq3_fine,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_asq3_gross,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_asq3_comm,
                DROP CONSTRAINT IF EXISTS ck_{pfx}_self_harm_inst,
                DROP COLUMN IF EXISTS asq3_personal_social_score,
                DROP COLUMN IF EXISTS asq3_problem_solving_score,
                DROP COLUMN IF EXISTS asq3_fine_motor_score,
                DROP COLUMN IF EXISTS asq3_gross_motor_score,
                DROP COLUMN IF EXISTS asq3_communication_score,
                DROP COLUMN IF EXISTS self_harm_ideation_positive
            """
        )
    _replace_constraint(
        "pediatric_screening_histories",
        "ck_psh_instrument_code",
        f"instrument_code IN ({_PREV_INSTRUMENTS})",
    )
    _replace_constraint(
        "pediatric_screenings",
        "ps_instrument_code_check",
        f"instrument_code IN ({_PREV_INSTRUMENTS})",
    )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_pdah_history_parity ON nightingale.pediatric_development_assessment_histories"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_pda_history_parity ON nightingale.pediatric_development_assessments"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS nightingale.check_pediatric_development_assessment()"
    )
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_development_assessment_histories
            DROP CONSTRAINT IF EXISTS fk_pdah_receipt,
            DROP CONSTRAINT IF EXISTS fk_pdah_actor
        """
    )
    op.execute(
        """
        ALTER TABLE nightingale.pediatric_development_assessments
            DROP CONSTRAINT IF EXISTS fk_pda_updated_by,
            DROP CONSTRAINT IF EXISTS fk_pda_created_by,
            DROP CONSTRAINT IF EXISTS fk_pda_encounter
        """
    )
    for table, pfx in (
        ("pediatric_development_assessment_histories", "pdah"),
        ("pediatric_development_assessments", "pda"),
    ):
        op.execute(
            f"ALTER TABLE nightingale.{table} DROP CONSTRAINT IF EXISTS ck_{pfx}_ms_no_trim_ws"
        )

    op.execute(
        """
        DELETE FROM nightingale.patient_clinical_timeline
        WHERE entry_type IN ('pediatric_development_assessment', 'pediatric_screening')
        """
    )
    _replace_constraint(
        "patient_clinical_timeline",
        "patient_clinical_timeline_check1",
        _PREV_TIMELINE_PAIRS,
    )
    _replace_constraint(
        "patient_clinical_timeline",
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(x) for x in _PREV_TIMELINE_TYPES)})",
    )
    op.execute(
        "ALTER TABLE nightingale.account_patients DROP CONSTRAINT IF EXISTS ck_account_patients_home_addr_len"
    )
