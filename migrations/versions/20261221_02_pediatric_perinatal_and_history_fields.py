"""Extend perinatal clinical profile, pediatric antecedent categories, allergy severity, and declared medication category."""

from alembic import op

revision = "20261221_02"
down_revision = "20261221_01"
branch_labels = None
depends_on = None

_PERINATAL_TABLES = (
    ("patient_clinical_profiles", "pcp"),
    ("patient_clinical_profile_histories", "pcph"),
)

_NEW_ANTECEDENT_CATEGORIES = (
    "'personal','family','other','perinatal',"
    "'feeding_nutrition','social_biopsychosocial','gyneco_obstetric'"
)


def upgrade() -> None:
    for table, pfx in _PERINATAL_TABLES:
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN delivery_mode text
                    CONSTRAINT ck_{pfx}_delivery_mode
                    CHECK (delivery_mode IS NULL OR delivery_mode IN ('vaginal','cesarean','assisted','unknown')),
                ADD COLUMN apgar_1min smallint
                    CONSTRAINT ck_{pfx}_apgar_1
                    CHECK (apgar_1min IS NULL OR apgar_1min BETWEEN 0 AND 10),
                ADD COLUMN apgar_5min smallint
                    CONSTRAINT ck_{pfx}_apgar_5
                    CHECK (apgar_5min IS NULL OR apgar_5min BETWEEN 0 AND 10),
                ADD COLUMN birth_length_cm numeric(5,2)
                    CONSTRAINT ck_{pfx}_birth_len
                    CHECK (birth_length_cm IS NULL OR birth_length_cm BETWEEN 20 AND 70),
                ADD COLUMN birth_head_circumference_cm numeric(5,2)
                    CONSTRAINT ck_{pfx}_birth_hc
                    CHECK (birth_head_circumference_cm IS NULL OR birth_head_circumference_cm BETWEEN 15 AND 55),
                ADD COLUMN blood_type_rh text
                    CONSTRAINT ck_{pfx}_blood_rh
                    CHECK (blood_type_rh IS NULL OR blood_type_rh IN ('A+','A-','B+','B-','AB+','AB-','O+','O-','unknown')),
                ADD COLUMN prenatal_visits_count smallint
                    CONSTRAINT ck_{pfx}_prenatal_cnt
                    CHECK (prenatal_visits_count IS NULL OR prenatal_visits_count BETWEEN 0 AND 40),
                ADD COLUMN prenatal_complications_note text
                    CONSTRAINT ck_{pfx}_prenatal_note
                    CHECK (prenatal_complications_note IS NULL OR btrim(prenatal_complications_note) <> ''),
                ADD COLUMN perinatal_complications_note text
                    CONSTRAINT ck_{pfx}_perinatal_note
                    CHECK (perinatal_complications_note IS NULL OR btrim(perinatal_complications_note) <> ''),
                ADD COLUMN nicu_stay_days smallint
                    CONSTRAINT ck_{pfx}_nicu_days
                    CHECK (nicu_stay_days IS NULL OR nicu_stay_days BETWEEN 0 AND 365),
                ADD COLUMN neonatal_jaundice boolean
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_clinical_profile() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_clinical_profiles
                WHERE account_id=NEW.account_id AND patient_id=NEW.patient_id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_clinical_profile_histories
                WHERE account_id=NEW.account_id AND patient_id=NEW.patient_id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.patient_clinical_profiles p
                    JOIN nightingale.patient_clinical_profile_histories h USING(account_id,patient_id,version)
                    WHERE p.account_id=NEW.account_id AND p.patient_id=NEW.patient_id
                    AND p.sex_at_birth IS NOT DISTINCT FROM h.sex_at_birth
                    AND p.source_type=h.source_type
                    AND p.gestational_age_weeks IS NOT DISTINCT FROM h.gestational_age_weeks
                    AND p.gestational_age_days IS NOT DISTINCT FROM h.gestational_age_days
                    AND p.birth_weight_g IS NOT DISTINCT FROM h.birth_weight_g
                    AND p.delivery_mode IS NOT DISTINCT FROM h.delivery_mode
                    AND p.apgar_1min IS NOT DISTINCT FROM h.apgar_1min
                    AND p.apgar_5min IS NOT DISTINCT FROM h.apgar_5min
                    AND p.birth_length_cm IS NOT DISTINCT FROM h.birth_length_cm
                    AND p.birth_head_circumference_cm IS NOT DISTINCT FROM h.birth_head_circumference_cm
                    AND p.blood_type_rh IS NOT DISTINCT FROM h.blood_type_rh
                    AND p.prenatal_visits_count IS NOT DISTINCT FROM h.prenatal_visits_count
                    AND p.prenatal_complications_note IS NOT DISTINCT FROM h.prenatal_complications_note
                    AND p.perinatal_complications_note IS NOT DISTINCT FROM h.perinatal_complications_note
                    AND p.nicu_stay_days IS NOT DISTINCT FROM h.nicu_stay_days
                    AND p.neonatal_jaundice IS NOT DISTINCT FROM h.neonatal_jaundice)<>1 THEN
                RAISE EXCEPTION 'Clinical profile and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_profile() FROM PUBLIC"
    )

    # Drop only the category IN (...) check, preserving the family->related_person_description check.
    for table, cname in (
        ("patient_antecedents", "ck_pa_category"),
        ("patient_antecedent_histories", "ck_pah_category"),
    ):
        op.execute(f"""
            DO $$
            DECLARE r record;
            BEGIN
                FOR r IN
                    SELECT conname
                    FROM pg_constraint
                    WHERE conrelid = 'nightingale.{table}'::regclass
                      AND contype = 'c'
                      AND pg_get_constraintdef(oid) LIKE '%personal%'
                      AND pg_get_constraintdef(oid) NOT LIKE '%related_person_description%'
                LOOP
                    EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
                END LOOP;
            END $$;
        """)
        op.execute(
            f"ALTER TABLE nightingale.{table} ADD CONSTRAINT {cname} "
            f"CHECK (category IN ({_NEW_ANTECEDENT_CATEGORIES}))"
        )

    for table, pfx in (
        ("patient_allergy_intolerances", "pai"),
        ("patient_allergy_intolerance_histories", "paih"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN reaction_severity text
                    CONSTRAINT ck_{pfx}_reaction_severity
                    CHECK (reaction_severity IS NULL OR reaction_severity IN ('mild','moderate','severe','anaphylaxis','unknown'))
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_allergy() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT count(*) INTO entries FROM nightingale.patient_allergy_intolerance_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT version INTO current_version FROM nightingale.patient_allergy_intolerances WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.patient_allergy_intolerances a JOIN nightingale.patient_allergy_intolerance_histories h ON h.account_id=a.account_id AND h.id=a.id AND h.version=a.version WHERE a.account_id=NEW.account_id AND a.id=NEW.id AND a.substance=h.substance AND a.type=h.type AND a.reaction_description IS NOT DISTINCT FROM h.reaction_description AND a.reaction_severity IS NOT DISTINCT FROM h.reaction_severity AND a.clinical_status=h.clinical_status AND a.verification_status=h.verification_status AND a.onset_date IS NOT DISTINCT FROM h.onset_date AND a.last_occurrence_date IS NOT DISTINCT FROM h.last_occurrence_date AND a.source_type=h.source_type AND a.correction_reason IS NOT DISTINCT FROM h.correction_reason)<>1 THEN
                RAISE EXCEPTION 'Allergy and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.check_patient_allergy() FROM PUBLIC")

    for table, pfx in (
        ("declared_medications", "dm"),
        ("declared_medication_histories", "dmh"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                ADD COLUMN medication_category text
                    CONSTRAINT ck_{pfx}_medication_category
                    CHECK (medication_category IS NULL OR medication_category IN ('prescription','otc','herbal_supplement','unknown'))
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_declared_medication() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.declared_medications WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.declared_medication_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.declared_medications i JOIN nightingale.declared_medication_histories h ON h.account_id=i.account_id AND h.id=i.id AND h.version=i.version WHERE i.account_id=NEW.account_id AND i.id=NEW.id AND ROW(h.patient_id,h.encounter_id,h.medication_name,h.medication_category,h.source_type,h.start_date,h.end_date,h.dose_description,h.frequency_description,h.prescriber_name,h.route_description,h.review_status,h.reviewed_at,h.reviewed_by_user_id,h.captured_at_local,h.record_status,h.correction_reason) IS NOT DISTINCT FROM ROW(i.patient_id,i.encounter_id,i.medication_name,i.medication_category,i.source_type,i.start_date,i.end_date,i.dose_description,i.frequency_description,i.prescriber_name,i.route_description,i.review_status,i.reviewed_at,i.reviewed_by_user_id,i.captured_at_local,i.record_status,i.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Declared medication and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_declared_medication() FROM PUBLIC"
    )


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_declared_medication() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.declared_medications WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.declared_medication_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.declared_medications i JOIN nightingale.declared_medication_histories h ON h.account_id=i.account_id AND h.id=i.id AND h.version=i.version WHERE i.account_id=NEW.account_id AND i.id=NEW.id AND ROW(h.patient_id,h.encounter_id,h.medication_name,h.source_type,h.start_date,h.end_date,h.dose_description,h.frequency_description,h.prescriber_name,h.route_description,h.review_status,h.reviewed_at,h.reviewed_by_user_id,h.captured_at_local,h.record_status,h.correction_reason) IS NOT DISTINCT FROM ROW(i.patient_id,i.encounter_id,i.medication_name,i.source_type,i.start_date,i.end_date,i.dose_description,i.frequency_description,i.prescriber_name,i.route_description,i.review_status,i.reviewed_at,i.reviewed_by_user_id,i.captured_at_local,i.record_status,i.correction_reason))<>1 THEN
                RAISE EXCEPTION 'Declared medication and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_declared_medication() FROM PUBLIC"
    )
    for table, pfx in (
        ("declared_medication_histories", "dmh"),
        ("declared_medications", "dm"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                DROP CONSTRAINT ck_{pfx}_medication_category,
                DROP COLUMN medication_category
        """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_allergy() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT count(*) INTO entries FROM nightingale.patient_allergy_intolerance_histories WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT version INTO current_version FROM nightingale.patient_allergy_intolerances WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version OR (SELECT count(*) FROM nightingale.patient_allergy_intolerances a JOIN nightingale.patient_allergy_intolerance_histories h ON h.account_id=a.account_id AND h.id=a.id AND h.version=a.version WHERE a.account_id=NEW.account_id AND a.id=NEW.id AND a.substance=h.substance AND a.type=h.type AND a.reaction_description IS NOT DISTINCT FROM h.reaction_description AND a.clinical_status=h.clinical_status AND a.verification_status=h.verification_status AND a.onset_date IS NOT DISTINCT FROM h.onset_date AND a.last_occurrence_date IS NOT DISTINCT FROM h.last_occurrence_date AND a.source_type=h.source_type AND a.correction_reason IS NOT DISTINCT FROM h.correction_reason)<>1 THEN
                RAISE EXCEPTION 'Allergy and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.check_patient_allergy() FROM PUBLIC")
    for table, pfx in (
        ("patient_allergy_intolerance_histories", "paih"),
        ("patient_allergy_intolerances", "pai"),
    ):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                DROP CONSTRAINT ck_{pfx}_reaction_severity,
                DROP COLUMN reaction_severity
        """)

    for table, cname in (
        ("patient_antecedent_histories", "ck_pah_category"),
        ("patient_antecedents", "ck_pa_category"),
    ):
        op.execute(
            f"ALTER TABLE nightingale.{table} "
            f"DROP CONSTRAINT {cname}, "
            f"ADD CONSTRAINT {table}_category_check CHECK (category IN ('personal','family','other'))"
        )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_clinical_profile() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.patient_clinical_profiles
                WHERE account_id=NEW.account_id AND patient_id=NEW.patient_id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.patient_clinical_profile_histories
                WHERE account_id=NEW.account_id AND patient_id=NEW.patient_id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.patient_clinical_profiles p
                    JOIN nightingale.patient_clinical_profile_histories h USING(account_id,patient_id,version)
                    WHERE p.account_id=NEW.account_id AND p.patient_id=NEW.patient_id
                    AND p.sex_at_birth IS NOT DISTINCT FROM h.sex_at_birth
                    AND p.source_type=h.source_type
                    AND p.gestational_age_weeks IS NOT DISTINCT FROM h.gestational_age_weeks
                    AND p.gestational_age_days IS NOT DISTINCT FROM h.gestational_age_days
                    AND p.birth_weight_g IS NOT DISTINCT FROM h.birth_weight_g)<>1 THEN
                RAISE EXCEPTION 'Clinical profile and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_clinical_profile() FROM PUBLIC"
    )
    for table, pfx in reversed(_PERINATAL_TABLES):
        op.execute(f"""
            ALTER TABLE nightingale.{table}
                DROP COLUMN neonatal_jaundice,
                DROP CONSTRAINT ck_{pfx}_nicu_days,
                DROP COLUMN nicu_stay_days,
                DROP CONSTRAINT ck_{pfx}_perinatal_note,
                DROP COLUMN perinatal_complications_note,
                DROP CONSTRAINT ck_{pfx}_prenatal_note,
                DROP COLUMN prenatal_complications_note,
                DROP CONSTRAINT ck_{pfx}_prenatal_cnt,
                DROP COLUMN prenatal_visits_count,
                DROP CONSTRAINT ck_{pfx}_blood_rh,
                DROP COLUMN blood_type_rh,
                DROP CONSTRAINT ck_{pfx}_birth_hc,
                DROP COLUMN birth_head_circumference_cm,
                DROP CONSTRAINT ck_{pfx}_birth_len,
                DROP COLUMN birth_length_cm,
                DROP CONSTRAINT ck_{pfx}_apgar_5,
                DROP COLUMN apgar_5min,
                DROP CONSTRAINT ck_{pfx}_apgar_1,
                DROP COLUMN apgar_1min,
                DROP CONSTRAINT ck_{pfx}_delivery_mode,
                DROP COLUMN delivery_mode
        """)
