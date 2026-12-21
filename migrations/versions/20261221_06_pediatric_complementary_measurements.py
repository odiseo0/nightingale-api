"""Add 4 complementary pediatric measurement kinds (D51)."""

from alembic import op


revision = "20261221_06"
down_revision = "20261221_05"
branch_labels = None
depends_on = None

NEW_MEASUREMENT_SHAPE = """
    kind IN (
        'weight','temperature','oxygen_saturation','heart_rate','blood_pressure',
        'length','height','head_circumference','respiratory_rate',
        'mid_upper_arm_circumference','abdominal_circumference',
        'thoracic_circumference','anterior_fontanelle'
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
        OR (kind='respiratory_rate' AND unit='/min' AND value BETWEEN 4 AND 120)
        OR (kind='mid_upper_arm_circumference' AND unit='cm' AND value BETWEEN 5 AND 60)
        OR (kind='abdominal_circumference' AND unit='cm' AND value BETWEEN 15 AND 200)
        OR (kind='thoracic_circumference' AND unit='cm' AND value BETWEEN 15 AND 180)
        OR (kind='anterior_fontanelle' AND unit='cm' AND value BETWEEN 0 AND 10))))
"""

OLD_MEASUREMENT_SHAPE = """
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

NEW_GOAL_KINDS = (
    "'weight','temperature','oxygen_saturation','heart_rate','blood_pressure',"
    "'length','height','head_circumference','respiratory_rate',"
    "'mid_upper_arm_circumference','abdominal_circumference',"
    "'thoracic_circumference','anterior_fontanelle'"
)

OLD_GOAL_KINDS = (
    "'weight','temperature','oxygen_saturation','heart_rate','blood_pressure',"
    "'length','height','head_circumference','respiratory_rate'"
)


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
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goals ADD CONSTRAINT ck_care_plan_goals_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({NEW_GOAL_KINDS}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goal_histories ADD CONSTRAINT ck_care_plan_goal_histories_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({NEW_GOAL_KINDS}))"
    )


def downgrade():
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goals DROP CONSTRAINT ck_care_plan_goals_measurement_kind, ADD CONSTRAINT ck_care_plan_goals_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({OLD_GOAL_KINDS}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.care_plan_goal_histories DROP CONSTRAINT ck_care_plan_goal_histories_measurement_kind, ADD CONSTRAINT ck_care_plan_goal_histories_measurement_kind CHECK (measurement_kind IS NULL OR measurement_kind IN ({OLD_GOAL_KINDS}))"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_measurements DROP CONSTRAINT ck_patient_measurements_shape, ADD CONSTRAINT ck_patient_measurements_shape CHECK ({OLD_MEASUREMENT_SHAPE})"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_measurement_histories DROP CONSTRAINT ck_patient_measurement_histories_shape, ADD CONSTRAINT ck_patient_measurement_histories_shape CHECK ({OLD_MEASUREMENT_SHAPE})"
    )
