"""Create typed pediatric dental preventive records and immutable history tables.

Revision ID: 20261215_01
Revises: 20261213_08
Create Date: 2026-12-15
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261215_01"
down_revision: str | Sequence[str] | None = "20261213_08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE nightingale.pediatric_dental_preventive_records (
            id uuid PRIMARY KEY CONSTRAINT ck_pd_prev_id_v7 CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            recorded_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_recorded_fin CHECK (isfinite(recorded_at)),
            captured_at_local timestamptz CONSTRAINT ck_pd_prev_cap_fin CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            caries_risk_level text NOT NULL CONSTRAINT ck_pd_prev_risk CHECK (caries_risk_level IN ('low','moderate','high')),
            fluoride_varnish_applied boolean NOT NULL DEFAULT false,
            fluoride_varnish_product text CONSTRAINT ck_pd_prev_fluoride_prod CHECK (
                fluoride_varnish_product IS NULL
                OR (fluoride_varnish_applied AND btrim(fluoride_varnish_product) <> '')
            ),
            fluoride_next_due_date text CONSTRAINT ck_pd_prev_fluoride_due CHECK (
                fluoride_next_due_date IS NULL
                OR fluoride_next_due_date ~ '^\\d{4}(-\\d{2}(-\\d{2})?)?$'
            ),
            sealant_teeth_fdi smallint[] NOT NULL DEFAULT ARRAY[]::smallint[],
            eruption_stage text NOT NULL CONSTRAINT ck_pd_prev_erupt_stage CHECK (
                eruption_stage IN ('pre_eruption','primary','mixed','permanent')
            ),
            erupting_teeth_fdi smallint[] NOT NULL DEFAULT ARRAY[]::smallint[],
            exfoliating_teeth_fdi smallint[] NOT NULL DEFAULT ARRAY[]::smallint[],
            hygiene_guidance_given boolean NOT NULL DEFAULT false,
            diet_counseling_given boolean NOT NULL DEFAULT false,
            age_guidance_band text CONSTRAINT ck_pd_prev_age_band CHECK (
                age_guidance_band IS NULL
                OR age_guidance_band IN ('0_12m','1_3y','3_6y','6_12y','12_18y')
            ),
            notes text CONSTRAINT ck_pd_prev_notes CHECK (notes IS NULL OR btrim(notes) <> ''),
            record_status text NOT NULL DEFAULT 'valid' CONSTRAINT ck_pd_prev_rec_status CHECK (
                record_status IN ('valid','entered-in-error')
            ),
            correction_reason text CONSTRAINT ck_pd_prev_corr_reason CHECK (
                correction_reason IS NULL OR btrim(correction_reason) <> ''
            ),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_created_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_updated_fin CHECK (
                isfinite(updated_at) AND updated_at >= created_at
            ),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_pd_prev_ver_pos CHECK (version > 0),
            CONSTRAINT uq_pd_prev_acct_id UNIQUE (account_id, id),
            CONSTRAINT uq_pd_prev_acct_id_patient UNIQUE (account_id, id, patient_id),
            FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.pediatric_dental_preventive_record_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            recorded_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_h_rec_fin CHECK (isfinite(recorded_at)),
            captured_at_local timestamptz,
            caries_risk_level text NOT NULL,
            fluoride_varnish_applied boolean NOT NULL,
            fluoride_varnish_product text,
            fluoride_next_due_date text,
            sealant_teeth_fdi smallint[] NOT NULL,
            eruption_stage text NOT NULL,
            erupting_teeth_fdi smallint[] NOT NULL,
            exfoliating_teeth_fdi smallint[] NOT NULL,
            hygiene_guidance_given boolean NOT NULL,
            diet_counseling_given boolean NOT NULL,
            age_guidance_band text,
            notes text,
            record_status text NOT NULL CONSTRAINT ck_pd_prev_h_status CHECK (
                record_status IN ('valid','entered-in-error')
            ),
            correction_reason text,
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_h_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_h_upd_fin CHECK (
                isfinite(updated_at) AND updated_at >= created_at
            ),
            version integer NOT NULL CONSTRAINT ck_pd_prev_h_ver_pos CHECK (version > 0),
            action text NOT NULL CONSTRAINT ck_pd_prev_h_action CHECK (
                action IN ('created','updated','invalidated')
            ),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CONSTRAINT ck_pd_prev_h_op_v7 CHECK (
                uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7
            ),
            changed_at timestamptz NOT NULL CONSTRAINT ck_pd_prev_h_chg_fin CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            FOREIGN KEY (account_id, id) REFERENCES nightingale.pediatric_dental_preventive_records(account_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute(
        "ALTER TABLE nightingale.pediatric_dental_preventive_records "
        "ADD CONSTRAINT pd_prev_records_current_version "
        "FOREIGN KEY (account_id, id, version) "
        "REFERENCES nightingale.pediatric_dental_preventive_record_histories(account_id, id, version) "
        "DEFERRABLE INITIALLY DEFERRED"
    )

    op.execute(
        "CREATE INDEX ix_pd_prev_records_list "
        "ON nightingale.pediatric_dental_preventive_records(account_id, patient_id, record_status, recorded_at DESC, id)"
    )
    op.execute(
        "CREATE INDEX ix_pd_prev_histories_receipt "
        "ON nightingale.pediatric_dental_preventive_record_histories(account_id, actor_user_id, operation_id)"
    )

    op.execute(
        "CREATE TRIGGER guard_clinical_identity "
        "BEFORE UPDATE ON nightingale.pediatric_dental_preventive_records "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.pediatric_dental_preventive_records TO nightingale_runtime"
    )

    op.execute(
        "CREATE TRIGGER guard_history "
        "BEFORE UPDATE OR DELETE ON nightingale.pediatric_dental_preventive_record_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.pediatric_dental_preventive_record_histories TO nightingale_runtime"
    )


def downgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS nightingale.pediatric_dental_preventive_record_histories CASCADE"
    )
    op.execute(
        "DROP TABLE IF EXISTS nightingale.pediatric_dental_preventive_records CASCADE"
    )
