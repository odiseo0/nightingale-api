"""Add performance indexes for search, billing, clinical encounter checks, and inventory.

Revision ID: 20261229_01
Revises: 20261227_03
Create Date: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_01"
down_revision: str | Sequence[str] | None = "20261227_03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES: tuple[tuple[str, str], ...] = (
    # pg_trgm GIN indexes for case-insensitive substring search
    (
        "ix_account_patients_full_name_trgm",
        "ON nightingale.account_patients USING gin (full_name nightingale.gin_trgm_ops)",
    ),
    (
        "ix_account_patients_mrn_trgm",
        "ON nightingale.account_patients USING gin (medical_record_number nightingale.gin_trgm_ops)",
    ),
    (
        "ix_patient_identifiers_doc_num_trgm",
        "ON nightingale.patient_identifiers USING gin (document_number nightingale.gin_trgm_ops)",
    ),
    (
        "ix_contact_people_full_name_trgm",
        "ON nightingale.contact_people USING gin (full_name nightingale.gin_trgm_ops)",
    ),
    (
        "ix_contact_people_doc_num_trgm",
        "ON nightingale.contact_people USING gin (document_number nightingale.gin_trgm_ops)",
    ),
    (
        "ix_inventory_items_name_trgm",
        "ON nightingale.inventory_items USING gin (name nightingale.gin_trgm_ops)",
    ),
    (
        "ix_inventory_items_sku_trgm",
        "ON nightingale.inventory_items USING gin (sku nightingale.gin_trgm_ops)",
    ),
    (
        "ix_inventory_locations_name_trgm",
        "ON nightingale.inventory_locations USING gin (name nightingale.gin_trgm_ops)",
    ),
    (
        "ix_inventory_suppliers_name_trgm",
        "ON nightingale.inventory_suppliers USING gin (name nightingale.gin_trgm_ops)",
    ),
    # Billing & subscription lookup indexes
    (
        "ix_patient_charges_issued",
        "ON nightingale.patient_charges (account_id, status, issued_at, id)",
    ),
    (
        "ix_patient_charges_encounter",
        "ON nightingale.patient_charges (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_patient_charges_appointment",
        "ON nightingale.patient_charges (account_id, appointment_id) WHERE appointment_id IS NOT NULL",
    ),
    (
        "ix_patient_payments_status_created",
        "ON nightingale.patient_payments (account_id, status, created_at)",
    ),
    (
        "ix_patient_payments_annulled",
        "ON nightingale.patient_payments (account_id, status, annulled_at) WHERE annulled_at IS NOT NULL",
    ),
    # Clinical partial (account_id, encounter_id) indexes for missing tables
    (
        "ix_care_plans_encounter",
        "ON nightingale.care_plans (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_specialty_records_encounter",
        "ON nightingale.specialty_records (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_dental_findings_encounter",
        "ON nightingale.dental_findings (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_dental_periodontal_charts_encounter",
        "ON nightingale.dental_periodontal_charts (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_dental_session_notes_encounter",
        "ON nightingale.dental_session_notes (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_dental_lab_orders_encounter",
        "ON nightingale.dental_lab_orders (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_pd_prev_records_encounter",
        "ON nightingale.pediatric_dental_preventive_records (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_clinical_documents_encounter",
        "ON nightingale.clinical_documents (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_pda_encounter",
        "ON nightingale.pediatric_development_assessments (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_ps_encounter",
        "ON nightingale.pediatric_screenings (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    (
        "ix_enc_diag_encounter",
        "ON nightingale.encounter_diagnoses (account_id, encounter_id) WHERE encounter_id IS NOT NULL",
    ),
    # Inventory & patient history indexes
    (
        "ix_inv_batches_expiring",
        "ON nightingale.inventory_batches (account_id, expires_at, id) WHERE qty_remaining > 0",
    ),
    (
        "ix_inv_restock_order_items_order",
        "ON nightingale.inventory_restock_order_items (account_id, order_id, id)",
    ),
    (
        "ix_birth_changes_patient_version",
        "ON nightingale.patient_birth_date_changes (account_id, patient_id, patient_version, id)",
    ),
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA nightingale")
    for name, definition in _INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} {definition}")


def downgrade() -> None:
    for name, _ in reversed(_INDEXES):
        op.execute(f"DROP INDEX IF EXISTS nightingale.{name}")
