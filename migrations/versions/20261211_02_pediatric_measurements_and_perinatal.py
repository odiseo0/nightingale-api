"""Add pediatric measurement kinds and perinatal profile metadata (D32)."""

from alembic import op

revision = "20261211_02"
down_revision = "20261211_01"
branch_labels = None
depends_on = None

NEW_MEASUREMENT_SHAPE = """
    kind IN (
        'weight','temperature','oxygen_saturation','heart_rate','blood_pressure',
        'length','height','head_circumference','respiratory_rate'
    )
    AND ((kind='blood_pressure' AND value IS NULL AND unit='mm[Hg]'
        AND (systolic_value IS NOT NULL OR diastolic_value IS NOT NULL)
        AND (systolic_value IS NULL OR systolic_value BETWEEN 20 AND 300)
        AND (diastolic_value IS NULL OR diastolic_value BETWEEN 20 AND 300))
    OR (kind<>'blood_pressure' AND value IS NOT NULL AND systolic_value IS NULL AND diastolic_value IS NULL
        AND ((kind='weight' AND unit='kg' AND value BETWEEN 0.01 AND 1000)
        OR (kind='temperature' AND unit='Cel' AND value BETWEEN 20 AND 45)
        OR (kind='oxygen_saturation' AND unit='%' AND value BETWEEN 0 AND 100)
        OR (kind='heart_rate' AND unit='/min' AND value BETWEEN 1 AND 300)
        OR (kind='length' AND unit='cm' AND value BETWEEN 20 AND 130)
        OR (kind='height' AND unit='cm' AND value BETWEEN 45 AND 250)
        OR (kind='head_circumference' AND unit='cm' AND value BETWEEN 15 AND 80)
        OR (kind='respiratory_rate' AND unit='/min' AND value BETWEEN 4 AND 120))))
"""

OLD_MEASUREMENT_SHAPE = """
    kind IN ('weight','temperature','oxygen_saturation','heart_rate','blood_pressure')
    AND ((kind='blood_pressure' AND value IS NULL AND unit='mm[Hg]'
        AND (systolic_value IS NOT NULL OR diastolic_value IS NOT NULL)
        AND (systolic_value IS NULL OR systolic_value BETWEEN 20 AND 300)
        AND (diastolic_value IS NULL OR diastolic_value BETWEEN 20 AND 300))
    OR (kind<>'blood_pressure' AND value IS NOT NULL AND systolic_value IS NULL AND diastolic_value IS NULL
        AND ((kind='weight' AND unit='kg' AND value BETWEEN 0.01 AND 1000)
        OR (kind='temperature' AND unit='Cel' AND value BETWEEN 20 AND 45)
        OR (kind='oxygen_saturation' AND unit='%' AND value BETWEEN 0 AND 100)
        OR (kind='heart_rate' AND unit='/min' AND value BETWEEN 1 AND 300))))
"""


def _drop_constraints_matching(table: str, pattern: str) -> None:
    op.execute(
        f"""
        DO $$
        DECLARE r record;
        BEGIN
            FOR r IN
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'nightingale.{table}'::regclass
                  AND contype = 'c'
                  AND pg_get_constraintdef(oid) LIKE '%{pattern}%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
        """
    )


def upgrade():
    _drop_constraints_matching("patient_measurements", "oxygen_saturation")
    _drop_constraints_matching("patient_measurement_histories", "oxygen_saturation")
    op.execute(
        f"ALTER TABLE nightingale.patient_measurements ADD CONSTRAINT ck_patient_measurements_shape CHECK ({NEW_MEASUREMENT_SHAPE})"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_measurement_histories ADD CONSTRAINT ck_patient_measurement_histories_shape CHECK ({NEW_MEASUREMENT_SHAPE})"
    )

    _drop_constraints_matching("care_plan_goals", "oxygen_saturation")
    _drop_constraints_matching("care_plan_goal_histories", "oxygen_saturation")
    goal_kinds = (
        "'weight','temperature','oxygen_saturation','heart_rate','blood_pressure',"
        "'length','height','head_circumference','respiratory_rate'"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goals ADD CONSTRAINT ck_care_plan_goals_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({goal_kinds}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goal_histories ADD CONSTRAINT ck_care_plan_goal_histories_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({goal_kinds}))"
    )

    for table in ("patient_clinical_profiles", "patient_clinical_profile_histories"):
        op.execute(
            f"""
            ALTER TABLE nightingale.{table}
            ADD COLUMN gestational_age_weeks smallint,
            ADD COLUMN gestational_age_days smallint,
            ADD COLUMN birth_weight_g integer,
            ADD CONSTRAINT ck_{table}_ga_weeks CHECK (gestational_age_weeks IS NULL OR gestational_age_weeks BETWEEN 22 AND 44),
            ADD CONSTRAINT ck_{table}_ga_days CHECK (gestational_age_days IS NULL OR (gestational_age_weeks IS NOT NULL AND gestational_age_days BETWEEN 0 AND 6)),
            ADD CONSTRAINT ck_{table}_birth_weight CHECK (birth_weight_g IS NULL OR birth_weight_g BETWEEN 200 AND 7000)
            """
        )

    _drop_constraints_matching("patient_clinical_profile_histories", "action")
    op.execute(
        "ALTER TABLE nightingale.patient_clinical_profile_histories ADD CONSTRAINT ck_clinical_profile_histories_action CHECK (action IN ('set', 'set_perinatal'))"
    )

    op.execute(
        """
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
        """
    )


def downgrade():
    op.execute(
        """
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
                    AND p.sex_at_birth IS NOT DISTINCT FROM h.sex_at_birth AND p.source_type=h.source_type)<>1 THEN
                RAISE EXCEPTION 'Clinical profile and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
        """
    )
    op.execute(
        "ALTER TABLE nightingale.patient_clinical_profile_histories DROP CONSTRAINT ck_clinical_profile_histories_action, ADD CHECK (action='set')"
    )
    for table in ("patient_clinical_profiles", "patient_clinical_profile_histories"):
        op.execute(
            f"""
            ALTER TABLE nightingale.{table}
            DROP CONSTRAINT ck_{table}_birth_weight,
            DROP CONSTRAINT ck_{table}_ga_days,
            DROP CONSTRAINT ck_{table}_ga_weeks,
            DROP COLUMN birth_weight_g,
            DROP COLUMN gestational_age_days,
            DROP COLUMN gestational_age_weeks
            """
        )

    old_goal_kinds = (
        "'weight','temperature','oxygen_saturation','heart_rate','blood_pressure'"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goals DROP CONSTRAINT ck_care_plan_goals_measurement_kind, ADD CHECK (measurement_kind IS NULL OR measurement_kind IN ({old_goal_kinds}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goal_histories DROP CONSTRAINT ck_care_plan_goal_histories_measurement_kind, ADD CHECK (measurement_kind IS NULL OR measurement_kind IN ({old_goal_kinds}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_measurements DROP CONSTRAINT ck_patient_measurements_shape, ADD CHECK ({OLD_MEASUREMENT_SHAPE})"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_measurement_histories DROP CONSTRAINT ck_patient_measurement_histories_shape, ADD CHECK ({OLD_MEASUREMENT_SHAPE})"
    )
