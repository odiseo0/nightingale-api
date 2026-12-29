"""Allow nullable invitee_user_id and hashed redeem tokens for invitation codes.

Revision ID: 20261229_02
Revises: 20261229_01
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_02"
down_revision: str | Sequence[str] | None = "20261229_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE nightingale.account_invitations ALTER COLUMN invitee_user_id DROP NOT NULL"
    )
    op.execute(
        "ALTER TABLE nightingale.account_invitations ADD COLUMN redeem_token_hash bytea"
    )
    op.execute("""
        ALTER TABLE nightingale.account_invitations
            ADD CONSTRAINT ck_account_invitations_target_or_token
                CHECK (
                    status = 'accepted'
                    OR ((invitee_user_id IS NOT NULL) <> (redeem_token_hash IS NOT NULL))
                ),
            ADD CONSTRAINT ck_account_invitations_accepted_invitee
                CHECK (status <> 'accepted' OR invitee_user_id IS NOT NULL),
            ADD CONSTRAINT ck_account_invitations_redeem_token_hash_len
                CHECK (redeem_token_hash IS NULL OR octet_length(redeem_token_hash) = 32)
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_account_invitations_redeem_token_hash
            ON nightingale.account_invitations(redeem_token_hash)
            WHERE redeem_token_hash IS NOT NULL
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_invitation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.id,NEW.account_id,NEW.created_by_user_id,NEW.created_at,NEW.expires_at,NEW.redeem_token_hash)
                IS DISTINCT FROM (OLD.id,OLD.account_id,OLD.created_by_user_id,OLD.created_at,OLD.expires_at,OLD.redeem_token_hash)
                OR (
                    NEW.invitee_user_id IS DISTINCT FROM OLD.invitee_user_id
                    AND NOT (
                        OLD.invitee_user_id IS NULL
                        AND NEW.invitee_user_id IS NOT NULL
                        AND NEW.status = 'accepted'
                        AND OLD.redeem_token_hash IS NOT NULL
                    )
                )
                OR OLD.status<>'pending' OR NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at THEN
                RAISE EXCEPTION 'Invitation identity and terminal state are immutable' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM nightingale.account_invitations
                WHERE invitee_user_id IS NULL OR redeem_token_hash IS NOT NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade 20261229_02: code-based invitations exist and would fail NOT NULL or lose provenance'
                    USING ERRCODE = '23514';
            END IF;
        END; $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_invitation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.id,NEW.account_id,NEW.invitee_user_id,NEW.created_by_user_id,NEW.created_at,NEW.expires_at)
                IS DISTINCT FROM (OLD.id,OLD.account_id,OLD.invitee_user_id,OLD.created_by_user_id,OLD.created_at,OLD.expires_at)
                OR OLD.status<>'pending' OR NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at THEN
                RAISE EXCEPTION 'Invitation identity and terminal state are immutable' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute("DROP INDEX nightingale.uq_account_invitations_redeem_token_hash")
    op.execute("""
        ALTER TABLE nightingale.account_invitations
            DROP CONSTRAINT ck_account_invitations_redeem_token_hash_len,
            DROP CONSTRAINT ck_account_invitations_accepted_invitee,
            DROP CONSTRAINT ck_account_invitations_target_or_token
    """)
    op.execute(
        "ALTER TABLE nightingale.account_invitations DROP COLUMN redeem_token_hash"
    )
    op.execute(
        "ALTER TABLE nightingale.account_invitations ALTER COLUMN invitee_user_id SET NOT NULL"
    )
