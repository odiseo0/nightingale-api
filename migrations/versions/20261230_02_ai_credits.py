"""Create ai_credits tables (D67): balances, top-up reports/evidences, and immutable micro-USD ledger.

Revision ID: 20261230_02
Revises: 20261230_01
Create Date: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_02"
down_revision: str | Sequence[str] | None = "20261230_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE nightingale.ai_credit_balances (
            account_id uuid PRIMARY KEY
                REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            balance_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_balances_balance_nonneg CHECK (balance_micro_usd >= 0),
            reserved_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_balances_reserved_nonneg CHECK (reserved_micro_usd >= 0),
            total_credited_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_balances_credited_nonneg CHECK (total_credited_micro_usd >= 0),
            total_billed_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_balances_billed_nonneg CHECK (total_billed_micro_usd >= 0),
            version integer NOT NULL DEFAULT 1
                CONSTRAINT ck_ai_credit_balances_version CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_balances_created_finite CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_balances_updated_finite CHECK (isfinite(updated_at) AND updated_at >= created_at),
            CONSTRAINT ck_ai_credit_balances_invariant CHECK (
                total_billed_micro_usd <= total_credited_micro_usd
                AND (balance_micro_usd::numeric + reserved_micro_usd::numeric)
                    = (total_credited_micro_usd::numeric - total_billed_micro_usd::numeric)
            )
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.ai_credit_topup_reports (
            id uuid PRIMARY KEY
                CONSTRAINT ck_ai_credit_topup_reports_uuidv7 CHECK (uuid_extract_version(id) = 7),
            account_id uuid NOT NULL
                REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            status text NOT NULL DEFAULT 'pending'
                CONSTRAINT ck_ai_credit_topup_reports_status CHECK (status IN ('pending', 'approved', 'rejected')),
            credit_usd numeric(12, 2) NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_credit_usd CHECK (credit_usd > 0),
            credit_micro_usd bigint NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_credit_micro CHECK (
                    credit_micro_usd > 0 AND credit_micro_usd = (credit_usd * 1000000)::bigint
                ),
            payment_currency text NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_currency CHECK (payment_currency IN ('USD', 'VES')),
            expected_amount numeric(14, 2) NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_expected_amount CHECK (expected_amount > 0),
            bcv_rate_id uuid NULL
                REFERENCES nightingale.bcv_exchange_rates(id) ON DELETE RESTRICT,
            bcv_rate_ves numeric(18, 6) NULL
                CONSTRAINT ck_ai_credit_topup_reports_bcv_rate CHECK (bcv_rate_ves IS NULL OR bcv_rate_ves > 0),
            bcv_rate_date date NULL
                CONSTRAINT ck_ai_credit_topup_reports_bcv_date CHECK (bcv_rate_date IS NULL OR isfinite(bcv_rate_date)),
            bcv_rate_fetched_at timestamptz NULL
                CONSTRAINT ck_ai_credit_topup_reports_bcv_fetched CHECK (bcv_rate_fetched_at IS NULL OR isfinite(bcv_rate_fetched_at)),
            fx_spread_bps integer NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_topup_reports_spread CHECK (fx_spread_bps >= 0),
            effective_rate_ves numeric(18, 6) NULL
                CONSTRAINT ck_ai_credit_topup_reports_eff_rate CHECK (effective_rate_ves IS NULL OR effective_rate_ves > 0),
            declared_paid_on date NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_paid_on CHECK (isfinite(declared_paid_on)),
            declared_amount numeric(14, 2) NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_decl_amount CHECK (declared_amount > 0),
            declared_method text NOT NULL
                CONSTRAINT ck_ai_credit_topup_reports_method CHECK (btrim(declared_method) <> ''),
            declared_reference_last4 text NULL
                CONSTRAINT ck_ai_credit_topup_reports_ref4 CHECK (declared_reference_last4 IS NULL OR declared_reference_last4 ~ '^[0-9]{4}$'),
            declared_note text NULL
                CONSTRAINT ck_ai_credit_topup_reports_note CHECK (declared_note IS NULL OR btrim(declared_note) <> ''),
            submitted_by uuid NOT NULL
                REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            review_operation_id uuid NULL UNIQUE
                CONSTRAINT ck_ai_credit_topup_reports_rev_op CHECK (
                    review_operation_id IS NULL OR uuid_extract_version(review_operation_id) = 7
                ),
            reviewed_by_operator_id uuid NULL
                REFERENCES nightingale.platform_operators(id) ON DELETE RESTRICT,
            reviewed_at timestamptz NULL
                CONSTRAINT ck_ai_credit_topup_reports_rev_at CHECK (reviewed_at IS NULL OR isfinite(reviewed_at)),
            verified_paid_on date NULL
                CONSTRAINT ck_ai_credit_topup_reports_ver_date CHECK (verified_paid_on IS NULL OR isfinite(verified_paid_on)),
            verified_amount numeric(14, 2) NULL
                CONSTRAINT ck_ai_credit_topup_reports_ver_amt CHECK (verified_amount IS NULL OR verified_amount > 0),
            rejection_reason text NULL
                CONSTRAINT ck_ai_credit_topup_reports_rej_reason CHECK (rejection_reason IS NULL OR btrim(rejection_reason) <> ''),
            version integer NOT NULL DEFAULT 1
                CONSTRAINT ck_ai_credit_topup_reports_version CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_topup_reports_created_finite CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_topup_reports_updated_finite CHECK (isfinite(updated_at) AND updated_at >= created_at),
            CONSTRAINT ck_ai_credit_topup_reports_fx_coherence CHECK (
                (
                    payment_currency = 'USD'
                    AND bcv_rate_id IS NULL
                    AND bcv_rate_ves IS NULL
                    AND bcv_rate_date IS NULL
                    AND bcv_rate_fetched_at IS NULL
                    AND effective_rate_ves IS NULL
                    AND fx_spread_bps = 0
                    AND expected_amount = credit_usd
                )
                OR (
                    payment_currency = 'VES'
                    AND bcv_rate_id IS NOT NULL
                    AND bcv_rate_ves IS NOT NULL
                    AND bcv_rate_date IS NOT NULL
                    AND bcv_rate_fetched_at IS NOT NULL
                    AND effective_rate_ves IS NOT NULL
                )
            ),
            CONSTRAINT ck_ai_credit_topup_reports_review_coherence CHECK (
                (
                    status = 'pending'
                    AND review_operation_id IS NULL
                    AND reviewed_by_operator_id IS NULL
                    AND reviewed_at IS NULL
                    AND verified_paid_on IS NULL
                    AND verified_amount IS NULL
                    AND rejection_reason IS NULL
                )
                OR (
                    status = 'approved'
                    AND review_operation_id IS NOT NULL
                    AND reviewed_by_operator_id IS NOT NULL
                    AND reviewed_at IS NOT NULL
                    AND verified_paid_on IS NOT NULL
                    AND verified_amount IS NOT NULL
                    AND rejection_reason IS NULL
                )
                OR (
                    status = 'rejected'
                    AND review_operation_id IS NOT NULL
                    AND reviewed_by_operator_id IS NOT NULL
                    AND reviewed_at IS NOT NULL
                    AND verified_paid_on IS NULL
                    AND verified_amount IS NULL
                    AND rejection_reason IS NOT NULL
                )
            )
        )
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_topup_reports_account
            ON nightingale.ai_credit_topup_reports (account_id, created_at DESC, id DESC)
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_topup_reports_status
            ON nightingale.ai_credit_topup_reports (status, created_at, id)
    """)

    op.execute("""
        CREATE TABLE nightingale.ai_credit_topup_evidences (
            id uuid PRIMARY KEY
                CONSTRAINT ck_ai_credit_topup_evidences_uuidv7 CHECK (uuid_extract_version(id) = 7),
            report_id uuid NOT NULL UNIQUE
                REFERENCES nightingale.ai_credit_topup_reports(id) ON DELETE RESTRICT,
            storage_key text NOT NULL UNIQUE
                CONSTRAINT ck_ai_credit_topup_evidences_key CHECK (btrim(storage_key) <> ''),
            content_type text NOT NULL
                CONSTRAINT ck_ai_credit_topup_evidences_type CHECK (content_type IN ('image/jpeg', 'image/png', 'application/pdf')),
            size_bytes integer NOT NULL
                CONSTRAINT ck_ai_credit_topup_evidences_size CHECK (size_bytes > 0 AND size_bytes <= 5242880),
            sha256 text NOT NULL
                CONSTRAINT ck_ai_credit_topup_evidences_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            uploaded_by uuid NOT NULL
                REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_topup_evidences_created CHECK (isfinite(created_at))
        )
    """)

    op.execute("""
        CREATE TABLE nightingale.ai_credit_ledger (
            id uuid PRIMARY KEY
                CONSTRAINT ck_ai_credit_ledger_uuidv7 CHECK (uuid_extract_version(id) = 7),
            account_id uuid NOT NULL
                REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            entry_kind text NOT NULL
                CONSTRAINT ck_ai_credit_ledger_kind CHECK (entry_kind IN ('topup', 'usage')),
            status text NOT NULL
                CONSTRAINT ck_ai_credit_ledger_status CHECK (status IN ('pending', 'settled', 'released', 'expired')),
            request_id uuid NULL UNIQUE
                CONSTRAINT ck_ai_credit_ledger_req_uuidv7 CHECK (
                    request_id IS NULL OR uuid_extract_version(request_id) = 7
                ),
            topup_report_id uuid NULL UNIQUE
                REFERENCES nightingale.ai_credit_topup_reports(id) ON DELETE RESTRICT,
            provider_preference text NULL
                CONSTRAINT ck_ai_credit_ledger_provider CHECK (
                    provider_preference IS NULL OR provider_preference IN ('openai', 'google', 'deepseek')
                ),
            task_kind text NULL
                CONSTRAINT ck_ai_credit_ledger_task CHECK (task_kind IS NULL OR task_kind IN ('fast', 'deep')),
            model_slug text NULL
                CONSTRAINT ck_ai_credit_ledger_slug CHECK (model_slug IS NULL OR btrim(model_slug) <> ''),
            openrouter_generation_id text NULL
                CONSTRAINT ck_ai_credit_ledger_gen_id CHECK (openrouter_generation_id IS NULL OR btrim(openrouter_generation_id) <> ''),
            prompt_tokens integer NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_prompt_tok CHECK (prompt_tokens >= 0),
            completion_tokens integer NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_compl_tok CHECK (completion_tokens >= 0),
            reserved_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_reserved CHECK (reserved_micro_usd >= 0),
            provider_cost_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_provider_cost CHECK (provider_cost_micro_usd >= 0),
            markup_bps integer NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_markup CHECK (markup_bps >= 0),
            billed_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_billed CHECK (billed_micro_usd >= 0),
            margin_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_margin_nonneg CHECK (margin_micro_usd >= 0),
            uncollected_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_uncollected CHECK (uncollected_micro_usd >= 0),
            credit_micro_usd bigint NOT NULL DEFAULT 0
                CONSTRAINT ck_ai_credit_ledger_credit CHECK (credit_micro_usd >= 0),
            balance_after_micro_usd bigint NOT NULL
                CONSTRAINT ck_ai_credit_ledger_bal_after CHECK (balance_after_micro_usd >= 0),
            actor_user_id uuid NULL
                REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            operator_id uuid NULL
                REFERENCES nightingale.platform_operators(id) ON DELETE RESTRICT,
            expires_at timestamptz NULL
                CONSTRAINT ck_ai_credit_ledger_expires CHECK (expires_at IS NULL OR isfinite(expires_at)),
            settled_at timestamptz NULL
                CONSTRAINT ck_ai_credit_ledger_settled CHECK (settled_at IS NULL OR isfinite(settled_at)),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_ledger_created CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_ai_credit_ledger_updated CHECK (isfinite(updated_at) AND updated_at >= created_at),
            CONSTRAINT ck_ai_credit_ledger_margin_eq CHECK (
                billed_micro_usd = provider_cost_micro_usd + margin_micro_usd
            ),
            CONSTRAINT ck_ai_credit_ledger_uncollected_bound CHECK (
                uncollected_micro_usd <= billed_micro_usd
            ),
            CONSTRAINT ck_ai_credit_ledger_coherence CHECK (
                (
                    entry_kind = 'topup'
                    AND status = 'settled'
                    AND topup_report_id IS NOT NULL
                    AND operator_id IS NOT NULL
                    AND credit_micro_usd > 0
                    AND request_id IS NULL
                    AND provider_preference IS NULL
                    AND task_kind IS NULL
                    AND model_slug IS NULL
                    AND openrouter_generation_id IS NULL
                    AND prompt_tokens = 0
                    AND completion_tokens = 0
                    AND reserved_micro_usd = 0
                    AND provider_cost_micro_usd = 0
                    AND markup_bps = 0
                    AND billed_micro_usd = 0
                    AND margin_micro_usd = 0
                    AND uncollected_micro_usd = 0
                    AND expires_at IS NULL
                    AND settled_at IS NOT NULL
                )
                OR (
                    entry_kind = 'usage'
                    AND topup_report_id IS NULL
                    AND operator_id IS NULL
                    AND credit_micro_usd = 0
                    AND request_id IS NOT NULL
                    AND actor_user_id IS NOT NULL
                    AND provider_preference IS NOT NULL
                    AND task_kind IS NOT NULL
                    AND model_slug IS NOT NULL
                    AND reserved_micro_usd > 0
                    AND expires_at IS NOT NULL
                    AND (
                        (
                            status = 'pending'
                            AND settled_at IS NULL
                            AND openrouter_generation_id IS NULL
                            AND prompt_tokens = 0
                            AND completion_tokens = 0
                            AND provider_cost_micro_usd = 0
                            AND billed_micro_usd = 0
                            AND margin_micro_usd = 0
                            AND uncollected_micro_usd = 0
                        )
                        OR (
                            status = 'settled'
                            AND settled_at IS NOT NULL
                        )
                        OR (
                            status IN ('released', 'expired')
                            AND settled_at IS NOT NULL
                            AND openrouter_generation_id IS NULL
                            AND prompt_tokens = 0
                            AND completion_tokens = 0
                            AND provider_cost_micro_usd = 0
                            AND billed_micro_usd = 0
                            AND margin_micro_usd = 0
                            AND uncollected_micro_usd = 0
                        )
                    )
                )
            )
        )
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_ledger_account_created
            ON nightingale.ai_credit_ledger (account_id, created_at DESC, id DESC)
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_ledger_pending_expires
            ON nightingale.ai_credit_ledger (account_id, expires_at)
            WHERE status = 'pending'
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_ledger_all_pending_expires
            ON nightingale.ai_credit_ledger (expires_at)
            WHERE status = 'pending'
    """)
    op.execute("""
        CREATE INDEX ix_ai_credit_ledger_settled_usage
            ON nightingale.ai_credit_ledger (provider_preference, task_kind, model_slug)
            WHERE entry_kind = 'usage' AND status = 'settled'
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_ai_credit_ledger_immutability()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'ai_credit_ledger rows cannot be deleted'
                    USING ERRCODE = '22023';
            END IF;
            IF OLD.status = 'expired' THEN
                IF NEW.status <> 'settled' THEN
                    RAISE EXCEPTION 'ai_credit_ledger expired rows may only transition to settled on late recovery'
                        USING ERRCODE = '22023';
                END IF;
            ELSIF OLD.status <> 'pending' THEN
                RAISE EXCEPTION 'ai_credit_ledger finalized rows are immutable'
                    USING ERRCODE = '22023';
            ELSIF NEW.status NOT IN ('settled', 'released', 'expired') THEN
                RAISE EXCEPTION 'ai_credit_ledger pending rows may only transition to settled, released, or expired'
                    USING ERRCODE = '22023';
            END IF;
            IF NEW.updated_at < OLD.updated_at THEN
                RAISE EXCEPTION 'ai_credit_ledger updated_at cannot move backwards'
                    USING ERRCODE = '22023';
            END IF;
            IF (
                NEW.id IS DISTINCT FROM OLD.id
                OR NEW.account_id IS DISTINCT FROM OLD.account_id
                OR NEW.entry_kind IS DISTINCT FROM OLD.entry_kind
                OR NEW.request_id IS DISTINCT FROM OLD.request_id
                OR NEW.topup_report_id IS DISTINCT FROM OLD.topup_report_id
                OR NEW.provider_preference IS DISTINCT FROM OLD.provider_preference
                OR NEW.task_kind IS DISTINCT FROM OLD.task_kind
                OR NEW.model_slug IS DISTINCT FROM OLD.model_slug
                OR NEW.reserved_micro_usd IS DISTINCT FROM OLD.reserved_micro_usd
                OR NEW.markup_bps IS DISTINCT FROM OLD.markup_bps
                OR NEW.actor_user_id IS DISTINCT FROM OLD.actor_user_id
                OR NEW.operator_id IS DISTINCT FROM OLD.operator_id
                OR NEW.expires_at IS DISTINCT FROM OLD.expires_at
                OR NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'ai_credit_ledger reservation metadata is immutable'
                    USING ERRCODE = '22023';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.guard_ai_credit_ledger_immutability() FROM PUBLIC"
    )
    op.execute("""
        CREATE TRIGGER guard_ai_credit_ledger_immutability
            BEFORE UPDATE OR DELETE ON nightingale.ai_credit_ledger
            FOR EACH ROW EXECUTE FUNCTION nightingale.guard_ai_credit_ledger_immutability()
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_ai_credit_topup_reports_immutability()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'ai_credit_topup_reports rows cannot be deleted'
                    USING ERRCODE = '22023';
            END IF;
            IF OLD.status <> 'pending' THEN
                RAISE EXCEPTION 'ai_credit_topup_reports finalized rows are immutable'
                    USING ERRCODE = '22023';
            END IF;
            IF NEW.status NOT IN ('approved', 'rejected') THEN
                RAISE EXCEPTION 'ai_credit_topup_reports pending rows may only transition to approved or rejected'
                    USING ERRCODE = '22023';
            END IF;
            IF (
                NEW.id IS DISTINCT FROM OLD.id
                OR NEW.account_id IS DISTINCT FROM OLD.account_id
                OR NEW.credit_usd IS DISTINCT FROM OLD.credit_usd
                OR NEW.credit_micro_usd IS DISTINCT FROM OLD.credit_micro_usd
                OR NEW.payment_currency IS DISTINCT FROM OLD.payment_currency
                OR NEW.expected_amount IS DISTINCT FROM OLD.expected_amount
                OR NEW.bcv_rate_id IS DISTINCT FROM OLD.bcv_rate_id
                OR NEW.bcv_rate_ves IS DISTINCT FROM OLD.bcv_rate_ves
                OR NEW.bcv_rate_date IS DISTINCT FROM OLD.bcv_rate_date
                OR NEW.bcv_rate_fetched_at IS DISTINCT FROM OLD.bcv_rate_fetched_at
                OR NEW.fx_spread_bps IS DISTINCT FROM OLD.fx_spread_bps
                OR NEW.effective_rate_ves IS DISTINCT FROM OLD.effective_rate_ves
                OR NEW.declared_paid_on IS DISTINCT FROM OLD.declared_paid_on
                OR NEW.declared_amount IS DISTINCT FROM OLD.declared_amount
                OR NEW.declared_method IS DISTINCT FROM OLD.declared_method
                OR NEW.declared_reference_last4 IS DISTINCT FROM OLD.declared_reference_last4
                OR NEW.declared_note IS DISTINCT FROM OLD.declared_note
                OR NEW.submitted_by IS DISTINCT FROM OLD.submitted_by
                OR NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'ai_credit_topup_reports snapshot fields are immutable'
                    USING ERRCODE = '22023';
            END IF;
            IF NEW.updated_at < OLD.updated_at THEN
                RAISE EXCEPTION 'ai_credit_topup_reports updated_at cannot move backwards'
                    USING ERRCODE = '22023';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.guard_ai_credit_topup_reports_immutability() FROM PUBLIC"
    )
    op.execute("""
        CREATE TRIGGER guard_ai_credit_topup_reports_immutability
            BEFORE UPDATE OR DELETE ON nightingale.ai_credit_topup_reports
            FOR EACH ROW EXECUTE FUNCTION nightingale.guard_ai_credit_topup_reports_immutability()
    """)

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.ai_credit_balances TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.ai_credit_topup_reports TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.ai_credit_topup_evidences TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.ai_credit_ledger TO nightingale_runtime"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS guard_ai_credit_topup_reports_immutability ON nightingale.ai_credit_topup_reports"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS nightingale.guard_ai_credit_topup_reports_immutability()"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS guard_ai_credit_ledger_immutability ON nightingale.ai_credit_ledger"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS nightingale.guard_ai_credit_ledger_immutability()"
    )
    op.execute("DROP TABLE IF EXISTS nightingale.ai_credit_ledger")
    op.execute("DROP TABLE IF EXISTS nightingale.ai_credit_topup_evidences")
    op.execute("DROP TABLE IF EXISTS nightingale.ai_credit_topup_reports")
    op.execute("DROP TABLE IF EXISTS nightingale.ai_credit_balances")
