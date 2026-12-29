"""Extend clinical_encounters (dual kind, informant, ICE/SOCRATES) and pediatric development/screenings."""

from alembic import op

revision = "20261221_03"
down_revision = "20261221_02"
branch_labels = None
depends_on = None

_OLD_SCREENING_INSTRUMENTS = (
    "'mchat_rf', 'asq3', 'phq9a', 'epds', "
    "'newborn_metabolic', 'newborn_hearing', 'newborn_pulse_ox', "
    "'red_reflex', 'visual_acuity', 'audiometry', 'hemoglobin_12m'"
)
_NEW_SCREENING_INSTRUMENTS = f"{_OLD_SCREENING_INSTRUMENTS}, 'rop_screening', 'headsss'"


def upgrade() -> None:
    for table, pfx in (
        ("clinical_encounters", "ce"),
        ("clinical_encounter_histories", "ceh"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN encounter_kind text
                    CONSTRAINT ck_{pfx}_encounter_kind
                    CHECK (encounter_kind IS NULL OR encounter_kind IN ('general','well_child','morbidity')),
                ADD COLUMN informant_contact_id uuid,
                ADD COLUMN ice_ideas text
                    CONSTRAINT ck_{pfx}_ice_ideas
                    CHECK (ice_ideas IS NULL OR btrim(ice_ideas) <> ''),
                ADD COLUMN ice_concerns text
                    CONSTRAINT ck_{pfx}_ice_concerns
                    CHECK (ice_concerns IS NULL OR btrim(ice_concerns) <> ''),
                ADD COLUMN ice_expectations text
                    CONSTRAINT ck_{pfx}_ice_expectations
                    CHECK (ice_expectations IS NULL OR btrim(ice_expectations) <> ''),
                ADD COLUMN why_now_note text
                    CONSTRAINT ck_{pfx}_why_now_note
                    CHECK (why_now_note IS NULL OR btrim(why_now_note) <> ''),
                ADD COLUMN socrates_summary text
                    CONSTRAINT ck_{pfx}_socrates_summary
                    CHECK (socrates_summary IS NULL OR btrim(socrates_summary) <> '')
        """)

    op.execute("""
        ALTER TABLE nightingale.clinical_encounters
            ADD CONSTRAINT fk_ce_informant_contact
            FOREIGN KEY (account_id, informant_contact_id)
            REFERENCES nightingale.contact_people(account_id, id)
            ON DELETE RESTRICT
    """)
    op.execute(
        "CREATE INDEX ix_clinical_encounters_informant "
        "ON nightingale.clinical_encounters (account_id, informant_contact_id) "
        "WHERE informant_contact_id IS NOT NULL"
    )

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
                    AND ROW(h.patient_id,h.appointment_id,h.attending_professional_id,h.assistant_user_id,h.occurred_at,h.ended_at,h.captured_at_local,h.reason,h.reason_source_type,h.history_present_illness,h.findings,h.assessment,h.indications,h.encounter_kind,h.informant_contact_id,h.ice_ideas,h.ice_concerns,h.ice_expectations,h.why_now_note,h.socrates_summary,h.record_status,h.correction_reason)
                        IS NOT DISTINCT FROM ROW(e.patient_id,e.appointment_id,e.attending_professional_id,e.assistant_user_id,e.occurred_at,e.ended_at,e.captured_at_local,e.reason,e.reason_source_type,e.history_present_illness,e.findings,e.assessment,e.indications,e.encounter_kind,e.informant_contact_id,e.ice_ideas,e.ice_concerns,e.ice_expectations,e.why_now_note,e.socrates_summary,e.record_status,e.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Clinical encounter and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_encounter() FROM PUBLIC"
    )

    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings DROP CONSTRAINT IF EXISTS ps_instrument_code_check"
    )
    op.execute(
        f"ALTER TABLE nightingale.pediatric_screenings "
        f"ADD CONSTRAINT ps_instrument_code_check CHECK (instrument_code IN ({_NEW_SCREENING_INSTRUMENTS}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.pediatric_screening_histories "
        f"ADD CONSTRAINT ck_psh_instrument_code CHECK (instrument_code IN ({_NEW_SCREENING_INSTRUMENTS}))"
    )

    for table, pfx in (
        ("pediatric_development_assessments", "pda"),
        ("pediatric_development_assessment_histories", "pdah"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN milestones_achieved_codes text[] NOT NULL DEFAULT ARRAY[]::text[],
                ADD COLUMN milestones_pending_codes text[] NOT NULL DEFAULT ARRAY[]::text[],
                ADD COLUMN executive_function_notes text
                    CONSTRAINT ck_{pfx}_exec_fn_notes
                    CHECK (executive_function_notes IS NULL OR btrim(executive_function_notes) <> ''),
                ADD CONSTRAINT ck_{pfx}_milestones_disjoint
                    CHECK (NOT (milestones_achieved_codes && milestones_pending_codes)),
                ADD CONSTRAINT ck_{pfx}_milestones_nonempty
                    CHECK (
                        array_position(milestones_achieved_codes, NULL) IS NULL
                        AND array_position(milestones_achieved_codes, '') IS NULL
                        AND array_position(milestones_pending_codes, NULL) IS NULL
                        AND array_position(milestones_pending_codes, '') IS NULL
                    )
        """)


def downgrade() -> None:
    for table, pfx in (
        ("pediatric_development_assessment_histories", "pdah"),
        ("pediatric_development_assessments", "pda"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                DROP CONSTRAINT ck_{pfx}_milestones_nonempty,
                DROP CONSTRAINT ck_{pfx}_milestones_disjoint,
                DROP CONSTRAINT ck_{pfx}_exec_fn_notes,
                DROP COLUMN executive_function_notes,
                DROP COLUMN milestones_pending_codes,
                DROP COLUMN milestones_achieved_codes
        """)

    op.execute(
        "ALTER TABLE nightingale.pediatric_screening_histories DROP CONSTRAINT ck_psh_instrument_code"
    )
    op.execute(
        "ALTER TABLE nightingale.pediatric_screenings DROP CONSTRAINT IF EXISTS ps_instrument_code_check"
    )
    op.execute(
        f"ALTER TABLE nightingale.pediatric_screenings "
        f"ADD CONSTRAINT ps_instrument_code_check CHECK (instrument_code IN ({_OLD_SCREENING_INSTRUMENTS}))"
    )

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
                    AND ROW(h.patient_id,h.appointment_id,h.attending_professional_id,h.assistant_user_id,h.occurred_at,h.ended_at,h.captured_at_local,h.reason,h.reason_source_type,h.history_present_illness,h.findings,h.assessment,h.indications,h.record_status,h.correction_reason)
                        IS NOT DISTINCT FROM ROW(e.patient_id,e.appointment_id,e.attending_professional_id,e.assistant_user_id,e.occurred_at,e.ended_at,e.captured_at_local,e.reason,e.reason_source_type,e.history_present_illness,e.findings,e.assessment,e.indications,e.record_status,e.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Clinical encounter and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_encounter() FROM PUBLIC"
    )

    op.execute("DROP INDEX nightingale.ix_clinical_encounters_informant")
    op.execute(
        "ALTER TABLE nightingale.clinical_encounters DROP CONSTRAINT fk_ce_informant_contact"
    )

    for table, pfx in (
        ("clinical_encounter_histories", "ceh"),
        ("clinical_encounters", "ce"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                DROP CONSTRAINT ck_{pfx}_socrates_summary,
                DROP COLUMN socrates_summary,
                DROP CONSTRAINT ck_{pfx}_why_now_note,
                DROP COLUMN why_now_note,
                DROP CONSTRAINT ck_{pfx}_ice_expectations,
                DROP COLUMN ice_expectations,
                DROP CONSTRAINT ck_{pfx}_ice_concerns,
                DROP COLUMN ice_concerns,
                DROP CONSTRAINT ck_{pfx}_ice_ideas,
                DROP COLUMN ice_ideas,
                DROP COLUMN informant_contact_id,
                DROP CONSTRAINT ck_{pfx}_encounter_kind,
                DROP COLUMN encounter_kind
        """)
