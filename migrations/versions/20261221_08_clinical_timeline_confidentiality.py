"""clinical timeline confidentiality flag and pediatric timeline entries

Revision ID: 20261221_08
Revises: 20261221_07
Create Date: 2026-12-21 19:00:00
"""

from alembic import op

revision = "20261221_08"
down_revision = "20261221_07"
branch_labels = None
depends_on = None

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
    "clinical_document",
)
ENTRY_TYPES = (
    *PREVIOUS_ENTRY_TYPES,
    "pediatric_physical_exam",
    "pediatric_adolescent_assessment",
)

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
     OR (entry_type='specialty_record' AND source_section='specialty_templates')
     OR (entry_type='clinical_document' AND source_section='clinical_documents'))"""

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
     OR (entry_type='clinical_document' AND source_section='clinical_documents')
     OR (entry_type='pediatric_physical_exam' AND source_section='encounters')
     OR (entry_type='pediatric_adolescent_assessment' AND source_section='encounters'))"""


def _replace_timeline_constraint(name: str, check_sql: str) -> None:
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline DROP CONSTRAINT {name}"
    )
    op.execute(
        f"ALTER TABLE nightingale.patient_clinical_timeline ADD CONSTRAINT {name} CHECK ({check_sql})"
    )


def upgrade():
    op.execute(
        """
        ALTER TABLE nightingale.patient_clinical_timeline
        ADD COLUMN is_confidential boolean NOT NULL DEFAULT false
        """
    )
    op.execute(
        """
        CREATE INDEX ix_clinical_timeline_non_conf
            ON nightingale.patient_clinical_timeline (
                account_id, patient_id, record_status, sort_key, entry_type, entry_id
            )
            WHERE is_confidential = false
        """
    )

    _replace_timeline_constraint("patient_clinical_timeline_check1", PAIRS)
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(item) for item in ENTRY_TYPES)})",
    )

    # Backfill confidentiality flag from existing encounters and notes
    op.execute(
        """
        UPDATE nightingale.patient_clinical_timeline AS t
        SET is_confidential = true
        FROM nightingale.clinical_encounters AS e
        WHERE t.entry_type = 'encounter'
          AND t.account_id = e.account_id
          AND t.patient_id = e.patient_id
          AND t.entry_id = e.id
          AND e.is_adolescent_confidential = true
          AND t.is_confidential = false
        """
    )
    op.execute(
        """
        UPDATE nightingale.patient_clinical_timeline AS t
        SET is_confidential = true
        FROM nightingale.patient_notes AS n
        WHERE t.entry_type = 'note'
          AND t.account_id = n.account_id
          AND t.patient_id = n.patient_id
          AND t.entry_id = n.id
          AND n.is_adolescent_confidential = true
          AND t.is_confidential = false
        """
    )

    # Backfill existing pediatric physical exams and adolescent assessments
    op.execute(
        """
        INSERT INTO nightingale.patient_clinical_timeline (
            account_id, patient_id, entry_type, entry_id, source_section,
            occurred_at, occurrence_date, date_precision, sort_key, accepted_at,
            entity_version, record_status, is_confidential
        )
        SELECT
            account_id, patient_id, 'pediatric_physical_exam', id, 'encounters',
            examined_at, NULL, 'instant',
            to_char(examined_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'),
            updated_at, version, record_status, false
        FROM nightingale.pediatric_physical_exams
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
            account_id, patient_id, 'pediatric_adolescent_assessment', id, 'encounters',
            assessed_at, NULL, 'instant',
            to_char(assessed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'),
            updated_at, version, record_status, is_confidential
        FROM nightingale.pediatric_adolescent_assessments
        ON CONFLICT (account_id, patient_id, entry_type, entry_id) DO NOTHING
        """
    )


def downgrade():
    op.execute(
        """
        DELETE FROM nightingale.patient_clinical_timeline
        WHERE entry_type IN ('pediatric_physical_exam', 'pediatric_adolescent_assessment')
        """
    )

    _replace_timeline_constraint("patient_clinical_timeline_check1", PREVIOUS_PAIRS)
    _replace_timeline_constraint(
        "patient_clinical_timeline_entry_type_check",
        f"entry_type IN ({','.join(repr(item) for item in PREVIOUS_ENTRY_TYPES)})",
    )

    op.execute("DROP INDEX IF EXISTS nightingale.ix_clinical_timeline_non_conf")
    op.execute(
        "ALTER TABLE nightingale.patient_clinical_timeline DROP COLUMN is_confidential"
    )
