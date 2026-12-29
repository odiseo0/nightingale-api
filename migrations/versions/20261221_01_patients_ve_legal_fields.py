"""Add VE patient identifiers, home_address, account MRN sequence, and LOPNNA <18 rule."""

from alembic import op

revision = "20261221_01"
down_revision = "20261218_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        DECLARE r record;
        BEGIN
            FOR r IN
                SELECT conname
                FROM pg_constraint c
                JOIN pg_class t ON t.oid = c.conrelid
                JOIN pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'nightingale'
                  AND t.relname = 'patient_identifiers'
                  AND c.contype = 'c'
                  AND pg_get_constraintdef(c.oid) LIKE '%document_type%'
            LOOP
                EXECUTE format(
                    'ALTER TABLE nightingale.patient_identifiers DROP CONSTRAINT %I',
                    r.conname
                );
            END LOOP;
        END $$;
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_identifiers
        ADD CONSTRAINT ck_patient_identifiers_document_type
        CHECK (document_type IN ('national_id', 'passport', 'school_id', 'birth_certificate'))
    """)

    op.execute(r"""
        ALTER TABLE nightingale.account_patients
            ADD COLUMN home_address text
                CONSTRAINT ck_account_patients_home_address
                CHECK (home_address IS NULL OR length(btrim(home_address)) > 0),
            ADD COLUMN medical_record_number text COLLATE "C"
                CONSTRAINT ck_account_patients_mrn
                CHECK (medical_record_number IS NULL OR medical_record_number ~ '^HC-[0-9]{6,}$')
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_account_patients_mrn
            ON nightingale.account_patients (account_id, medical_record_number)
            WHERE medical_record_number IS NOT NULL
    """)

    op.execute("""
        CREATE TABLE nightingale.account_medical_record_sequences (
            account_id uuid PRIMARY KEY REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            last_value integer NOT NULL DEFAULT 0
                CONSTRAINT ck_account_mrn_seq_last_value CHECK (last_value >= 0),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_account_mrn_seq_updated_at CHECK (isfinite(updated_at))
        )
    """)
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.account_medical_record_sequences TO nightingale_runtime"
    )

    # Temporarily disable update/completeness triggers during deterministic backfill
    # so existing rows receive HC-000001.. without bumping versions or failing legacy states.
    op.execute(
        "ALTER TABLE nightingale.account_patients DISABLE TRIGGER guard_patient_record"
    )
    op.execute(
        "ALTER TABLE nightingale.account_patients DISABLE TRIGGER patient_completeness"
    )
    op.execute("""
        WITH ranked AS (
            SELECT
                account_id,
                patient_id,
                row_number() OVER (
                    PARTITION BY account_id
                    ORDER BY created_at ASC, patient_id ASC
                ) AS seq_num
            FROM nightingale.account_patients
            WHERE medical_record_number IS NULL
        )
        UPDATE nightingale.account_patients ap
        SET medical_record_number = CASE
            WHEN ranked.seq_num < 1000000 THEN 'HC-' || lpad(ranked.seq_num::text, 6, '0')
            ELSE 'HC-' || ranked.seq_num::text
        END
        FROM ranked
        WHERE ap.account_id = ranked.account_id
          AND ap.patient_id = ranked.patient_id
    """)
    op.execute("""
        INSERT INTO nightingale.account_medical_record_sequences (account_id, last_value, updated_at)
        SELECT account_id, COUNT(*)::integer, CURRENT_TIMESTAMP
        FROM nightingale.account_patients
        WHERE medical_record_number IS NOT NULL
        GROUP BY account_id
        ON CONFLICT (account_id) DO UPDATE
        SET last_value = GREATEST(
                nightingale.account_medical_record_sequences.last_value,
                EXCLUDED.last_value
            ),
            updated_at = EXCLUDED.updated_at
    """)
    op.execute(
        "ALTER TABLE nightingale.account_patients ENABLE TRIGGER patient_completeness"
    )
    op.execute(
        "ALTER TABLE nightingale.account_patients ENABLE TRIGGER guard_patient_record"
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_patient_record() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.updated_at<OLD.updated_at THEN
                RAISE EXCEPTION 'Patient record times are immutable or monotonic' USING ERRCODE='23514';
            END IF;
            IF TG_TABLE_NAME='patients' THEN
                IF NEW.id IS DISTINCT FROM OLD.id THEN
                    RAISE EXCEPTION 'Patient identity is immutable' USING ERRCODE='23514';
                END IF;
            ELSE
                IF NEW.patient_id IS DISTINCT FROM OLD.patient_id OR NEW.version<>OLD.version+1 THEN
                    RAISE EXCEPTION 'Patient reference or version is invalid' USING ERRCODE='23514';
                END IF;
                IF TG_TABLE_NAME='account_patients' THEN
                    IF NEW.account_id IS DISTINCT FROM OLD.account_id THEN
                        RAISE EXCEPTION 'Profile account is immutable' USING ERRCODE='23514';
                    END IF;
                    IF OLD.medical_record_number IS NOT NULL AND NEW.medical_record_number IS DISTINCT FROM OLD.medical_record_number THEN
                        RAISE EXCEPTION 'Medical record number is immutable' USING ERRCODE='23514';
                    END IF;
                ELSE
                    IF NEW.id IS DISTINCT FROM OLD.id OR
                        (OLD.verification_status<>'declared' AND
                            (NEW.issuing_country,NEW.document_type,NEW.document_number) IS DISTINCT FROM
                            (OLD.issuing_country,OLD.document_type,OLD.document_number)) OR
                        (OLD.verified_at IS NOT NULL AND (NEW.verified_at,NEW.verified_by_user_id)
                            IS DISTINCT FROM (OLD.verified_at,OLD.verified_by_user_id)) OR
                        (OLD.verified_at IS NULL AND NEW.verified_at IS NOT NULL AND
                            NOT (OLD.verification_status='declared' AND NEW.verification_status='verified')) OR
                        (OLD.verification_status='verified' AND NEW.verification_status NOT IN ('verified','invalidated')) OR
                        (OLD.verification_status='invalidated' AND NEW.verification_status<>'invalidated') THEN
                        RAISE EXCEPTION 'Document identity or evidence is immutable' USING ERRCODE='23514';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.guard_patient_record() FROM PUBLIC")

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_completeness() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            changed jsonb;
            target record;
            scope record;
            profile nightingale.account_patients%ROWTYPE;
            instant timestamptz;
            local_day date;
            responsible boolean;
            identified boolean;
            minor boolean;
        BEGIN
            IF TG_OP='DELETE' THEN changed=to_jsonb(OLD); ELSE changed=to_jsonb(NEW); END IF;
            IF TG_TABLE_NAME='patient_identifiers' THEN
                PERFORM id FROM nightingale.patients WHERE id=(changed->>'patient_id')::uuid FOR UPDATE;
                FOR scope IN SELECT account_id FROM nightingale.account_patients
                    WHERE patient_id=(changed->>'patient_id')::uuid ORDER BY account_id LOOP
                    PERFORM account_id FROM nightingale.account_sync_heads WHERE account_id=scope.account_id FOR UPDATE;
                END LOOP;
            ELSE
                PERFORM account_id FROM nightingale.account_sync_heads WHERE account_id=(changed->>'account_id')::uuid FOR UPDATE;
            END IF;
            FOR target IN SELECT ap.account_id,ap.patient_id FROM nightingale.account_patients ap
                WHERE (TG_TABLE_NAME='patient_identifiers' AND ap.patient_id=(changed->>'patient_id')::uuid)
                    OR (TG_TABLE_NAME='contact_people' AND ap.account_id=(changed->>'account_id')::uuid AND EXISTS (
                        SELECT FROM nightingale.patient_contact_relationships r WHERE r.account_id=ap.account_id
                            AND r.patient_id=ap.patient_id AND r.contact_person_id=(changed->>'id')::uuid))
                    OR (TG_TABLE_NAME IN ('account_patients','patient_contact_relationships')
                        AND ap.account_id=(changed->>'account_id')::uuid AND ap.patient_id=(changed->>'patient_id')::uuid)
                ORDER BY ap.patient_id,ap.account_id
            LOOP
                PERFORM id FROM nightingale.patients WHERE id=target.patient_id FOR UPDATE;
                SELECT * INTO profile FROM nightingale.account_patients
                    WHERE account_id=target.account_id AND patient_id=target.patient_id FOR UPDATE;
                IF NOT FOUND OR profile.completion_status='draft' THEN CONTINUE; END IF;
                instant=clock_timestamp();
                SELECT (instant AT TIME ZONE time_zone)::date INTO local_day
                    FROM nightingale.accounts WHERE id=profile.account_id;
                SELECT EXISTS (SELECT FROM nightingale.patient_contact_relationships r
                    JOIN nightingale.contact_people c ON c.account_id=r.account_id AND c.id=r.contact_person_id
                    WHERE r.account_id=profile.account_id AND r.patient_id=profile.patient_id
                        AND r.status='active' AND r.is_responsible_contact AND r.valid_from<=instant
                        AND (r.valid_until IS NULL OR instant<r.valid_until)
                        AND c.status='active' AND c.phone_code IS NOT NULL AND c.phone IS NOT NULL) INTO responsible;
                SELECT EXISTS (SELECT FROM nightingale.patient_identifiers d
                    WHERE d.patient_id=profile.patient_id AND d.verification_status IN ('declared','verified')) INTO identified;
                minor=profile.birth_date IS NOT NULL AND profile.birth_date<=local_day AND
                    extract(year FROM local_day)-extract(year FROM profile.birth_date)
                    -(to_char(local_day,'MMDD')<to_char(profile.birth_date,'MMDD'))::integer<18;
                IF profile.full_name IS NULL OR profile.identification_basis IS NULL OR
                    (minor AND NOT responsible) OR
                    (profile.identification_basis='own_document' AND (NOT identified OR
                        NOT (responsible OR (profile.phone_code IS NOT NULL AND profile.phone IS NOT NULL)))) OR
                    (profile.identification_basis='minor_without_document' AND NOT (minor AND responsible)) THEN
                    RAISE EXCEPTION 'Patient completeness requires current identification and contact'
                        USING ERRCODE='23514',CONSTRAINT='patient_completeness';
                END IF;
            END LOOP;
            RETURN NULL;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_patient_completeness() FROM PUBLIC"
    )


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.check_patient_completeness() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            changed jsonb;
            target record;
            scope record;
            profile nightingale.account_patients%ROWTYPE;
            instant timestamptz;
            local_day date;
            responsible boolean;
            identified boolean;
            minor boolean;
        BEGIN
            IF TG_OP='DELETE' THEN changed=to_jsonb(OLD); ELSE changed=to_jsonb(NEW); END IF;
            IF TG_TABLE_NAME='patient_identifiers' THEN
                PERFORM id FROM nightingale.patients WHERE id=(changed->>'patient_id')::uuid FOR UPDATE;
                FOR scope IN SELECT account_id FROM nightingale.account_patients
                    WHERE patient_id=(changed->>'patient_id')::uuid ORDER BY account_id LOOP
                    PERFORM account_id FROM nightingale.account_sync_heads WHERE account_id=scope.account_id FOR UPDATE;
                END LOOP;
            ELSE
                PERFORM account_id FROM nightingale.account_sync_heads WHERE account_id=(changed->>'account_id')::uuid FOR UPDATE;
            END IF;
            FOR target IN SELECT ap.account_id,ap.patient_id FROM nightingale.account_patients ap
                WHERE (TG_TABLE_NAME='patient_identifiers' AND ap.patient_id=(changed->>'patient_id')::uuid)
                    OR (TG_TABLE_NAME='contact_people' AND ap.account_id=(changed->>'account_id')::uuid AND EXISTS (
                        SELECT FROM nightingale.patient_contact_relationships r WHERE r.account_id=ap.account_id
                            AND r.patient_id=ap.patient_id AND r.contact_person_id=(changed->>'id')::uuid))
                    OR (TG_TABLE_NAME IN ('account_patients','patient_contact_relationships')
                        AND ap.account_id=(changed->>'account_id')::uuid AND ap.patient_id=(changed->>'patient_id')::uuid)
                ORDER BY ap.patient_id,ap.account_id
            LOOP
                PERFORM id FROM nightingale.patients WHERE id=target.patient_id FOR UPDATE;
                SELECT * INTO profile FROM nightingale.account_patients
                    WHERE account_id=target.account_id AND patient_id=target.patient_id FOR UPDATE;
                IF NOT FOUND OR profile.completion_status='draft' THEN CONTINUE; END IF;
                instant=clock_timestamp();
                SELECT (instant AT TIME ZONE time_zone)::date INTO local_day
                    FROM nightingale.accounts WHERE id=profile.account_id;
                SELECT EXISTS (SELECT FROM nightingale.patient_contact_relationships r
                    JOIN nightingale.contact_people c ON c.account_id=r.account_id AND c.id=r.contact_person_id
                    WHERE r.account_id=profile.account_id AND r.patient_id=profile.patient_id
                        AND r.status='active' AND r.is_responsible_contact AND r.valid_from<=instant
                        AND (r.valid_until IS NULL OR instant<r.valid_until)
                        AND c.status='active' AND c.phone_code IS NOT NULL AND c.phone IS NOT NULL) INTO responsible;
                SELECT EXISTS (SELECT FROM nightingale.patient_identifiers d
                    WHERE d.patient_id=profile.patient_id AND d.verification_status IN ('declared','verified')) INTO identified;
                minor=profile.birth_date IS NOT NULL AND profile.birth_date<=local_day AND
                    extract(year FROM local_day)-extract(year FROM profile.birth_date)
                    -(to_char(local_day,'MMDD')<to_char(profile.birth_date,'MMDD'))::integer<18;
                IF profile.full_name IS NULL OR profile.identification_basis IS NULL OR
                    (profile.identification_basis='own_document' AND (NOT identified OR
                        NOT (responsible OR (profile.phone_code IS NOT NULL AND profile.phone IS NOT NULL)))) OR
                    (profile.identification_basis='minor_without_document' AND NOT (minor AND responsible)) THEN
                    RAISE EXCEPTION 'Patient completeness requires current identification and contact'
                        USING ERRCODE='23514',CONSTRAINT='patient_completeness';
                END IF;
            END LOOP;
            RETURN NULL;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.check_patient_completeness() FROM PUBLIC"
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_patient_record() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.updated_at<OLD.updated_at THEN
                RAISE EXCEPTION 'Patient record times are immutable or monotonic' USING ERRCODE='23514';
            END IF;
            IF TG_TABLE_NAME='patients' THEN
                IF NEW.id IS DISTINCT FROM OLD.id THEN
                    RAISE EXCEPTION 'Patient identity is immutable' USING ERRCODE='23514';
                END IF;
            ELSE
                IF NEW.patient_id IS DISTINCT FROM OLD.patient_id OR NEW.version<>OLD.version+1 THEN
                    RAISE EXCEPTION 'Patient reference or version is invalid' USING ERRCODE='23514';
                END IF;
                IF TG_TABLE_NAME='account_patients' THEN
                    IF NEW.account_id IS DISTINCT FROM OLD.account_id THEN
                        RAISE EXCEPTION 'Profile account is immutable' USING ERRCODE='23514';
                    END IF;
                ELSE
                    IF NEW.id IS DISTINCT FROM OLD.id OR
                        (OLD.verification_status<>'declared' AND
                            (NEW.issuing_country,NEW.document_type,NEW.document_number) IS DISTINCT FROM
                            (OLD.issuing_country,OLD.document_type,OLD.document_number)) OR
                        (OLD.verified_at IS NOT NULL AND (NEW.verified_at,NEW.verified_by_user_id)
                            IS DISTINCT FROM (OLD.verified_at,OLD.verified_by_user_id)) OR
                        (OLD.verified_at IS NULL AND NEW.verified_at IS NOT NULL AND
                            NOT (OLD.verification_status='declared' AND NEW.verification_status='verified')) OR
                        (OLD.verification_status='verified' AND NEW.verification_status NOT IN ('verified','invalidated')) OR
                        (OLD.verification_status='invalidated' AND NEW.verification_status<>'invalidated') THEN
                        RAISE EXCEPTION 'Document identity or evidence is immutable' USING ERRCODE='23514';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nightingale.guard_patient_record() FROM PUBLIC")

    op.execute("DROP TABLE nightingale.account_medical_record_sequences")
    op.execute("DROP INDEX nightingale.uq_account_patients_mrn")
    op.execute("""
        ALTER TABLE nightingale.account_patients
            DROP CONSTRAINT ck_account_patients_mrn,
            DROP CONSTRAINT ck_account_patients_home_address,
            DROP COLUMN medical_record_number,
            DROP COLUMN home_address
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_identifiers
            DROP CONSTRAINT ck_patient_identifiers_document_type
    """)
    op.execute("""
        ALTER TABLE nightingale.patient_identifiers
        ADD CONSTRAINT patient_identifiers_document_type_check
        CHECK (document_type IN ('national_id', 'passport'))
    """)
