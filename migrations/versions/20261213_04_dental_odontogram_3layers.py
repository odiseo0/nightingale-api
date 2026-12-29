"""Extend dental odontogram with 3 temporal layers, immutable preexisting layer, and expanded catalogs.

Revision ID: 20261213_04
Revises: 20261213_03
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261213_04"
down_revision: str | Sequence[str] | None = "20261213_03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_SURFACES = (
    "'vestibular','palatina','lingual','mesial','distal','oclusal','incisal','cervical'"
)
_NEW_SURFACES = f"{_OLD_SURFACES},'radicular'"

_OLD_FINDINGS = "'healthy','caries','missing','filling','crown','fracture','other'"
_NEW_FINDINGS = (
    "'healthy','caries','missing','filling','crown','fracture',"
    "'amalgam','implant','root_remnant','fistula','mobility',"
    "'periapical_lesion','leaking_restoration','sealant','endodontic_treatment','other'"
)

_OLD_TREATMENTS = "'cleaning','filling','crown','extraction','other'"
_NEW_TREATMENTS = (
    "'cleaning','filling','crown','extraction','endodontics','implant',"
    "'prophylaxis','periodontal_therapy','prosthesis','sealant','orthodontics','other'"
)


def _replace_column_check(
    table: str, column: str, constraint_name: str, check_sql: str
) -> None:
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
                  AND pg_get_constraintdef(c.oid) LIKE '%{column}%'
            LOOP
                EXECUTE format('ALTER TABLE nightingale.{table} DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END $$;
    """)
    op.execute(
        f"ALTER TABLE nightingale.{table} ADD CONSTRAINT {constraint_name} CHECK ({check_sql})"
    )


def upgrade() -> None:
    op.add_column(
        "dental_findings",
        sa.Column("layer", sa.Text(), nullable=False, server_default="active_finding"),
        schema="nightingale",
    )
    op.add_column(
        "dental_finding_histories",
        sa.Column("layer", sa.Text(), nullable=False, server_default="active_finding"),
        schema="nightingale",
    )
    op.alter_column(
        "dental_finding_histories",
        "layer",
        server_default=None,
        schema="nightingale",
    )

    op.create_check_constraint(
        "dental_findings_layer_check",
        "dental_findings",
        "layer IN ('preexisting', 'active_finding', 'performed_treatment')",
        schema="nightingale",
    )
    op.create_check_constraint(
        "dental_finding_histories_layer_check",
        "dental_finding_histories",
        "layer IN ('preexisting', 'active_finding', 'performed_treatment')",
        schema="nightingale",
    )

    _replace_column_check(
        "dental_findings",
        "surface",
        "dental_findings_surface_check",
        f"surface IS NULL OR surface IN ({_NEW_SURFACES})",
    )
    _replace_column_check(
        "dental_finding_histories",
        "surface",
        "dental_finding_histories_surface_check",
        f"surface IS NULL OR surface IN ({_NEW_SURFACES})",
    )
    _replace_column_check(
        "dental_findings",
        "finding_kind",
        "dental_findings_finding_kind_check",
        f"finding_kind IN ({_NEW_FINDINGS})",
    )
    _replace_column_check(
        "dental_finding_histories",
        "finding_kind",
        "dental_finding_histories_finding_kind_check",
        f"finding_kind IN ({_NEW_FINDINGS})",
    )
    _replace_column_check(
        "dental_treatments",
        "treatment_kind",
        "dental_treatments_treatment_kind_check",
        f"treatment_kind IN ({_NEW_TREATMENTS})",
    )
    _replace_column_check(
        "dental_treatment_histories",
        "treatment_kind",
        "dental_treatment_histories_treatment_kind_check",
        f"treatment_kind IN ({_NEW_TREATMENTS})",
    )

    op.execute("DROP INDEX IF EXISTS nightingale.uq_dental_findings_active")
    op.execute(
        "CREATE UNIQUE INDEX uq_dental_findings_active "
        "ON nightingale.dental_findings (account_id, patient_id, layer, tooth_fdi, COALESCE(surface, ''), finding_kind) "
        "WHERE record_status = 'valid' AND finding_status = 'active'"
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_dental_preexisting_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.layer <> 'preexisting' AND NEW.layer = 'preexisting' THEN
                RAISE EXCEPTION 'Cannot reclassify non-preexisting dental finding into preexisting'
                    USING ERRCODE = 'check_violation';
            END IF;

            IF OLD.layer = 'preexisting' THEN
                IF NOT (
                    OLD.record_status = 'valid'
                    AND NEW.record_status = 'entered-in-error'
                    AND NEW.correction_reason IS NOT NULL
                    AND btrim(NEW.correction_reason) <> ''
                    AND NEW.layer = OLD.layer
                    AND NEW.tooth_fdi = OLD.tooth_fdi
                    AND NEW.surface IS NOT DISTINCT FROM OLD.surface
                    AND NEW.finding_kind = OLD.finding_kind
                    AND NEW.finding_status = OLD.finding_status
                    AND NEW.note IS NOT DISTINCT FROM OLD.note
                    AND NEW.recorded_date IS NOT DISTINCT FROM OLD.recorded_date
                ) THEN
                    RAISE EXCEPTION 'Preexisting odontogram layer is immutable after creation'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
    """)
    op.execute(
        "CREATE TRIGGER guard_dental_preexisting_immutable "
        "BEFORE UPDATE ON nightingale.dental_findings "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_dental_preexisting_immutable()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS guard_dental_preexisting_immutable ON nightingale.dental_findings"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS nightingale.guard_dental_preexisting_immutable()"
    )
    op.execute("DROP INDEX IF EXISTS nightingale.uq_dental_findings_active")
    op.execute(
        "CREATE UNIQUE INDEX uq_dental_findings_active "
        "ON nightingale.dental_findings (account_id, patient_id, tooth_fdi, surface, finding_kind) "
        "WHERE record_status = 'valid' AND finding_status = 'active'"
    )

    _replace_column_check(
        "dental_treatment_histories",
        "treatment_kind",
        "dental_treatment_histories_treatment_kind_check",
        f"treatment_kind IN ({_OLD_TREATMENTS})",
    )
    _replace_column_check(
        "dental_treatments",
        "treatment_kind",
        "dental_treatments_treatment_kind_check",
        f"treatment_kind IN ({_OLD_TREATMENTS})",
    )
    _replace_column_check(
        "dental_finding_histories",
        "finding_kind",
        "dental_finding_histories_finding_kind_check",
        f"finding_kind IN ({_OLD_FINDINGS})",
    )
    _replace_column_check(
        "dental_findings",
        "finding_kind",
        "dental_findings_finding_kind_check",
        f"finding_kind IN ({_OLD_FINDINGS})",
    )
    _replace_column_check(
        "dental_finding_histories",
        "surface",
        "dental_finding_histories_surface_check",
        f"surface IS NULL OR surface IN ({_OLD_SURFACES})",
    )
    _replace_column_check(
        "dental_findings",
        "surface",
        "dental_findings_surface_check",
        f"surface IS NULL OR surface IN ({_OLD_SURFACES})",
    )

    op.drop_constraint(
        "dental_finding_histories_layer_check",
        "dental_finding_histories",
        schema="nightingale",
        type_="check",
    )
    op.drop_constraint(
        "dental_findings_layer_check",
        "dental_findings",
        schema="nightingale",
        type_="check",
    )
    op.drop_column("dental_finding_histories", "layer", schema="nightingale")
    op.drop_column("dental_findings", "layer", schema="nightingale")
