"""Add arrival_status and operational timestamps to appointments (Wave 2).

Revision ID: 20261227_02
Revises: 20261227_01
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261227_02"
down_revision: str | Sequence[str] | None = "20261227_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_ACTIONS = "'created','confirmed','rescheduled','cancelled','completed','no_show'"
_NEW_ACTIONS = f"{_OLD_ACTIONS},'checked_in','consultation_started','checked_out'"

_ARRIVAL_STATE_CHECK = """(
    (arrival_status = 'not_arrived'
        AND arrived_at IS NULL
        AND consultation_started_at IS NULL
        AND checked_out_at IS NULL)
    OR (arrival_status = 'waiting'
        AND arrived_at IS NOT NULL
        AND consultation_started_at IS NULL
        AND checked_out_at IS NULL)
    OR (arrival_status = 'in_consultation'
        AND consultation_started_at IS NOT NULL
        AND checked_out_at IS NULL
        AND (arrived_at IS NULL OR arrived_at <= consultation_started_at))
    OR (arrival_status = 'checked_out'
        AND consultation_started_at IS NOT NULL
        AND checked_out_at IS NOT NULL
        AND consultation_started_at <= checked_out_at
        AND (arrived_at IS NULL OR arrived_at <= consultation_started_at))
)"""

_STATUS_ARRIVAL_MATRIX_CHECK = """(
    (status NOT IN ('cancelled', 'no_show') OR arrival_status = 'not_arrived')
    AND NOT (status = 'completed' AND arrival_status = 'waiting')
)"""


def upgrade() -> None:
    op.execute(f"""
        ALTER TABLE nightingale.appointments
            ADD COLUMN arrival_status text NOT NULL DEFAULT 'not_arrived'
                CONSTRAINT ck_appointments_arrival_status
                CHECK (arrival_status IN ('not_arrived','waiting','in_consultation','checked_out')),
            ADD COLUMN arrived_at timestamptz
                CONSTRAINT ck_appointments_arrived_at_finite
                CHECK (arrived_at IS NULL OR isfinite(arrived_at)),
            ADD COLUMN consultation_started_at timestamptz
                CONSTRAINT ck_appointments_consultation_started_at_finite
                CHECK (consultation_started_at IS NULL OR isfinite(consultation_started_at)),
            ADD COLUMN checked_out_at timestamptz
                CONSTRAINT ck_appointments_checked_out_at_finite
                CHECK (checked_out_at IS NULL OR isfinite(checked_out_at)),
            ADD CONSTRAINT ck_appointments_arrival_timestamps
                CHECK {_ARRIVAL_STATE_CHECK},
            ADD CONSTRAINT ck_appointments_arrival_bounds
                CHECK (
                    (arrived_at IS NULL OR arrived_at BETWEEN created_at AND updated_at)
                    AND (consultation_started_at IS NULL OR consultation_started_at BETWEEN created_at AND updated_at)
                    AND (checked_out_at IS NULL OR checked_out_at BETWEEN created_at AND updated_at)
                ),
            ADD CONSTRAINT ck_appointments_status_arrival_matrix
                CHECK {_STATUS_ARRIVAL_MATRIX_CHECK}
    """)

    op.execute(f"""
        ALTER TABLE nightingale.appointment_histories
            ADD COLUMN arrival_status text NOT NULL DEFAULT 'not_arrived'
                CONSTRAINT ck_appointment_histories_arrival_status
                CHECK (arrival_status IN ('not_arrived','waiting','in_consultation','checked_out')),
            ADD COLUMN arrived_at timestamptz
                CONSTRAINT ck_appointment_histories_arrived_at_finite
                CHECK (arrived_at IS NULL OR isfinite(arrived_at)),
            ADD COLUMN consultation_started_at timestamptz
                CONSTRAINT ck_appointment_histories_consultation_started_at_finite
                CHECK (consultation_started_at IS NULL OR isfinite(consultation_started_at)),
            ADD COLUMN checked_out_at timestamptz
                CONSTRAINT ck_appointment_histories_checked_out_at_finite
                CHECK (checked_out_at IS NULL OR isfinite(checked_out_at)),
            ADD CONSTRAINT ck_appointment_histories_arrival_timestamps
                CHECK {_ARRIVAL_STATE_CHECK},
            ADD CONSTRAINT ck_appointment_histories_arrival_bounds
                CHECK (
                    (arrived_at IS NULL OR arrived_at <= changed_at)
                    AND (consultation_started_at IS NULL OR consultation_started_at <= changed_at)
                    AND (checked_out_at IS NULL OR checked_out_at <= changed_at)
                ),
            ADD CONSTRAINT ck_appointment_histories_status_arrival_matrix
                CHECK {_STATUS_ARRIVAL_MATRIX_CHECK}
    """)

    op.execute("""
        CREATE INDEX ix_appointments_account_active_arrival
            ON nightingale.appointments(account_id, arrival_status, starts_at, id)
            INCLUDE (ends_at)
            WHERE arrival_status IN ('waiting', 'in_consultation')
    """)

    op.execute("""
        DO $$
        DECLARE
            constraint_name text;
        BEGIN
            FOR constraint_name IN
                SELECT con.conname
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
                WHERE nsp.nspname = 'nightingale'
                  AND rel.relname = 'appointment_histories'
                  AND con.contype = 'c'
                  AND con.conkey = ARRAY[(
                      SELECT att.attnum
                      FROM pg_attribute att
                      WHERE att.attrelid = rel.oid
                        AND att.attname = 'action'
                        AND NOT att.attisdropped
                  )]
            LOOP
                EXECUTE format(
                    'ALTER TABLE nightingale.appointment_histories DROP CONSTRAINT %I',
                    constraint_name
                );
            END LOOP;
        END;
        $$;
    """)
    op.execute(f"""
        ALTER TABLE nightingale.appointment_histories
            ADD CONSTRAINT ck_appointment_histories_action
            CHECK (action IN ({_NEW_ACTIONS}))
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.validate_appointment_history(target uuid, entry_version integer)
        RETURNS void LANGUAGE plpgsql AS $$
        DECLARE
            a nightingale.appointments;
            h nightingale.appointment_histories;
            first_entry nightingale.appointment_histories;
            latest nightingale.appointment_histories;
            previous nightingale.appointment_histories;
            entry_count bigint;
            first_version integer;
            last_version integer;
        BEGIN
            SELECT * INTO a FROM nightingale.appointments WHERE id=target FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Missing appointment' USING ERRCODE='23514';
            END IF;
            SELECT count(*),min(version),max(version) INTO entry_count,first_version,last_version
                FROM nightingale.appointment_histories WHERE appointment_id=target;
            IF entry_count<>a.version OR first_version IS DISTINCT FROM 1 OR last_version IS DISTINCT FROM a.version THEN
                RAISE EXCEPTION 'History versions are not contiguous' USING ERRCODE='23514';
            END IF;
            SELECT * INTO latest FROM nightingale.appointment_histories WHERE appointment_id=target AND version=a.version;
            SELECT * INTO first_entry FROM nightingale.appointment_histories WHERE appointment_id=target AND version=1;
            IF (a.account_id,a.status,a.starts_at,a.ends_at,a.confirmed_at,
                a.arrival_status,a.arrived_at,a.consultation_started_at,a.checked_out_at,
                a.responsible_contact_id,
                a.service_name_snapshot,a.offered_duration_minutes_snapshot,a.professional_name_snapshot,
                a.location_name_snapshot,a.location_address_snapshot,a.location_country_snapshot,
                a.location_state_snapshot,a.location_city_snapshot,a.time_zone_snapshot,a.updated_at,a.created_at)
                IS DISTINCT FROM
               (latest.account_id,latest.status,latest.starts_at,latest.ends_at,latest.confirmed_at,
                latest.arrival_status,latest.arrived_at,latest.consultation_started_at,latest.checked_out_at,
                latest.responsible_contact_id,
                latest.service_name_snapshot,latest.offered_duration_minutes_snapshot,latest.professional_name_snapshot,
                latest.location_name_snapshot,latest.location_address_snapshot,latest.location_country_snapshot,
                latest.location_state_snapshot,latest.location_city_snapshot,latest.time_zone_snapshot,latest.changed_at,first_entry.changed_at) THEN
                RAISE EXCEPTION 'Current appointment differs from history' USING ERRCODE='23514';
            END IF;
            SELECT * INTO h FROM nightingale.appointment_histories WHERE appointment_id=target AND version=entry_version;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Missing history entry' USING ERRCODE='23514';
            END IF;
            IF (h.account_id,h.responsible_contact_id,h.service_name_snapshot,h.offered_duration_minutes_snapshot,
                h.professional_name_snapshot,h.location_name_snapshot,h.location_address_snapshot,
                h.location_country_snapshot,h.location_state_snapshot,h.location_city_snapshot,h.time_zone_snapshot)
                IS DISTINCT FROM
               (a.account_id,first_entry.responsible_contact_id,first_entry.service_name_snapshot,first_entry.offered_duration_minutes_snapshot,
                first_entry.professional_name_snapshot,first_entry.location_name_snapshot,first_entry.location_address_snapshot,
                first_entry.location_country_snapshot,first_entry.location_state_snapshot,first_entry.location_city_snapshot,first_entry.time_zone_snapshot) THEN
                RAISE EXCEPTION 'History references or agreed values changed' USING ERRCODE='23514';
            END IF;
            IF h.actor_kind='contact' AND NOT EXISTS (
                SELECT FROM nightingale.patient_contact_relationships
                WHERE account_id=a.account_id AND patient_id=a.patient_id AND contact_person_id=h.actor_contact_person_id
            ) THEN
                RAISE EXCEPTION 'History actor has no patient relationship' USING ERRCODE='23514';
            END IF;
            IF h.version=1 THEN
                IF h.action<>'created' OR h.status<>'scheduled' OR h.confirmed_at IS NOT NULL
                    OR h.arrival_status<>'not_arrived' OR h.arrived_at IS NOT NULL
                    OR h.consultation_started_at IS NOT NULL OR h.checked_out_at IS NOT NULL
                    OR h.actor_kind<>'staff' THEN
                    RAISE EXCEPTION 'Invalid first history entry' USING ERRCODE='23514';
                END IF;
                RETURN;
            END IF;
            SELECT * INTO previous FROM nightingale.appointment_histories WHERE appointment_id=target AND version=h.version-1;
            IF NOT FOUND OR h.changed_at<previous.changed_at THEN
                RAISE EXCEPTION 'Invalid history predecessor' USING ERRCODE='23514';
            END IF;
            IF h.action='checked_out' THEN
                IF previous.status NOT IN ('scheduled','confirmed','completed') THEN
                    RAISE EXCEPTION 'Invalid history predecessor' USING ERRCODE='23514';
                END IF;
            ELSIF previous.status NOT IN ('scheduled','confirmed') THEN
                RAISE EXCEPTION 'Invalid history predecessor' USING ERRCODE='23514';
            END IF;
            IF h.action='rescheduled' THEN
                IF previous.arrival_status IN ('in_consultation','checked_out')
                    OR h.status<>'scheduled' OR h.confirmed_at IS NOT NULL
                    OR h.arrival_status<>'not_arrived' OR h.arrived_at IS NOT NULL
                    OR h.consultation_started_at IS NOT NULL OR h.checked_out_at IS NOT NULL
                    OR h.ends_at-h.starts_at<>previous.ends_at-previous.starts_at
                    OR (h.starts_at,h.ends_at) IS NOT DISTINCT FROM (previous.starts_at,previous.ends_at) THEN
                    RAISE EXCEPTION 'Invalid reschedule history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='confirmed' THEN
                IF previous.status<>'scheduled' OR previous.arrival_status<>'not_arrived'
                    OR h.status<>'confirmed' OR h.confirmed_at IS DISTINCT FROM h.changed_at
                    OR (h.starts_at,h.ends_at) IS DISTINCT FROM (previous.starts_at,previous.ends_at)
                    OR (h.arrival_status,h.arrived_at,h.consultation_started_at,h.checked_out_at)
                       IS DISTINCT FROM
                       (previous.arrival_status,previous.arrived_at,previous.consultation_started_at,previous.checked_out_at) THEN
                    RAISE EXCEPTION 'Invalid confirmation history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='cancelled' THEN
                IF previous.arrival_status IN ('in_consultation','checked_out')
                    OR h.status<>'cancelled'
                    OR (h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR h.arrival_status<>'not_arrived' OR h.arrived_at IS NOT NULL
                    OR h.consultation_started_at IS NOT NULL OR h.checked_out_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Invalid cancellation history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='completed' THEN
                IF previous.arrival_status='waiting'
                    OR h.status<>'completed'
                    OR (h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR (h.arrival_status,h.arrived_at,h.consultation_started_at,h.checked_out_at)
                       IS DISTINCT FROM
                       (previous.arrival_status,previous.arrived_at,previous.consultation_started_at,previous.checked_out_at)
                    OR h.changed_at<h.starts_at THEN
                    RAISE EXCEPTION 'Invalid completion history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='no_show' THEN
                IF previous.arrival_status<>'not_arrived'
                    OR h.status<>'no_show'
                    OR (h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR (h.arrival_status,h.arrived_at,h.consultation_started_at,h.checked_out_at)
                       IS DISTINCT FROM
                       (previous.arrival_status,previous.arrived_at,previous.consultation_started_at,previous.checked_out_at)
                    OR h.changed_at<h.starts_at THEN
                    RAISE EXCEPTION 'Invalid no-show history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='checked_in' THEN
                IF h.actor_kind<>'staff'
                    OR previous.arrival_status<>'not_arrived'
                    OR h.arrival_status<>'waiting'
                    OR (h.status,h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.status,previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR h.arrived_at IS DISTINCT FROM h.changed_at
                    OR h.consultation_started_at IS NOT NULL
                    OR h.checked_out_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Invalid check-in history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='consultation_started' THEN
                IF h.actor_kind<>'staff'
                    OR previous.arrival_status NOT IN ('not_arrived','waiting')
                    OR h.arrival_status<>'in_consultation'
                    OR (h.status,h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.status,previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR h.arrived_at IS DISTINCT FROM previous.arrived_at
                    OR h.consultation_started_at IS DISTINCT FROM h.changed_at
                    OR h.checked_out_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Invalid consultation start history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='checked_out' THEN
                IF h.actor_kind<>'staff'
                    OR previous.arrival_status<>'in_consultation'
                    OR h.arrival_status<>'checked_out'
                    OR (h.status,h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                       (previous.status,previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR h.arrived_at IS DISTINCT FROM previous.arrived_at
                    OR h.consultation_started_at IS DISTINCT FROM previous.consultation_started_at
                    OR h.checked_out_at IS DISTINCT FROM h.changed_at THEN
                    RAISE EXCEPTION 'Invalid check-out history' USING ERRCODE='23514';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid history action' USING ERRCODE='23514';
            END IF;
        END; $$
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.validate_appointment_history(target uuid, entry_version integer)
        RETURNS void LANGUAGE plpgsql AS $$
        DECLARE
            a nightingale.appointments;
            h nightingale.appointment_histories;
            first_entry nightingale.appointment_histories;
            latest nightingale.appointment_histories;
            previous nightingale.appointment_histories;
            entry_count bigint;
            first_version integer;
            last_version integer;
        BEGIN
            SELECT * INTO a FROM nightingale.appointments WHERE id=target FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Missing appointment' USING ERRCODE='23514';
            END IF;
            SELECT count(*),min(version),max(version) INTO entry_count,first_version,last_version
                FROM nightingale.appointment_histories WHERE appointment_id=target;
            IF entry_count<>a.version OR first_version IS DISTINCT FROM 1 OR last_version IS DISTINCT FROM a.version THEN
                RAISE EXCEPTION 'History versions are not contiguous' USING ERRCODE='23514';
            END IF;
            SELECT * INTO latest FROM nightingale.appointment_histories WHERE appointment_id=target AND version=a.version;
            SELECT * INTO first_entry FROM nightingale.appointment_histories WHERE appointment_id=target AND version=1;
            IF (a.account_id,a.status,a.starts_at,a.ends_at,a.confirmed_at,a.responsible_contact_id,
                a.service_name_snapshot,a.offered_duration_minutes_snapshot,a.professional_name_snapshot,
                a.location_name_snapshot,a.location_address_snapshot,a.location_country_snapshot,
                a.location_state_snapshot,a.location_city_snapshot,a.time_zone_snapshot,a.updated_at,a.created_at)
                IS DISTINCT FROM
               (latest.account_id,latest.status,latest.starts_at,latest.ends_at,latest.confirmed_at,latest.responsible_contact_id,
                latest.service_name_snapshot,latest.offered_duration_minutes_snapshot,latest.professional_name_snapshot,
                latest.location_name_snapshot,latest.location_address_snapshot,latest.location_country_snapshot,
                latest.location_state_snapshot,latest.location_city_snapshot,latest.time_zone_snapshot,latest.changed_at,first_entry.changed_at) THEN
                RAISE EXCEPTION 'Current appointment differs from history' USING ERRCODE='23514';
            END IF;
            SELECT * INTO h FROM nightingale.appointment_histories WHERE appointment_id=target AND version=entry_version;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Missing history entry' USING ERRCODE='23514';
            END IF;
            IF (h.account_id,h.responsible_contact_id,h.service_name_snapshot,h.offered_duration_minutes_snapshot,
                h.professional_name_snapshot,h.location_name_snapshot,h.location_address_snapshot,
                h.location_country_snapshot,h.location_state_snapshot,h.location_city_snapshot,h.time_zone_snapshot)
                IS DISTINCT FROM
               (a.account_id,first_entry.responsible_contact_id,first_entry.service_name_snapshot,first_entry.offered_duration_minutes_snapshot,
                first_entry.professional_name_snapshot,first_entry.location_name_snapshot,first_entry.location_address_snapshot,
                first_entry.location_country_snapshot,first_entry.location_state_snapshot,first_entry.location_city_snapshot,first_entry.time_zone_snapshot) THEN
                RAISE EXCEPTION 'History references or agreed values changed' USING ERRCODE='23514';
            END IF;
            IF h.actor_kind='contact' AND NOT EXISTS (
                SELECT FROM nightingale.patient_contact_relationships
                WHERE account_id=a.account_id AND patient_id=a.patient_id AND contact_person_id=h.actor_contact_person_id
            ) THEN
                RAISE EXCEPTION 'History actor has no patient relationship' USING ERRCODE='23514';
            END IF;
            IF h.version=1 THEN
                IF h.action<>'created' OR h.status<>'scheduled' OR h.confirmed_at IS NOT NULL OR h.actor_kind<>'staff' THEN
                    RAISE EXCEPTION 'Invalid first history entry' USING ERRCODE='23514';
                END IF;
                RETURN;
            END IF;
            SELECT * INTO previous FROM nightingale.appointment_histories WHERE appointment_id=target AND version=h.version-1;
            IF NOT FOUND OR previous.status NOT IN ('scheduled','confirmed') OR h.changed_at<previous.changed_at THEN
                RAISE EXCEPTION 'Invalid history predecessor' USING ERRCODE='23514';
            END IF;
            IF h.action='rescheduled' THEN
                IF h.status<>'scheduled' OR h.confirmed_at IS NOT NULL
                    OR h.ends_at-h.starts_at<>previous.ends_at-previous.starts_at
                    OR (h.starts_at,h.ends_at) IS NOT DISTINCT FROM (previous.starts_at,previous.ends_at) THEN
                    RAISE EXCEPTION 'Invalid reschedule history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action='confirmed' THEN
                IF previous.status<>'scheduled' OR h.status<>'confirmed' OR h.confirmed_at IS DISTINCT FROM h.changed_at
                    OR (h.starts_at,h.ends_at) IS DISTINCT FROM (previous.starts_at,previous.ends_at) THEN
                    RAISE EXCEPTION 'Invalid confirmation history' USING ERRCODE='23514';
                END IF;
            ELSIF h.action IN ('cancelled','completed','no_show') THEN
                IF h.status<>h.action OR (h.starts_at,h.ends_at,h.confirmed_at) IS DISTINCT FROM
                    (previous.starts_at,previous.ends_at,previous.confirmed_at)
                    OR (h.action IN ('completed','no_show') AND h.changed_at<h.starts_at) THEN
                    RAISE EXCEPTION 'Invalid terminal history' USING ERRCODE='23514';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid history action' USING ERRCODE='23514';
            END IF;
        END; $$
    """)

    op.execute(
        "ALTER TABLE nightingale.appointment_histories "
        "DROP CONSTRAINT ck_appointment_histories_action"
    )
    op.execute(f"""
        ALTER TABLE nightingale.appointment_histories
            ADD CONSTRAINT appointment_histories_action_check
            CHECK (action IN ({_OLD_ACTIONS}))
    """)

    op.execute("DROP INDEX nightingale.ix_appointments_account_active_arrival")

    op.execute("""
        ALTER TABLE nightingale.appointment_histories
            DROP CONSTRAINT ck_appointment_histories_status_arrival_matrix,
            DROP CONSTRAINT ck_appointment_histories_arrival_bounds,
            DROP CONSTRAINT ck_appointment_histories_arrival_timestamps,
            DROP CONSTRAINT ck_appointment_histories_checked_out_at_finite,
            DROP CONSTRAINT ck_appointment_histories_consultation_started_at_finite,
            DROP CONSTRAINT ck_appointment_histories_arrived_at_finite,
            DROP CONSTRAINT ck_appointment_histories_arrival_status,
            DROP COLUMN checked_out_at,
            DROP COLUMN consultation_started_at,
            DROP COLUMN arrived_at,
            DROP COLUMN arrival_status
    """)

    op.execute("""
        ALTER TABLE nightingale.appointments
            DROP CONSTRAINT ck_appointments_status_arrival_matrix,
            DROP CONSTRAINT ck_appointments_arrival_bounds,
            DROP CONSTRAINT ck_appointments_arrival_timestamps,
            DROP CONSTRAINT ck_appointments_checked_out_at_finite,
            DROP CONSTRAINT ck_appointments_consultation_started_at_finite,
            DROP CONSTRAINT ck_appointments_arrived_at_finite,
            DROP CONSTRAINT ck_appointments_arrival_status,
            DROP COLUMN checked_out_at,
            DROP COLUMN consultation_started_at,
            DROP COLUMN arrived_at,
            DROP COLUMN arrival_status
    """)
