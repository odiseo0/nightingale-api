"""Create typed dental session technical notes and external dental lab order tables.

Revision ID: 20261213_07
Revises: 20261213_06
Create Date: 2026-12-14
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261213_07"
down_revision: str | Sequence[str] | None = "20261213_06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE nightingale.dental_session_notes (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            care_plan_id uuid,
            session_at timestamptz NOT NULL CHECK (isfinite(session_at)),
            branch text NOT NULL CHECK (branch IN (
                'operative','endodontics','surgery_extraction',
                'rehabilitation_implants','periodontics','orthodontics','general'
            )),
            teeth_fdi smallint[] NOT NULL CHECK (cardinality(teeth_fdi) >= 1),
            surfaces text[] CHECK (
                surfaces IS NULL OR surfaces <@ ARRAY[
                    'vestibular','palatina','lingual','mesial','distal',
                    'oclusal','incisal','cervical','radicular'
                ]::text[]
            ),
            anesthesia_technique text CHECK (anesthesia_technique IS NULL OR btrim(anesthesia_technique) <> ''),
            anesthetic_drug text CHECK (anesthetic_drug IS NULL OR btrim(anesthetic_drug) <> ''),
            vasoconstrictor text CHECK (vasoconstrictor IS NULL OR btrim(vasoconstrictor) <> ''),
            anesthesia_carpules numeric(4,2) CHECK (anesthesia_carpules IS NULL OR (anesthesia_carpules > 0 AND anesthesia_carpules <= 20)),
            isolation_kind text CHECK (isolation_kind IS NULL OR isolation_kind IN ('absolute_rubber_dam','relative','none')),
            adhesive_system text CHECK (adhesive_system IS NULL OR btrim(adhesive_system) <> ''),
            resin_brand text CHECK (resin_brand IS NULL OR btrim(resin_brand) <> ''),
            resin_shade text CHECK (resin_shade IS NULL OR btrim(resin_shade) <> ''),
            canal_count smallint CHECK (canal_count IS NULL OR canal_count BETWEEN 1 AND 8),
            working_length_mm numeric(5,2) CHECK (working_length_mm IS NULL OR working_length_mm > 0),
            reference_point text CHECK (reference_point IS NULL OR btrim(reference_point) <> ''),
            master_apical_file text CHECK (master_apical_file IS NULL OR btrim(master_apical_file) <> ''),
            irrigant text CHECK (irrigant IS NULL OR btrim(irrigant) <> ''),
            obturation_or_medication text CHECK (obturation_or_medication IS NULL OR btrim(obturation_or_medication) <> ''),
            extraction_complexity text CHECK (extraction_complexity IS NULL OR extraction_complexity IN ('simple','complex')),
            suture_material text CHECK (suture_material IS NULL OR btrim(suture_material) <> ''),
            suture_removal_due_date text CHECK (suture_removal_due_date IS NULL OR suture_removal_due_date ~ '^\\d{4}(-\\d{2}(-\\d{2})?)?$'),
            implant_brand text CHECK (implant_brand IS NULL OR btrim(implant_brand) <> ''),
            implant_diameter_mm numeric(4,2) CHECK (implant_diameter_mm IS NULL OR implant_diameter_mm > 0),
            implant_length_mm numeric(4,2) CHECK (implant_length_mm IS NULL OR implant_length_mm > 0),
            insertion_torque_ncm numeric(5,2) CHECK (insertion_torque_ncm IS NULL OR insertion_torque_ncm >= 0),
            shade_guide text CHECK (shade_guide IS NULL OR btrim(shade_guide) <> ''),
            cement_type text CHECK (cement_type IS NULL OR cement_type IN ('provisional','definitive')),
            post_op_bite_precaution boolean NOT NULL DEFAULT false,
            post_op_extraction_care boolean NOT NULL DEFAULT false,
            post_op_white_diet boolean NOT NULL DEFAULT false,
            post_op_notes text CHECK (post_op_notes IS NULL OR btrim(post_op_notes) <> ''),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            record_status text NOT NULL DEFAULT 'valid' CHECK (record_status IN ('valid','entered-in-error')),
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
            FOREIGN KEY (account_id, care_plan_id, patient_id) REFERENCES nightingale.care_plans(account_id, id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.dental_session_note_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            care_plan_id uuid,
            session_at timestamptz NOT NULL CHECK (isfinite(session_at)),
            branch text NOT NULL,
            teeth_fdi smallint[] NOT NULL,
            surfaces text[],
            anesthesia_technique text,
            anesthetic_drug text,
            vasoconstrictor text,
            anesthesia_carpules numeric(4,2),
            isolation_kind text,
            adhesive_system text,
            resin_brand text,
            resin_shade text,
            canal_count smallint,
            working_length_mm numeric(5,2),
            reference_point text,
            master_apical_file text,
            irrigant text,
            obturation_or_medication text,
            extraction_complexity text,
            suture_material text,
            suture_removal_due_date text,
            implant_brand text,
            implant_diameter_mm numeric(4,2),
            implant_length_mm numeric(4,2),
            insertion_torque_ncm numeric(5,2),
            shade_guide text,
            cement_type text,
            post_op_bite_precaution boolean NOT NULL,
            post_op_extraction_care boolean NOT NULL,
            post_op_white_diet boolean NOT NULL,
            post_op_notes text,
            captured_at_local timestamptz,
            record_status text NOT NULL CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text,
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL CHECK (version > 0),
            action text NOT NULL CHECK (action IN ('created','updated','invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            FOREIGN KEY (account_id, id) REFERENCES nightingale.dental_session_notes(account_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute(
        "ALTER TABLE nightingale.dental_session_notes "
        "ADD CONSTRAINT dental_session_notes_current_version "
        "FOREIGN KEY (account_id, id, version) "
        "REFERENCES nightingale.dental_session_note_histories(account_id, id, version) "
        "DEFERRABLE INITIALLY DEFERRED"
    )

    op.execute("""
        CREATE TABLE nightingale.dental_lab_orders (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            care_plan_id uuid,
            appointment_id uuid,
            laboratory_name text NOT NULL CHECK (btrim(laboratory_name) <> ''),
            work_type text NOT NULL CHECK (btrim(work_type) <> ''),
            teeth_fdi smallint[] NOT NULL CHECK (cardinality(teeth_fdi) >= 1),
            material text CHECK (material IS NULL OR btrim(material) <> ''),
            shade_spec text CHECK (shade_spec IS NULL OR btrim(shade_spec) <> ''),
            bite_registration_note text CHECK (bite_registration_note IS NULL OR btrim(bite_registration_note) <> ''),
            clinical_stage text NOT NULL DEFAULT 'structure_try_in' CHECK (clinical_stage IN ('structure_try_in','esthetic_try_in','final_cementation')),
            order_status text NOT NULL DEFAULT 'ordered' CHECK (order_status IN ('ordered','sent_to_lab','received_from_lab','try_in_completed','cemented','cancelled')),
            sent_date text CHECK (sent_date IS NULL OR sent_date ~ '^\\d{4}(-\\d{2}(-\\d{2})?)?$'),
            promised_date text CHECK (promised_date IS NULL OR promised_date ~ '^\\d{4}(-\\d{2}(-\\d{2})?)?$'),
            received_date text CHECK (received_date IS NULL OR received_date ~ '^\\d{4}(-\\d{2}(-\\d{2})?)?$'),
            notes text CHECK (notes IS NULL OR btrim(notes) <> ''),
            record_status text NOT NULL DEFAULT 'valid' CHECK (record_status IN ('valid','entered-in-error')),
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
            FOREIGN KEY (account_id, care_plan_id, patient_id) REFERENCES nightingale.care_plans(account_id, id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, appointment_id, patient_id) REFERENCES nightingale.appointments(account_id, id, patient_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.dental_lab_order_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            care_plan_id uuid,
            appointment_id uuid,
            laboratory_name text NOT NULL,
            work_type text NOT NULL,
            teeth_fdi smallint[] NOT NULL,
            material text,
            shade_spec text,
            bite_registration_note text,
            clinical_stage text NOT NULL,
            order_status text NOT NULL,
            sent_date text,
            promised_date text,
            received_date text,
            notes text,
            record_status text NOT NULL CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text,
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL CHECK (version > 0),
            action text NOT NULL CHECK (action IN ('created','updated','invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            FOREIGN KEY (account_id, id) REFERENCES nightingale.dental_lab_orders(account_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute(
        "ALTER TABLE nightingale.dental_lab_orders "
        "ADD CONSTRAINT dental_lab_orders_current_version "
        "FOREIGN KEY (account_id, id, version) "
        "REFERENCES nightingale.dental_lab_order_histories(account_id, id, version) "
        "DEFERRABLE INITIALLY DEFERRED"
    )

    op.execute(
        "CREATE INDEX ix_dental_session_notes_list ON nightingale.dental_session_notes(account_id, patient_id, record_status, session_at, id)"
    )
    op.execute(
        "CREATE INDEX ix_dental_session_note_histories_receipt ON nightingale.dental_session_note_histories(account_id, actor_user_id, operation_id)"
    )
    op.execute(
        "CREATE INDEX ix_dental_lab_orders_list ON nightingale.dental_lab_orders(account_id, patient_id, record_status, order_status, id)"
    )
    op.execute(
        "CREATE INDEX ix_dental_lab_order_histories_receipt ON nightingale.dental_lab_order_histories(account_id, actor_user_id, operation_id)"
    )

    for table in ("dental_session_notes", "dental_lab_orders"):
        op.execute(
            f"CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.{table} FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
        )
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE ON nightingale.{table} TO nightingale_runtime"
        )

    for htable in ("dental_session_note_histories", "dental_lab_order_histories"):
        op.execute(
            f"CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.{htable} FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
        )
        op.execute(
            f"GRANT SELECT, INSERT ON nightingale.{htable} TO nightingale_runtime"
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS nightingale.dental_lab_order_histories CASCADE")
    op.execute("DROP TABLE IF EXISTS nightingale.dental_lab_orders CASCADE")
    op.execute("DROP TABLE IF EXISTS nightingale.dental_session_note_histories CASCADE")
    op.execute("DROP TABLE IF EXISTS nightingale.dental_session_notes CASCADE")
