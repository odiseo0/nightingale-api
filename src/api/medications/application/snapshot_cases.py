from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.domain.accounts import AccountContext
from src.api.medications.application.medication_cases import medication_response
from src.api.medications.domain.medications import DeclaredMedicationResponse
from src.api.medications.repository.dao import dao_declared_medications
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_declared_medications(
    db: AsyncSession, context: AccountContext
) -> list[SyncItem]:
    rows = await dao_declared_medications.valid_snapshot(db, context.account.id)

    return [
        SyncItem(
            entity_type="declared_medication",
            entity_key=row.id,
            entity_version=row.version,
            state=medication_response(row),
        )
        for row in rows
    ]


async def export_patient_medications(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_entered_in_error: bool = False,
) -> list[DeclaredMedicationResponse]:
    where: dict[str, object] = {"account_id": account_id, "patient_id": patient_id}
    if not include_entered_in_error:
        where["record_status"] = "valid"
    rows, _ = await dao_declared_medications.get_multi(
        db, where=where, ordering=[("id", False)], shows=None, include_total=False
    )
    return [medication_response(row) for row in rows]
