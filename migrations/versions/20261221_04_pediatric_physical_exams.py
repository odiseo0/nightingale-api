"""Create typed pediatric_physical_exams and append-only history tables."""

from alembic import op

revision = "20261221_04"
down_revision = "20261221_03"
branch_labels = None
depends_on = None

_SYSTEMS = (
    ("general_appearance", "gen"),
    ("skin", "skin"),
    ("head_ent", "hent"),
    ("cardiopulmonary", "cp"),
    ("abdomen", "abd"),
    ("genitourinary", "gu"),
    ("musculoskeletal", "msk"),
    ("neurological", "neuro"),
)

_REFLEXES = (
    ("reflex_rooting_status", "r_root"),
    ("reflex_sucking_status", "r_suck"),
    ("reflex_moro_status", "r_moro"),
    ("reflex_palmar_grasp_status", "r_palm"),
)


def _system_columns(pfx: str, *, with_defaults: bool) -> str:
    default_sql = " DEFAULT 'not_examined'" if with_defaults else ""
    parts: list[str] = []
    for name, short in _SYSTEMS:
        parts.append(
            f"{name}_status text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_{short}_st "
            f"CHECK ({name}_status IN ('not_examined','normal','abnormal'))"
        )
        parts.append(
            f"{name}_note text "
            f"CONSTRAINT ck_{pfx}_{short}_nt "
            f"CHECK ({name}_note IS NULL OR ({name}_status <> 'not_examined' AND btrim({name}_note) <> ''))"
        )
    return ",\n            ".join(parts)


def _targeted_columns(pfx: str, *, with_defaults: bool) -> str:
    default_sql = " DEFAULT 'not_examined'" if with_defaults else ""
    parts = [
        (
            f"anterior_fontanelle_status text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_fontanelle "
            f"CHECK (anterior_fontanelle_status IN ('not_examined','normotensive','bulging','sunken','closed'))"
        ),
        (
            f"ortolani_barlow_status text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_ortolani "
            f"CHECK (ortolani_barlow_status IN ('not_examined','negative','positive_right','positive_left','positive_bilateral','not_applicable'))"
        ),
        (
            f"meningeal_signs_status text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_meningeal "
            f"CHECK (meningeal_signs_status IN ('not_examined','absent','present'))"
        ),
    ]
    for col, short in _REFLEXES:
        parts.append(
            f"{col} text NOT NULL{default_sql} "
            f"CONSTRAINT ck_{pfx}_{short} "
            f"CHECK ({col} IN ('not_examined','present_symmetric','asymmetric','absent','not_applicable'))"
        )
    return ",\n            ".join(parts)


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE nightingale.pediatric_physical_exams (
            id uuid PRIMARY KEY CHECK (uuid_extract_version(id) IS NOT DISTINCT FROM 7),
            account_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            examined_at timestamptz NOT NULL CHECK (isfinite(examined_at)),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            age_stage text CONSTRAINT ck_ped_pe_age_stage CHECK (
                age_stage IS NULL OR age_stage IN (
                    'newborn_0_2m','infant_2_24m','preschool_2_5y','school_6_11y','adolescent_12_18y'
                )
            ),
            {_system_columns("ped_pe", with_defaults=True)},
            {_targeted_columns("ped_pe", with_defaults=True)},
            summary_notes text CONSTRAINT ck_ped_pe_summary CHECK (summary_notes IS NULL OR btrim(summary_notes) <> ''),
            record_status text NOT NULL DEFAULT 'valid' CONSTRAINT ck_ped_pe_status CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text CONSTRAINT ck_ped_pe_correction CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            created_by_user_id uuid NOT NULL,
            updated_by_user_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            CONSTRAINT uq_ped_pe_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_ped_pe_patient FOREIGN KEY (account_id, patient_id) REFERENCES nightingale.account_patients(account_id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_pe_encounter FOREIGN KEY (account_id, encounter_id, patient_id) REFERENCES nightingale.clinical_encounters(account_id, id, patient_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_pe_created_by FOREIGN KEY (account_id, created_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_pe_updated_by FOREIGN KEY (account_id, updated_by_user_id) REFERENCES nightingale.account_memberships(account_id, user_id) ON DELETE RESTRICT
        )
    """)

    op.execute(f"""
        CREATE TABLE nightingale.pediatric_physical_exam_histories (
            account_id uuid NOT NULL,
            id uuid NOT NULL,
            patient_id uuid NOT NULL,
            encounter_id uuid,
            examined_at timestamptz NOT NULL CHECK (isfinite(examined_at)),
            captured_at_local timestamptz CHECK (captured_at_local IS NULL OR isfinite(captured_at_local)),
            age_stage text CONSTRAINT ck_ped_peh_age_stage CHECK (
                age_stage IS NULL OR age_stage IN (
                    'newborn_0_2m','infant_2_24m','preschool_2_5y','school_6_11y','adolescent_12_18y'
                )
            ),
            {_system_columns("ped_peh", with_defaults=False)},
            {_targeted_columns("ped_peh", with_defaults=False)},
            summary_notes text CONSTRAINT ck_ped_peh_summary CHECK (summary_notes IS NULL OR btrim(summary_notes) <> ''),
            record_status text NOT NULL CONSTRAINT ck_ped_peh_status CHECK (record_status IN ('valid','entered-in-error')),
            correction_reason text CONSTRAINT ck_ped_peh_correction CHECK (correction_reason IS NULL OR btrim(correction_reason) <> ''),
            version integer NOT NULL CHECK (version >= 1),
            action text NOT NULL CONSTRAINT ck_ped_peh_action CHECK (action IN ('created','updated','invalidated')),
            actor_user_id uuid NOT NULL,
            operation_id uuid NOT NULL CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 7),
            changed_at timestamptz NOT NULL CHECK (isfinite(changed_at)),
            PRIMARY KEY (account_id, id, version),
            CONSTRAINT fk_ped_peh_exam FOREIGN KEY (account_id, id) REFERENCES nightingale.pediatric_physical_exams(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_ped_peh_receipt FOREIGN KEY (account_id, actor_user_id, operation_id) REFERENCES nightingale.operation_receipts(account_id, actor_user_id, operation_id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED
        )
    """)

    op.execute("""
        ALTER TABLE nightingale.pediatric_physical_exams
            ADD CONSTRAINT fk_ped_pe_current_version
            FOREIGN KEY (account_id, id, version)
            REFERENCES nightingale.pediatric_physical_exam_histories(account_id, id, version)
            DEFERRABLE INITIALLY DEFERRED
    """)

    op.execute("""
        CREATE UNIQUE INDEX uq_ped_pe_active_encounter
            ON nightingale.pediatric_physical_exams (account_id, encounter_id)
            WHERE encounter_id IS NOT NULL AND record_status = 'valid'
    """)
    op.execute("""
        CREATE INDEX ix_ped_pe_patient
            ON nightingale.pediatric_physical_exams (account_id, patient_id, record_status, examined_at DESC, id)
    """)
    op.execute("""
        CREATE INDEX ix_ped_peh_receipt
            ON nightingale.pediatric_physical_exam_histories (account_id, actor_user_id, operation_id)
    """)

    parity_cols = (
        "patient_id",
        "encounter_id",
        "examined_at",
        "captured_at_local",
        "age_stage",
        *(col for name, _ in _SYSTEMS for col in (f"{name}_status", f"{name}_note")),
        "anterior_fontanelle_status",
        "ortolani_barlow_status",
        "meningeal_signs_status",
        *(col for col, _ in _REFLEXES),
        "summary_notes",
        "record_status",
        "correction_reason",
    )
    h_row = ", ".join(f"h.{col}" for col in parity_cols)
    e_row = ", ".join(f"e.{col}" for col in parity_cols)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION nightingale.check_pediatric_physical_exam() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_version integer; entries integer;
        BEGIN
            SELECT version INTO current_version FROM nightingale.pediatric_physical_exams
                WHERE account_id=NEW.account_id AND id=NEW.id;
            SELECT count(*),max(version) INTO entries,current_version FROM nightingale.pediatric_physical_exam_histories
                WHERE account_id=NEW.account_id AND id=NEW.id;
            IF current_version IS NULL OR entries<>current_version
                OR (SELECT count(*) FROM nightingale.pediatric_physical_exams e
                    JOIN nightingale.pediatric_physical_exam_histories h
                      ON h.account_id=e.account_id AND h.id=e.id AND h.version=e.version
                    WHERE e.account_id=NEW.account_id AND e.id=NEW.id
                    AND ROW({h_row}) IS NOT DISTINCT FROM ROW({e_row}))<>1 THEN
                RAISE EXCEPTION 'Pediatric physical exam and history disagree' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_pediatric_physical_exam() FROM PUBLIC"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_pediatric_physical_exam_current "
        "AFTER INSERT OR UPDATE ON nightingale.pediatric_physical_exams "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_pediatric_physical_exam()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER check_pediatric_physical_exam_history "
        "AFTER INSERT ON nightingale.pediatric_physical_exam_histories "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION nightingale.check_pediatric_physical_exam()"
    )
    op.execute(
        "CREATE TRIGGER guard_clinical_identity BEFORE UPDATE ON nightingale.pediatric_physical_exams "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_identity()"
    )
    op.execute(
        "CREATE TRIGGER guard_history BEFORE UPDATE OR DELETE ON nightingale.pediatric_physical_exam_histories "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_clinical_history()"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.pediatric_physical_exams TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.pediatric_physical_exam_histories TO nightingale_runtime"
    )


def downgrade() -> None:
    op.execute("DROP TABLE nightingale.pediatric_physical_exams CASCADE")
    op.execute("DROP TABLE nightingale.pediatric_physical_exam_histories")
    op.execute("DROP FUNCTION nightingale.check_pediatric_physical_exam()")
