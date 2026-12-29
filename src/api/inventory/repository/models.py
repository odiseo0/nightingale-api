from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
)
from sqlalchemy import Date as SqlDate
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db.model import Base, CreatedDate, Date

_UUIDV7 = (
    "substring(id::text from 15 for 1)='7' AND "
    "substring(id::text from 20 for 1) IN ('8','9','a','b')"
)


class InventoryLocation(Date, Base):
    __tablename__: str = "inventory_locations"
    __table_args__ = (
        CheckConstraint(_UUIDV7, name="ck_inv_loc_uuidv7"),
        CheckConstraint("btrim(name)<>''", name="ck_inv_loc_name"),
        CheckConstraint(
            "description IS NULL OR btrim(description)<>''", name="ck_inv_loc_desc"
        ),
        CheckConstraint("status IN ('active','inactive')", name="ck_inv_loc_status"),
        CheckConstraint("version > 0", name="ck_inv_loc_ver"),
        Index("uq_inv_locations_account_id", "account_id", "id", unique=True),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(Integer, server_default="1")


class InventorySupplier(Date, Base):
    __tablename__: str = "inventory_suppliers"
    __table_args__ = (
        CheckConstraint(_UUIDV7, name="ck_inv_sup_uuidv7"),
        CheckConstraint("btrim(name)<>''", name="ck_inv_sup_name"),
        CheckConstraint(
            "(phone_code IS NULL) = (phone IS NULL)", name="ck_inv_sup_phone_pair"
        ),
        CheckConstraint("phone IS NULL OR btrim(phone)<>''", name="ck_inv_sup_phone"),
        CheckConstraint("email IS NULL OR btrim(email)<>''", name="ck_inv_sup_email"),
        CheckConstraint("notes IS NULL OR btrim(notes)<>''", name="ck_inv_sup_notes"),
        CheckConstraint("status IN ('active','inactive')", name="ck_inv_sup_status"),
        CheckConstraint("version > 0", name="ck_inv_sup_ver"),
        Index("uq_inv_suppliers_account_id", "account_id", "id", unique=True),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(Text)
    phone_code: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(Integer, server_default="1")


class InventoryItem(Date, Base):
    __tablename__: str = "inventory_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "location_id"],
            [
                "nightingale.inventory_locations.account_id",
                "nightingale.inventory_locations.id",
            ],
            name="fk_inv_item_location",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "preferred_supplier_id"],
            [
                "nightingale.inventory_suppliers.account_id",
                "nightingale.inventory_suppliers.id",
            ],
            name="fk_inv_item_supplier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_UUIDV7, name="ck_inv_item_uuidv7"),
        CheckConstraint("btrim(name)<>''", name="ck_inv_item_name"),
        CheckConstraint("sku IS NULL OR btrim(sku)<>''", name="ck_inv_item_sku"),
        CheckConstraint(
            "item_kind IN ('consumable','expirable_consumable','reusable_instrument')",
            name="ck_inv_item_kind",
        ),
        CheckConstraint(
            "category IN ('ppe_biosafety','wound_care_injection','reusable_instruments',"
            "'diagnostic_equipment','specialty_supplies','emergency_kit','waste_and_office')",
            name="ck_inv_item_cat",
        ),
        CheckConstraint(
            "counting_unit IN ('unit','box','pack','bottle','roll','set','kit','tray')",
            name="ck_inv_item_unit",
        ),
        CheckConstraint("current_qty >= 0", name="ck_inv_item_qty"),
        CheckConstraint("min_stock >= 0", name="ck_inv_item_min"),
        CheckConstraint("par_level >= min_stock", name="ck_inv_item_par"),
        CheckConstraint(
            "(item_kind='reusable_instrument' AND instrument_status IN "
            "('operational','in_sterilization','maintenance','damaged','retired')) OR "
            "(item_kind<>'reusable_instrument' AND instrument_status IS NULL)",
            name="ck_inv_item_inst_status",
        ),
        CheckConstraint(
            "(last_unit_cost IS NULL AND cost_currency IS NULL) OR "
            "(last_unit_cost IS NOT NULL AND last_unit_cost >= 0 AND cost_currency IN ('USD','VES'))",
            name="ck_inv_item_cost",
        ),
        CheckConstraint("status IN ('active','inactive')", name="ck_inv_item_status"),
        CheckConstraint("version > 0", name="ck_inv_item_ver"),
        Index("uq_inv_items_account_id", "account_id", "id", unique=True),
        Index(
            "ix_inv_items_alerts", "account_id", "status", "current_qty", "min_stock"
        ),
        Index("ix_inv_items_location", "account_id", "location_id", "status"),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    name: Mapped[str] = mapped_column(Text)
    sku: Mapped[str | None] = mapped_column(Text)
    template_item_code: Mapped[str | None] = mapped_column(Text)
    item_kind: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    counting_unit: Mapped[str] = mapped_column(Text)
    pack_size_note: Mapped[str | None] = mapped_column(Text)
    location_id: Mapped[UUID | None] = mapped_column()
    preferred_supplier_id: Mapped[UUID | None] = mapped_column()
    current_qty: Mapped[int] = mapped_column(Integer, server_default="0")
    min_stock: Mapped[int] = mapped_column(Integer, server_default="0")
    par_level: Mapped[int] = mapped_column(Integer, server_default="0")
    instrument_status: Mapped[str | None] = mapped_column(Text)
    maintenance_notes: Mapped[str | None] = mapped_column(Text)
    next_maintenance_date: Mapped[date | None] = mapped_column(SqlDate)
    last_unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_currency: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    version: Mapped[int] = mapped_column(Integer, server_default="1")


class InventoryBatch(Date, Base):
    __tablename__: str = "inventory_batches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "item_id"],
            [
                "nightingale.inventory_items.account_id",
                "nightingale.inventory_items.id",
            ],
            name="fk_inv_bat_item",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_UUIDV7, name="ck_inv_bat_uuidv7"),
        CheckConstraint("btrim(batch_code)<>''", name="ck_inv_bat_code"),
        CheckConstraint("isfinite(expires_at)", name="ck_inv_bat_exp_fin"),
        CheckConstraint("qty_remaining >= 0", name="ck_inv_bat_qty"),
        CheckConstraint(
            "(status='depleted' AND qty_remaining=0) OR "
            "(status='active' AND qty_remaining>0) OR "
            "(status='quarantined')",
            name="ck_inv_bat_status",
        ),
        CheckConstraint(
            "quarantine_reason IS NULL OR btrim(quarantine_reason)<>''",
            name="ck_inv_bat_qreason",
        ),
        CheckConstraint("version > 0", name="ck_inv_bat_ver"),
        Index("uq_inv_batches_account_id", "account_id", "id", unique=True),
        Index(
            "uq_inv_batches_code_exp",
            "account_id",
            "item_id",
            "batch_code",
            "expires_at",
            unique=True,
        ),
        Index(
            "ix_inv_batches_fefo",
            "account_id",
            "item_id",
            "status",
            "expires_at",
            "id",
        ),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    item_id: Mapped[UUID] = mapped_column()
    batch_code: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[date] = mapped_column(SqlDate)
    qty_remaining: Mapped[int] = mapped_column(Integer, server_default="0")
    status: Mapped[str] = mapped_column(Text, server_default="active")
    quarantine_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default="1")


class InventoryRestockOrder(Date, Base):
    __tablename__: str = "inventory_restock_orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "supplier_id"],
            [
                "nightingale.inventory_suppliers.account_id",
                "nightingale.inventory_suppliers.id",
            ],
            name="fk_inv_ord_supplier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_UUIDV7, name="ck_inv_ord_uuidv7"),
        CheckConstraint(
            "status IN ('draft','sent','received','cancelled')",
            name="ck_inv_ord_status",
        ),
        CheckConstraint("version > 0", name="ck_inv_ord_ver"),
        Index("uq_inv_orders_account_id", "account_id", "id", unique=True),
        Index("ix_inv_orders_status", "account_id", "status", "created_at", "id"),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    supplier_id: Mapped[UUID | None] = mapped_column()
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    ordered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[UUID] = mapped_column()
    version: Mapped[int] = mapped_column(Integer, server_default="1")


class InventoryRestockOrderItem(Base):
    __tablename__: str = "inventory_restock_order_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "order_id"],
            [
                "nightingale.inventory_restock_orders.account_id",
                "nightingale.inventory_restock_orders.id",
            ],
            name="fk_inv_oi_order",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "item_id"],
            [
                "nightingale.inventory_items.account_id",
                "nightingale.inventory_items.id",
            ],
            name="fk_inv_oi_item",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_UUIDV7, name="ck_inv_oi_uuidv7"),
        CheckConstraint("requested_qty > 0", name="ck_inv_oi_req"),
        CheckConstraint("received_qty >= 0", name="ck_inv_oi_rec"),
        CheckConstraint(
            "(unit_cost IS NULL AND cost_currency IS NULL) OR "
            "(unit_cost IS NOT NULL AND unit_cost >= 0 AND cost_currency IN ('USD','VES'))",
            name="ck_inv_oi_cost",
        ),
        Index("uq_inv_order_items_line", "order_id", "item_id", unique=True),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    order_id: Mapped[UUID] = mapped_column()
    item_id: Mapped[UUID] = mapped_column()
    requested_qty: Mapped[int] = mapped_column(Integer)
    received_qty: Mapped[int] = mapped_column(Integer, server_default="0")
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_currency: Mapped[str | None] = mapped_column(Text)
    batch_code: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[date | None] = mapped_column(SqlDate)


class InventoryMovement(CreatedDate, Base):
    """Append-only Kardex ledger (no UPDATE or DELETE allowed)."""

    __tablename__: str = "inventory_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "item_id"],
            [
                "nightingale.inventory_items.account_id",
                "nightingale.inventory_items.id",
            ],
            name="fk_inv_mov_item",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "batch_id"],
            [
                "nightingale.inventory_batches.account_id",
                "nightingale.inventory_batches.id",
            ],
            name="fk_inv_mov_batch",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "restock_order_id"],
            [
                "nightingale.inventory_restock_orders.account_id",
                "nightingale.inventory_restock_orders.id",
            ],
            name="fk_inv_mov_order",
            ondelete="RESTRICT",
        ),
        CheckConstraint(_UUIDV7, name="ck_inv_mov_uuidv7"),
        CheckConstraint(
            "movement_kind IN ('purchase_in','usage_out','cycle_count_adjustment',"
            "'waste_expired','waste_damaged','return_in','instrument_status_change')",
            name="ck_inv_mov_kind",
        ),
        CheckConstraint("qty_before >= 0", name="ck_inv_mov_before"),
        CheckConstraint(
            "qty_after >= 0 AND qty_after = qty_before + qty_delta",
            name="ck_inv_mov_after",
        ),
        CheckConstraint(
            "(movement_kind='instrument_status_change' AND qty_delta=0) OR "
            "(movement_kind<>'instrument_status_change' AND qty_delta<>0)",
            name="ck_inv_mov_delta",
        ),
        CheckConstraint("isfinite(occurred_at)", name="ck_inv_mov_occ_fin"),
        Index(
            "ix_inv_movements_item",
            "account_id",
            "item_id",
            "occurred_at",
            "id",
        ),
        {"schema": "nightingale"},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column()
    item_id: Mapped[UUID] = mapped_column()
    batch_id: Mapped[UUID | None] = mapped_column()
    restock_order_id: Mapped[UUID | None] = mapped_column()
    movement_kind: Mapped[str] = mapped_column(Text)
    qty_delta: Mapped[int] = mapped_column(Integer)
    qty_before: Mapped[int] = mapped_column(Integer)
    qty_after: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_currency: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[UUID] = mapped_column()
    operation_id: Mapped[UUID | None] = mapped_column()
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
