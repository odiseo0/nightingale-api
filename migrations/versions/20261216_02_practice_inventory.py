"""Add practice inventory tables, membership permissions, and append-only Kardex guard.

Revision ID: 20261216_02
Revises: 20261216_01
Create Date: 2026-12-16
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261216_02"
down_revision: str | Sequence[str] | None = "20261216_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUIDV7_ID = (
    "substring(id::text from 15 for 1)='7' AND "
    "substring(id::text from 20 for 1) IN ('8','9','a','b')"
)

PREVIOUS_AUDIENCES = (
    "members",
    "owner",
    "clinical_profile",
    "clinical_conditions",
    "clinical_allergies",
    "clinical_encounters",
    "clinical_notes",
    "clinical_measurements",
    "clinical_immunizations",
    "clinical_antecedents",
    "clinical_declared_medications",
    "clinical_care_plans",
    "clinical_diagnostic_reports",
    "clinical_specialty_templates",
    "billing",
    "clinical_documents",
)
AUDIENCES = (*PREVIOUS_AUDIENCES, "inventory")


def upgrade() -> None:
    op.execute("""
        ALTER TABLE nightingale.account_memberships
            ADD COLUMN inventory_read_access text NOT NULL DEFAULT 'none'
                CONSTRAINT ck_acc_mem_inv_read CHECK (inventory_read_access IN ('none','granted')),
            ADD COLUMN inventory_use_access text NOT NULL DEFAULT 'none'
                CONSTRAINT ck_acc_mem_inv_use CHECK (inventory_use_access IN ('none','granted')),
            ADD COLUMN inventory_manage_access text NOT NULL DEFAULT 'none'
                CONSTRAINT ck_acc_mem_inv_manage CHECK (inventory_manage_access IN ('none','granted'))
    """)

    op.execute(f"""
        CREATE TABLE nightingale.inventory_locations (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_loc_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            name text NOT NULL CONSTRAINT ck_inv_loc_name CHECK (btrim(name) <> ''),
            description text CONSTRAINT ck_inv_loc_desc CHECK (description IS NULL OR btrim(description) <> ''),
            status text NOT NULL DEFAULT 'active' CONSTRAINT ck_inv_loc_status CHECK (status IN ('active','inactive')),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_loc_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_loc_upd_fin CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_inv_loc_ver CHECK (version > 0),
            CONSTRAINT uq_inv_locations_account_id UNIQUE (account_id, id)
        )
    """)
    op.execute(
        "CREATE UNIQUE INDEX uq_inv_locations_name "
        "ON nightingale.inventory_locations (account_id, lower(btrim(name)))"
    )

    op.execute(f"""
        CREATE TABLE nightingale.inventory_suppliers (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_sup_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            name text NOT NULL CONSTRAINT ck_inv_sup_name CHECK (btrim(name) <> ''),
            phone_code text,
            phone text CONSTRAINT ck_inv_sup_phone CHECK (phone IS NULL OR btrim(phone) <> ''),
            email text CONSTRAINT ck_inv_sup_email CHECK (email IS NULL OR btrim(email) <> ''),
            notes text CONSTRAINT ck_inv_sup_notes CHECK (notes IS NULL OR btrim(notes) <> ''),
            status text NOT NULL DEFAULT 'active' CONSTRAINT ck_inv_sup_status CHECK (status IN ('active','inactive')),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_sup_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_sup_upd_fin CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_inv_sup_ver CHECK (version > 0),
            CONSTRAINT ck_inv_sup_phone_pair CHECK ((phone_code IS NULL) = (phone IS NULL)),
            CONSTRAINT uq_inv_suppliers_account_id UNIQUE (account_id, id)
        )
    """)
    op.execute(
        "CREATE UNIQUE INDEX uq_inv_suppliers_name "
        "ON nightingale.inventory_suppliers (account_id, lower(btrim(name)))"
    )

    op.execute(f"""
        CREATE TABLE nightingale.inventory_items (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_item_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            name text NOT NULL CONSTRAINT ck_inv_item_name CHECK (btrim(name) <> ''),
            sku text CONSTRAINT ck_inv_item_sku CHECK (sku IS NULL OR btrim(sku) <> ''),
            template_item_code text CONSTRAINT ck_inv_item_tpl CHECK (template_item_code IS NULL OR btrim(template_item_code) <> ''),
            item_kind text NOT NULL CONSTRAINT ck_inv_item_kind CHECK (item_kind IN ('consumable','expirable_consumable','reusable_instrument')),
            category text NOT NULL CONSTRAINT ck_inv_item_cat CHECK (category IN ('ppe_biosafety','wound_care_injection','reusable_instruments','diagnostic_equipment','specialty_supplies','emergency_kit','waste_and_office')),
            counting_unit text NOT NULL CONSTRAINT ck_inv_item_unit CHECK (counting_unit IN ('unit','box','pack','bottle','roll','set','kit','tray')),
            pack_size_note text CONSTRAINT ck_inv_item_pack CHECK (pack_size_note IS NULL OR btrim(pack_size_note) <> ''),
            location_id uuid,
            preferred_supplier_id uuid,
            current_qty integer NOT NULL DEFAULT 0 CONSTRAINT ck_inv_item_qty CHECK (current_qty >= 0),
            min_stock integer NOT NULL DEFAULT 0 CONSTRAINT ck_inv_item_min CHECK (min_stock >= 0),
            par_level integer NOT NULL DEFAULT 0 CONSTRAINT ck_inv_item_par CHECK (par_level >= min_stock),
            instrument_status text,
            maintenance_notes text,
            next_maintenance_date date CONSTRAINT ck_inv_item_maint_fin CHECK (next_maintenance_date IS NULL OR isfinite(next_maintenance_date)),
            last_unit_cost numeric(12, 2),
            cost_currency text,
            notes text CONSTRAINT ck_inv_item_notes CHECK (notes IS NULL OR btrim(notes) <> ''),
            status text NOT NULL DEFAULT 'active' CONSTRAINT ck_inv_item_status CHECK (status IN ('active','inactive')),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_item_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_item_upd_fin CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_inv_item_ver CHECK (version > 0),
            CONSTRAINT ck_inv_item_inst_status CHECK (
                (item_kind = 'reusable_instrument' AND instrument_status IN ('operational','in_sterilization','maintenance','damaged','retired')) OR
                (item_kind <> 'reusable_instrument' AND instrument_status IS NULL)
            ),
            CONSTRAINT ck_inv_item_maint_kind CHECK (
                (maintenance_notes IS NULL OR (item_kind = 'reusable_instrument' AND btrim(maintenance_notes) <> '')) AND
                (next_maintenance_date IS NULL OR item_kind = 'reusable_instrument')
            ),
            CONSTRAINT ck_inv_item_cost CHECK (
                (last_unit_cost IS NULL AND cost_currency IS NULL) OR
                (last_unit_cost IS NOT NULL AND last_unit_cost >= 0 AND cost_currency IN ('USD','VES'))
            ),
            CONSTRAINT uq_inv_items_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_inv_items_location FOREIGN KEY (account_id, location_id)
                REFERENCES nightingale.inventory_locations(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_items_supplier FOREIGN KEY (account_id, preferred_supplier_id)
                REFERENCES nightingale.inventory_suppliers(account_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE UNIQUE INDEX uq_inv_items_template_code "
        "ON nightingale.inventory_items (account_id, template_item_code) "
        "WHERE template_item_code IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX ix_inv_items_alerts "
        "ON nightingale.inventory_items (account_id, status, current_qty, min_stock)"
    )
    op.execute(
        "CREATE INDEX ix_inv_items_location "
        "ON nightingale.inventory_items (account_id, location_id, status)"
    )

    op.execute(f"""
        CREATE TABLE nightingale.inventory_batches (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_bat_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL,
            item_id uuid NOT NULL,
            batch_code text NOT NULL CONSTRAINT ck_inv_bat_code CHECK (btrim(batch_code) <> ''),
            expires_at date NOT NULL CONSTRAINT ck_inv_bat_exp_fin CHECK (isfinite(expires_at)),
            qty_remaining integer NOT NULL DEFAULT 0 CONSTRAINT ck_inv_bat_qty CHECK (qty_remaining >= 0),
            status text NOT NULL DEFAULT 'active' CONSTRAINT ck_inv_bat_status CHECK (
                (status = 'depleted' AND qty_remaining = 0) OR
                (status = 'active' AND qty_remaining > 0) OR
                (status = 'quarantined')
            ),
            quarantine_reason text CONSTRAINT ck_inv_bat_qreason CHECK (quarantine_reason IS NULL OR btrim(quarantine_reason) <> ''),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_bat_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_bat_upd_fin CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_inv_bat_ver CHECK (version > 0),
            CONSTRAINT uq_inv_batches_account_id UNIQUE (account_id, id),
            CONSTRAINT uq_inv_batches_code_exp UNIQUE (account_id, item_id, batch_code, expires_at),
            CONSTRAINT fk_inv_batches_item FOREIGN KEY (account_id, item_id)
                REFERENCES nightingale.inventory_items(account_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE INDEX ix_inv_batches_fefo "
        "ON nightingale.inventory_batches (account_id, item_id, status, expires_at, id)"
    )

    op.execute(f"""
        CREATE TABLE nightingale.inventory_restock_orders (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_ord_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL REFERENCES nightingale.accounts(id) ON DELETE RESTRICT,
            supplier_id uuid,
            status text NOT NULL DEFAULT 'draft' CONSTRAINT ck_inv_ord_status CHECK (status IN ('draft','sent','received','cancelled')),
            notes text CONSTRAINT ck_inv_ord_notes CHECK (notes IS NULL OR btrim(notes) <> ''),
            ordered_at timestamptz CONSTRAINT ck_inv_ord_sent_fin CHECK (ordered_at IS NULL OR isfinite(ordered_at)),
            received_at timestamptz CONSTRAINT ck_inv_ord_recv_fin CHECK (received_at IS NULL OR isfinite(received_at)),
            created_by_user_id uuid NOT NULL REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_ord_cre_fin CHECK (isfinite(created_at)),
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_ord_upd_fin CHECK (isfinite(updated_at) AND updated_at >= created_at),
            version integer NOT NULL DEFAULT 1 CONSTRAINT ck_inv_ord_ver CHECK (version > 0),
            CONSTRAINT ck_inv_ord_dates CHECK (
                (status = 'draft' AND ordered_at IS NULL AND received_at IS NULL) OR
                (status = 'sent' AND ordered_at IS NOT NULL AND received_at IS NULL) OR
                (status = 'received' AND received_at IS NOT NULL) OR
                (status = 'cancelled')
            ),
            CONSTRAINT uq_inv_orders_account_id UNIQUE (account_id, id),
            CONSTRAINT fk_inv_orders_supplier FOREIGN KEY (account_id, supplier_id)
                REFERENCES nightingale.inventory_suppliers(account_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE INDEX ix_inv_orders_status "
        "ON nightingale.inventory_restock_orders (account_id, status, created_at DESC, id)"
    )

    op.execute(f"""
        CREATE TABLE nightingale.inventory_restock_order_items (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_oi_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL,
            order_id uuid NOT NULL,
            item_id uuid NOT NULL,
            requested_qty integer NOT NULL CONSTRAINT ck_inv_oi_req CHECK (requested_qty > 0),
            received_qty integer NOT NULL DEFAULT 0 CONSTRAINT ck_inv_oi_rec CHECK (received_qty >= 0),
            unit_cost numeric(12, 2),
            cost_currency text,
            batch_code text CONSTRAINT ck_inv_oi_bat CHECK (batch_code IS NULL OR btrim(batch_code) <> ''),
            expires_at date CONSTRAINT ck_inv_oi_exp_fin CHECK (expires_at IS NULL OR isfinite(expires_at)),
            CONSTRAINT ck_inv_oi_cost CHECK (
                (unit_cost IS NULL AND cost_currency IS NULL) OR
                (unit_cost IS NOT NULL AND unit_cost >= 0 AND cost_currency IN ('USD','VES'))
            ),
            CONSTRAINT uq_inv_order_items_line UNIQUE (order_id, item_id),
            CONSTRAINT fk_inv_oi_order FOREIGN KEY (account_id, order_id)
                REFERENCES nightingale.inventory_restock_orders(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_oi_item FOREIGN KEY (account_id, item_id)
                REFERENCES nightingale.inventory_items(account_id, id) ON DELETE RESTRICT
        )
    """)

    op.execute(f"""
        CREATE TABLE nightingale.inventory_movements (
            id uuid PRIMARY KEY CONSTRAINT ck_inv_mov_uuidv7 CHECK ({_UUIDV7_ID}),
            account_id uuid NOT NULL,
            item_id uuid NOT NULL,
            batch_id uuid,
            restock_order_id uuid,
            movement_kind text NOT NULL CONSTRAINT ck_inv_mov_kind CHECK (
                movement_kind IN (
                    'purchase_in','usage_out','cycle_count_adjustment',
                    'waste_expired','waste_damaged','return_in','instrument_status_change'
                )
            ),
            qty_delta integer NOT NULL,
            qty_before integer NOT NULL CONSTRAINT ck_inv_mov_before CHECK (qty_before >= 0),
            qty_after integer NOT NULL CONSTRAINT ck_inv_mov_after CHECK (qty_after >= 0 AND qty_after = qty_before + qty_delta),
            unit_cost numeric(12, 2),
            cost_currency text,
            reason text CONSTRAINT ck_inv_mov_reason CHECK (reason IS NULL OR btrim(reason) <> ''),
            actor_user_id uuid NOT NULL REFERENCES nightingale.app_users(id) ON DELETE RESTRICT,
            operation_id uuid CONSTRAINT ck_inv_mov_op_v7 CHECK (
                operation_id IS NULL OR (
                    substring(operation_id::text from 15 for 1)='7' AND
                    substring(operation_id::text from 20 for 1) IN ('8','9','a','b')
                )
            ),
            occurred_at timestamptz NOT NULL CONSTRAINT ck_inv_mov_occ_fin CHECK (isfinite(occurred_at)),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP CONSTRAINT ck_inv_mov_cre_fin CHECK (isfinite(created_at)),
            CONSTRAINT ck_inv_mov_delta CHECK (
                (movement_kind = 'instrument_status_change' AND qty_delta = 0) OR
                (movement_kind <> 'instrument_status_change' AND qty_delta <> 0)
            ),
            CONSTRAINT ck_inv_mov_cost CHECK (
                (unit_cost IS NULL AND cost_currency IS NULL) OR
                (unit_cost IS NOT NULL AND unit_cost >= 0 AND cost_currency IN ('USD','VES'))
            ),
            CONSTRAINT fk_inv_mov_item FOREIGN KEY (account_id, item_id)
                REFERENCES nightingale.inventory_items(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_mov_batch FOREIGN KEY (account_id, batch_id)
                REFERENCES nightingale.inventory_batches(account_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_inv_mov_order FOREIGN KEY (account_id, restock_order_id)
                REFERENCES nightingale.inventory_restock_orders(account_id, id) ON DELETE RESTRICT
        )
    """)
    op.execute(
        "CREATE INDEX ix_inv_movements_item "
        "ON nightingale.inventory_movements (account_id, item_id, occurred_at DESC, id)"
    )

    op.execute("""
        CREATE OR REPLACE FUNCTION nightingale.guard_inventory_movement()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Inventory Kardex movements are append-only'
                USING ERRCODE = '23514';
        END;
        $$
    """)
    op.execute(
        "CREATE TRIGGER guard_inventory_movement "
        "BEFORE UPDATE OR DELETE ON nightingale.inventory_movements "
        "FOR EACH ROW EXECUTE FUNCTION nightingale.guard_inventory_movement()"
    )

    for table in (
        "inventory_locations",
        "inventory_suppliers",
        "inventory_items",
        "inventory_batches",
        "inventory_restock_orders",
    ):
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE ON nightingale.{table} TO nightingale_runtime"
        )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON nightingale.inventory_restock_order_items TO nightingale_runtime"
    )
    op.execute(
        "GRANT SELECT, INSERT ON nightingale.inventory_movements TO nightingale_runtime"
    )

    op.execute(
        "ALTER TABLE nightingale.change_log DROP CONSTRAINT change_log_audience_check"
    )
    audiences = ",".join(f"'{item}'" for item in AUDIENCES)
    op.execute(
        f"ALTER TABLE nightingale.change_log ADD CONSTRAINT change_log_audience_check CHECK (audience IN ({audiences}))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE nightingale.change_log DROP CONSTRAINT change_log_audience_check"
    )
    previous_audiences = ",".join(f"'{item}'" for item in PREVIOUS_AUDIENCES)
    op.execute(
        f"ALTER TABLE nightingale.change_log ADD CONSTRAINT change_log_audience_check CHECK (audience IN ({previous_audiences}))"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS guard_inventory_movement ON nightingale.inventory_movements"
    )
    op.execute("DROP FUNCTION IF EXISTS nightingale.guard_inventory_movement()")
    for table in (
        "inventory_movements",
        "inventory_restock_order_items",
        "inventory_restock_orders",
        "inventory_batches",
        "inventory_items",
        "inventory_suppliers",
        "inventory_locations",
    ):
        op.execute(f"DROP TABLE IF EXISTS nightingale.{table} CASCADE")
    op.execute("""
        ALTER TABLE nightingale.account_memberships
            DROP COLUMN IF EXISTS inventory_manage_access,
            DROP COLUMN IF EXISTS inventory_use_access,
            DROP COLUMN IF EXISTS inventory_read_access
    """)
