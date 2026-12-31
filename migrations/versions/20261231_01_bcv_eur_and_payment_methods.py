"""Add BCV EUR exchange rate column and platform_payment_methods table.

Revision ID: 20261231_01
Revises: 20261230_02
Create Date: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261231_01"
down_revision: str | Sequence[str] | None = "20261230_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE nightingale.bcv_exchange_rates
            ADD COLUMN rate_ves_per_eur numeric(18, 6) NULL
    """)
    op.execute("""
        ALTER TABLE nightingale.bcv_exchange_rates
            ADD CONSTRAINT ck_bcv_exchange_rates_rate_eur
            CHECK (rate_ves_per_eur IS NULL OR rate_ves_per_eur > 0)
    """)

    op.execute("""
        CREATE TABLE nightingale.platform_payment_methods (
            id uuid PRIMARY KEY
                CONSTRAINT ck_platform_payment_methods_uuidv7 CHECK (uuid_extract_version(id) = 7),
            code text NOT NULL UNIQUE
                CONSTRAINT ck_platform_payment_methods_code CHECK (code IN ('binance_usdt', 'pago_movil', 'bank_transfer')),
            label text NOT NULL
                CONSTRAINT ck_platform_payment_methods_label CHECK (btrim(label) <> ''),
            currency text NOT NULL
                CONSTRAINT ck_platform_payment_methods_currency CHECK (currency IN ('USD', 'VES')),
            display_order integer NOT NULL DEFAULT 1
                CONSTRAINT ck_platform_payment_methods_order CHECK (display_order >= 1),
            is_active boolean NOT NULL DEFAULT true,
            is_test_data boolean NOT NULL DEFAULT true,
            fields jsonb NOT NULL DEFAULT '[]'::jsonb
                CONSTRAINT ck_platform_payment_methods_fields CHECK (jsonb_typeof(fields) = 'array'),
            instructions text NULL
                CONSTRAINT ck_platform_payment_methods_instructions CHECK (instructions IS NULL OR btrim(instructions) <> ''),
            version integer NOT NULL DEFAULT 1
                CONSTRAINT ck_platform_payment_methods_version CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_platform_payment_methods_created_at_finite CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
                CONSTRAINT ck_platform_payment_methods_updated_at_finite CHECK (isfinite(updated_at) AND updated_at >= created_at)
        )
    """)

    op.execute("""
        INSERT INTO nightingale.platform_payment_methods (
            id, code, label, currency, display_order, is_active, is_test_data, fields, instructions
        ) VALUES
        (
            '019c9000-0000-7000-8000-000000000001',
            'binance_usdt',
            'Binance (USDT)',
            'USD',
            1,
            true,
            true,
            '[
                {"key": "pay_id", "label": "Binance Pay ID", "value": "000000000", "copyable": true},
                {"key": "email", "label": "Correo Binance", "value": "pagos-prueba@nightingale.example", "copyable": true},
                {"key": "network", "label": "Red sugerida", "value": "Binance Pay o USDT (TRC-20)", "copyable": false},
                {"key": "holder", "label": "Titular", "value": "Nightingale Salud C.A. (Datos de prueba)", "copyable": false}
            ]'::jsonb,
            'Envía el monto exacto en USDT y adjunta el comprobante del envío.'
        ),
        (
            '019c9000-0000-7000-8000-000000000002',
            'pago_movil',
            'Pago móvil',
            'VES',
            2,
            true,
            true,
            '[
                {"key": "bank", "label": "Banco", "value": "0102 - Banco de Venezuela (Prueba)", "copyable": false},
                {"key": "phone", "label": "Teléfono", "value": "0414-0000000", "copyable": true},
                {"key": "tax_id", "label": "RIF / Cédula", "value": "J-00000000-0", "copyable": true},
                {"key": "holder", "label": "Titular", "value": "Nightingale Salud C.A. (Datos de prueba)", "copyable": false}
            ]'::jsonb,
            'Realiza el Pago móvil en bolívares por el monto indicado e ingresa los últimos 4 dígitos de la referencia.'
        ),
        (
            '019c9000-0000-7000-8000-000000000003',
            'bank_transfer',
            'Transferencia',
            'VES',
            3,
            true,
            true,
            '[
                {"key": "bank", "label": "Banco", "value": "0102 - Banco de Venezuela (Prueba)", "copyable": false},
                {"key": "account_number", "label": "Número de cuenta", "value": "0102-0000-00-0000000000", "copyable": true},
                {"key": "account_type", "label": "Tipo de cuenta", "value": "Corriente", "copyable": false},
                {"key": "tax_id", "label": "RIF / Cédula", "value": "J-00000000-0", "copyable": true},
                {"key": "holder", "label": "Titular", "value": "Nightingale Salud C.A. (Datos de prueba)", "copyable": false}
            ]'::jsonb,
            'Transfiere el monto exacto en bolívares e indica los últimos 4 dígitos de la referencia al reportar el pago.'
        )
        ON CONFLICT (code) DO NOTHING
    """)

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON nightingale.platform_payment_methods TO nightingale_runtime"
    )
    op.execute(
        "GRANT UPDATE (rate_ves_per_eur) ON nightingale.bcv_exchange_rates TO nightingale_runtime"
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_bcv_exchange_rates_eur_backfill()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (
                NEW.id IS DISTINCT FROM OLD.id
                OR NEW.rate_date IS DISTINCT FROM OLD.rate_date
                OR NEW.rate_ves_per_usd IS DISTINCT FROM OLD.rate_ves_per_usd
                OR NEW.source IS DISTINCT FROM OLD.source
                OR NEW.registered_by IS DISTINCT FROM OLD.registered_by
                OR NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'bcv_exchange_rates columns other than rate_ves_per_eur are immutable'
                    USING ERRCODE = '22023';
            END IF;
            IF OLD.rate_ves_per_eur IS NOT NULL AND NEW.rate_ves_per_eur IS DISTINCT FROM OLD.rate_ves_per_eur THEN
                RAISE EXCEPTION 'bcv_exchange_rates.rate_ves_per_eur cannot be overwritten once set'
                    USING ERRCODE = '22023';
            END IF;
            IF NEW.rate_ves_per_eur IS NULL THEN
                RAISE EXCEPTION 'bcv_exchange_rates.rate_ves_per_eur cannot be cleared'
                    USING ERRCODE = '22023';
            END IF;
            RETURN NEW;
        END; $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION nightingale.guard_bcv_exchange_rates_eur_backfill() FROM PUBLIC"
    )
    op.execute("""
        CREATE TRIGGER guard_bcv_exchange_rates_eur_backfill
            BEFORE UPDATE ON nightingale.bcv_exchange_rates
            FOR EACH ROW EXECUTE FUNCTION nightingale.guard_bcv_exchange_rates_eur_backfill()
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS guard_bcv_exchange_rates_eur_backfill ON nightingale.bcv_exchange_rates"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS nightingale.guard_bcv_exchange_rates_eur_backfill()"
    )
    op.execute(
        "REVOKE UPDATE (rate_ves_per_eur) ON nightingale.bcv_exchange_rates FROM nightingale_runtime"
    )
    op.execute("DROP TABLE IF EXISTS nightingale.platform_payment_methods")
    op.execute(
        "ALTER TABLE nightingale.bcv_exchange_rates DROP CONSTRAINT IF EXISTS ck_bcv_exchange_rates_rate_eur"
    )
    op.execute(
        "ALTER TABLE nightingale.bcv_exchange_rates DROP COLUMN IF EXISTS rate_ves_per_eur"
    )
