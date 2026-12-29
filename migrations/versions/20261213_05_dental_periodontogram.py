"""Create typed 6-point dental periodontogram tables in specialties.

Revision ID: 20261213_05
Revises: 20261213_04
Create Date: 2026-12-14
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261213_05"
down_revision: str | Sequence[str] | None = "20261213_04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FDI_CHECK = (
    "((tooth_fdi BETWEEN 11 AND 48 AND tooth_fdi%10 BETWEEN 1 AND 8) "
    "OR (tooth_fdi BETWEEN 51 AND 85 AND tooth_fdi%10 BETWEEN 1 AND 5))"
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE nightingale.dental_periodontal_charts (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            charted_at timestamptz NOT NULL CHECK (isfinite(charted_at)),
            notes text CHECK (notes IS NULL OR btrim(notes) <> ''),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            record_status text NOT NULL DEFAULT 'valid' CHECK (record_status IN ('valid', 'entered-in-error')),
            correction_reason text CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            UNIQUE (account_id, id),
            UNIQUE (account_id, id, patient_id),
            FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.dental_periodontal_chart_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            charted_at timestamptz NOT NULL CHECK (isfinite(charted_at)),
            notes text CHECK (notes IS NULL OR btrim(notes) <> ''),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            record_status text NOT NULL CHECK (record_status IN ('valid', 'entered-in-error')),
            correction_reason text CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL CHECK (version > 0),
            action text NOT NULL CHECK (action IN ('created', 'updated', 'invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            FOREIGN KEY (account_id, id) REFERENCES nightingale.dental_periodontal_charts(account_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute(
        "ALTER TABLE nightingale.dental_periodontal_charts "
        "ADD CONSTRAINT dental_periodontal_charts_current_version "
        "FOREIGN KEY (account_id, id, version) "
        "REFERENCES nightingale.dental_periodontal_chart_histories(account_id, id, version) "
        "DEFERRABLE INITIALLY DEFERRED"
    )

    op.execute(f"""
        CREATE TABLE nightingale.dental_periodontal_teeth (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            chart_id uuid NOT NULL,
            chart_version integer NOT NULL CHECK (chart_version > 0),
            tooth_fdi smallint NOT NULL CHECK ({_FDI_CHECK}),
            is_missing boolean NOT NULL DEFAULT false,
            is_implant boolean NOT NULL DEFAULT false,
            mobility_grade smallint CHECK (mobility_grade IS NULL OR mobility_grade BETWEEN 0 AND 3),
            furcation_grade smallint CHECK (furcation_grade IS NULL OR furcation_grade BETWEEN 0 AND 3),
            note text CHECK (note IS NULL OR btrim(note) <> ''),
            UNIQUE (account_id, chart_id, chart_version, tooth_fdi),
            FOREIGN KEY (account_id, chart_id, patient_id) REFERENCES nightingale.dental_periodontal_charts(account_id, id, patient_id) ON DELETE RESTRICT
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.dental_periodontal_sites (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            tooth_record_id uuid NOT NULL,
            site_code text NOT NULL CHECK (site_code IN ('MB', 'B', 'DB', 'ML', 'L', 'DL')),
            probing_depth_mm smallint NOT NULL CHECK (probing_depth_mm BETWEEN 0 AND 15),
            gingival_margin_mm smallint NOT NULL CHECK (gingival_margin_mm BETWEEN -10 AND 15),
            bleeding_on_probing boolean NOT NULL DEFAULT false,
            suppuration boolean NOT NULL DEFAULT false,
            plaque boolean NOT NULL DEFAULT false,
            UNIQUE (tooth_record_id, site_code),
            FOREIGN KEY (tooth_record_id) REFERENCES nightingale.dental_periodontal_teeth(id) ON DELETE RESTRICT
        )
    """)

    op.execute(
        "CREATE INDEX ix_dental_periodontal_charts_list "
        "ON nightingale.dental_periodontal_charts(account_id, patient_id, record_status, charted_at, id)"
    )
    op.execute(
        "CREATE INDEX ix_dental_periodontal_chart_histories_receipt "
        "ON nightingale.dental_periodontal_chart_histories(account_id, actor_user_id, operation_id)"
    )
    op.execute(
        "CREATE INDEX ix_dental_periodontal_teeth_chart_version "
        "ON nightingale.dental_periodontal_teeth(account_id, chart_id, chart_version, tooth_fdi)"
    )
    op.execute(
        "CREATE INDEX ix_dental_periodontal_sites_tooth "
        "ON nightingale.dental_periodontal_sites(tooth_record_id, site_code)"
    )

    op.execute(
        "CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.dental_periodontal_charts "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.dental_periodontal_chart_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.dental_periodontal_charts TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.dental_periodontal_chart_histories TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.dental_periodontal_teeth TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.dental_periodontal_sites TO nightingale_runtime"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS nightingale.dental_periodontal_sites CASCADE")
    op.execute("DROP TABLE IF EXISTS nightingale.dental_periodontal_teeth CASCADE")
    op.execute(
        "DROP TABLE IF EXISTS nightingale.dental_periodontal_chart_histories CASCADE"
    )
    op.execute("DROP TABLE IF EXISTS nightingale.dental_periodontal_charts CASCADE")
