"""Create pediatric_adolescent_assessments and add is_adolescent_confidential flags (D52)."""

from alembic import op

revision = "20261221_07"
down_revision = "20261221_06"
branch_labels = None
depends_on = None

_HEADSSS_COLS = (
    ("headsss_home", "h_home"),
    ("headsss_education", "h_edu"),
    ("headsss_activities", "h_act"),
    ("headsss_drugs", "h_drg"),
    ("headsss_sexuality", "h_sex"),
    ("headsss_suicide_mood", "h_sui"),
    ("headsss_safety", "h_saf"),
)

_PARITY_COLS = (
    "patient_id",
    "encounter_id",
    "assessed_at",
    "captured_at_local",
    "is_confidential",
    "tanner_breast_genital",
    "tanner_pubic_hair",
    "tanner_testicular_volume_ml",
    "thelarche_age_years",
    "pubarche_age_years",
    "menarche_age_years",
    "last_menstrual_period_date",
    "menstrual_cycle_notes",
    *(col for col, _ in _HEADSSS_COLS),
    "summary_notes",
    "record_status",
    "correction_reason",
)


def _headsss_columns(pfx: str) -> str:
    return ",\n            ".join(
        f"{col} text CONSTRAINT ck_{pfx}_{short} CHECK ({col} IS NULL OR btrim({col}) <> '')"
        for col, short in _HEADSSS_COLS
    )


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE nightingale.pediatric_adolescent_assessments (
            id uuid PRIMARY KEY CONSTRAINT ck_ped_adol_id_v7 CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            assessed_at timestamptz NOT NULL CONSTRAINT ck_ped_adol_assessed CHECK (isfinite(assessed_at)),
            captured_at_local timestamptz CONSTRAINT ck_ped_adol_cap_local CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            is_confidential boolean NOT NULL DEFAULT true,
            tanner_breast_genital smallint CONSTRAINT ck_ped_adol_tbg CHECK (
                tanner_breast_genital IS NULL OR tanner_breast_genital BETWEEN 1 AND 5
            ),
            tanner_pubic_hair smallint CONSTRAINT ck_ped_adol_tph CHECK (
                tanner_pubic_hair IS NULL OR tanner_pubic_hair BETWEEN 1 AND 5
            ),
            tanner_testicular_volume_ml smallint CONSTRAINT ck_ped_adol_ttv CHECK (
                tanner_testicular_volume_ml IS NULL OR tanner_testicular_volume_ml BETWEEN 1 AND 30
            ),
            thelarche_age_years numeric(4,2) CONSTRAINT ck_ped_adol_thel CHECK (
                thelarche_age_years IS NULL OR thelarche_age_years BETWEEN 4.0 AND 20.0
            ),
            pubarche_age_years numeric(4,2) CONSTRAINT ck_ped_adol_pub CHECK (
                pubarche_age_years IS NULL OR pubarche_age_years BETWEEN 4.0 AND 20.0
            ),
            menarche_age_years numeric(4,2) CONSTRAINT ck_ped_adol_men CHECK (
                menarche_age_years IS NULL OR menarche_age_years BETWEEN 7.0 AND 20.0
            ),
            last_menstrual_period_date text CONSTRAINT ck_ped_adol_lmp CHECK (
                last_menstrual_period_date IS NULL
                OR last_menstrual_period_date ~ '^\\d{{4}}(-\\d{{2}}(-\\d{{2}})?)?$'
            ),
            menstrual_cycle_notes text CONSTRAINT ck_ped_adol_mcn CHECK (
                menstrual_cycle_notes IS NULL OR btrim(menstrual_cycle_notes) <> ''
            ),
            {_headsss_columns("ped_adol")},
            summary_notes text CONSTRAINT ck_ped_adol_summary CHECK (
                summary_notes IS NULL OR btrim(summary_notes) <> ''
            ),
            record_status text NOT NULL DEFAULT 'valid' CONSTRAINT ck_ped_adol_status CHECK (
                record_status IN ('valid','entered-in-error')
            ),
            correction_reason text CONSTRAINT ck_ped_adol_corr CHECK (
                correction_reason IS NULL OR btrim(correction_reason) <> ''
            ),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_ped_adol_created CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_ped_adol_updated CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_ped_adol_ver CHECK (version >= 1),
            CONSTRAINT uq_ped_adol_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_ped_adol_patient FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_adol_encounter FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_adol_created_by FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_adol_updated_by FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute(f"""
        CREATE TABLE nightingale.pediatric_adolescent_assessment_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            assessed_at timestamptz NOT NULL CONSTRAINT ck_ped_adolh_assessed CHECK (isfinite(assessed_at)),
            captured_at_local timestamptz CONSTRAINT ck_ped_adolh_cap_local CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            is_confidential boolean NOT NULL,
            tanner_breast_genital smallint CONSTRAINT ck_ped_adolh_tbg CHECK (
                tanner_breast_genital IS NULL OR tanner_breast_genital BETWEEN 1 AND 5
            ),
            tanner_pubic_hair smallint CONSTRAINT ck_ped_adolh_tph CHECK (
                tanner_pubic_hair IS NULL OR tanner_pubic_hair BETWEEN 1 AND 5
            ),
            tanner_testicular_volume_ml smallint CONSTRAINT ck_ped_adolh_ttv CHECK (
                tanner_testicular_volume_ml IS NULL OR tanner_testicular_volume_ml BETWEEN 1 AND 30
            ),
            thelarche_age_years numeric(4,2) CONSTRAINT ck_ped_adolh_thel CHECK (
                thelarche_age_years IS NULL OR thelarche_age_years BETWEEN 4.0 AND 20.0
            ),
            pubarche_age_years numeric(4,2) CONSTRAINT ck_ped_adolh_pub CHECK (
                pubarche_age_years IS NULL OR pubarche_age_years BETWEEN 4.0 AND 20.0
            ),
            menarche_age_years numeric(4,2) CONSTRAINT ck_ped_adolh_men CHECK (
                menarche_age_years IS NULL OR menarche_age_years BETWEEN 7.0 AND 20.0
            ),
            last_menstrual_period_date text CONSTRAINT ck_ped_adolh_lmp CHECK (
                last_menstrual_period_date IS NULL
                OR last_menstrual_period_date ~ '^\\d{{4}}(-\\d{{2}}(-\\d{{2}})?)?$'
            ),
            menstrual_cycle_notes text CONSTRAINT ck_ped_adolh_mcn CHECK (
                menstrual_cycle_notes IS NULL OR btrim(menstrual_cycle_notes) <> ''
            ),
            {_headsss_columns("ped_adolh")},
            summary_notes text CONSTRAINT ck_ped_adolh_summary CHECK (
                summary_notes IS NULL OR btrim(summary_notes) <> ''
            ),
            record_status text NOT NULL CONSTRAINT ck_ped_adolh_status CHECK (
                record_status IN ('valid','entered-in-error')
            ),
            correction_reason text CONSTRAINT ck_ped_adolh_corr CHECK (
                correction_reason IS NULL OR btrim(correction_reason) <> ''
            ),
            version integer NOT NULL CONSTRAINT ck_ped_adolh_ver CHECK (version >= 1),
            action text NOT NULL CONSTRAINT ck_ped_adolh_action CHECK (
                action IN ('created','updated','invalidated')
            ),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CONSTRAINT ck_ped_adolh_op_id CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CONSTRAINT ck_ped_adolh_changed CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            CONSTRAINT fk_ped_adolh_assessment FOREIGN KEY (account_id, id) REFERENCES nightingale.pediatric_adolescent_assessments(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_adolh_receipt FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute("""
        ALTER TABLE nightingale.pediatric_adolescent_assessments
            ADD CONSTRAINT fk_ped_adol_current_version
            FOREIGN KEY (account_id, id, version)
            REFERENCES nightingale.pediatric_adolescent_assessment_histories(account_id, id, version)
            DEFERRABLE INITIALLY DEFERRED
    """)

    op.execute("""
        CREATE INDEX ix_ped_adol_patient
            ON nightingale.pediatric_adolescent_assessments (account_id, patient_id, record_status, assessed_at DESC, id)
    """)
    op.execute("""
        CREATE INDEX ix_ped_adol_encounter
            ON nightingale.pediatric_adolescent_assessments (account_id, encounter_id, patient_id)
            WHERE encounter_id IS NOT NULL
    """)
    op.execute("""
        CREATE INDEX ix_ped_adolh_receipt
            ON nightingale.pediatric_adolescent_assessment_histories (account_id, actor_user_id, operation_id)
    """)

    h_row = ", ".join(f"h.{col}" for col in _PARITY_COLS)
    a_row = ", ".join(f"a.{col}" for col in _PARITY_COLS)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION nightingale.check_pediatric_adolescent_assessment() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.pediatric_adolescent_assessments
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.pediatric_adolescent_assessment_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.pediatric_adolescent_assessments a
                    JOIN nightingale.pediatric_adolescent_assessment_histories h
                      ON h.account_id=a.account_id AND h.id=a.id AND h.version=a.version
                    WHERE a.account_id=NEW.account_id AND a.id=NEW.id
                    AND ROW({h_row}) IS NOT DISTINCT FROM ROW({a_row}))<>1 THEN
                RAISE EXCEPTION 'Pediatric adolescent assessment and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_pediatric_adolescent_assessment() FROM PUBLIC"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_ped_adol_current "
        "AFTER INSERT OR UPDATE ON nightingale.pediatric_adolescent_assessments "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_pediatric_adolescent_assessment()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_ped_adol_history "
        "AFTER INSERT ON nightingale.pediatric_adolescent_assessment_histories "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_pediatric_adolescent_assessment()"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.pediatric_adolescent_assessments "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.pediatric_adolescent_assessment_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.pediatric_adolescent_assessments TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.pediatric_adolescent_assessment_histories TO nightingale_runtime"
    )

    op.execute(
        "ALTER TABLE nightingale.clinical_encounters "
        "ADD COLUMN is_adolescent_confidential boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_encounter_histories "
        "ADD COLUMN is_adolescent_confidential boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_encounter_histories "
        "ALTER COLUMN is_adolescent_confidential DROP DEFAULT"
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

    op.execute(
        "ALTER TABLE nightingale.patient_notes "
        "ADD COLUMN is_adolescent_confidential boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE nightingale.patient_note_histories "
        "ADD COLUMN is_adolescent_confidential boolean NOT NULL DEFAULT false"
    )
    op.execute(
        "ALTER TABLE nightingale.patient_note_histories "
        "ALTER COLUMN is_adolescent_confidential DROP DEFAULT"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_note() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_notes WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_note_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.patient_notes n
                    JOIN nightingale.patient_note_histories h ON h.account_id=n.account_id AND h.id=n.id AND h.version=n.version
                    WHERE n.account_id=NEW.account_id AND n.id=NEW.id
                    AND ROW(h.patient_id,h.encounter_id,h.body,h.captured_at_local,h.is_adolescent_confidential,h.record_status,h.correction_reason)
                        IS NOT DISTINCT FROM ROW(n.patient_id,n.encounter_id,n.body,n.captured_at_local,n.is_adolescent_confidential,n.record_status,n.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Patient note and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.check_patient_note() FROM PUBLIC")


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_note() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_notes WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_note_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.patient_notes n JOIN nightingale.patient_note_histories h ON h.account_id=n.account_id AND h.id=n.id AND h.version=n.version WHERE n.account_id=NEW.account_id AND n.id=NEW.id AND ROW(h.patient_id,h.encounter_id,h.body,h.captured_at_local,h.record_status,h.correction_reason) IS NOT DISTINCT FROM ROW(n.patient_id,n.encounter_id,n.body,n.captured_at_local,n.record_status,n.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Patient note and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.check_patient_note() FROM PUBLIC")
    op.execute(
        "ALTER TABLE nightingale.patient_note_histories DROP COLUMN is_adolescent_confidential"
    )
    op.execute(
        "ALTER TABLE nightingale.patient_notes DROP COLUMN is_adolescent_confidential"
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
        "ALTER TABLE nightingale.clinical_encounter_histories DROP COLUMN is_adolescent_confidential"
    )
    op.execute(
        "ALTER TABLE nightingale.clinical_encounters DROP COLUMN is_adolescent_confidential"
    )

    op.execute("DROP TABLE nightingale.pediatric_adolescent_assessments CASCADE")
    op.execute("DROP TABLE nightingale.pediatric_adolescent_assessment_histories")
    op.execute("DROP FUNCTION nightingale.check_pediatric_adolescent_assessment()")
