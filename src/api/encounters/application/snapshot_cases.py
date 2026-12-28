from typing import TYPE_CHECKING
from uuid import UUID

from src.api.encounters.application.addenda_cases import addendum_response
from src.api.encounters.application.diagnoses_cases import diagnosis_response
from src.api.encounters.application.encounters_cases import encounter_response
from src.api.encounters.domain.addenda import ClinicalEncounterAddendumResponse
from src.api.encounters.domain.diagnoses import EncounterDiagnosisResponse
from src.api.encounters.domain.encounters import PatientEncounterResponse
from src.api.encounters.repository.dao import (
    dao_encounter_addenda,
    dao_encounter_diagnoses,
    dao_encounters,
)
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_encounters(
    db: AsyncSession,
    account_id: UUID,
    *,
    include_confidential: bool = True,
) -> list[SyncItem]:
    return [
        SyncItem(
            entity_type="clinical_encounter",
            entity_key=row.id,
            entity_version=row.version,
            state=encounter_response(row),
        )
        for row in await dao_encounters.valid_snapshot(
            db, account_id, include_confidential=include_confidential
        )
    ]


async def snapshot_encounter_diagnoses(
    db: AsyncSession,
    account_id: UUID,
    *,
    include_confidential: bool = True,
) -> list[SyncItem]:
    return [
        SyncItem(
            entity_type="encounter_diagnosis",
            entity_key=row.id,
            entity_version=row.version,
            state=diagnosis_response(row),
        )
        for row in await dao_encounter_diagnoses.valid_snapshot(
            db, account_id, include_confidential=include_confidential
        )
    ]


async def snapshot_encounter_addenda(
    db: AsyncSession,
    account_id: UUID,
    *,
    include_confidential: bool = True,
) -> list[SyncItem]:
    return [
        SyncItem(
            entity_type="clinical_encounter_addendum",
            entity_key=row.id,
            entity_version=row.version,
            state=addendum_response(row),
        )
        for row in await dao_encounter_addenda.valid_snapshot(
            db, account_id, include_confidential=include_confidential
        )
    ]


async def export_patient_encounters(
    db: AsyncSession,
    account_id: UUID,
    patient_id: UUID,
    *,
    include_entered_in_error: bool = False,
) -> tuple[
    list[PatientEncounterResponse],
    list[EncounterDiagnosisResponse],
    list[ClinicalEncounterAddendumResponse],
]:
    base_where: dict[str, object] = {
        "account_id": account_id,
        "patient_id": patient_id,
    }
    if not include_entered_in_error:
        base_where["record_status"] = "valid"

    encounters, _ = await dao_encounters.get_multi(
        db,
        where=base_where,
        ordering=[("occurred_at", False), ("id", False)],
        shows=None,
        include_total=False,
    )
    diagnoses, _ = await dao_encounter_diagnoses.get_multi(
        db,
        where=base_where,
        ordering=[("date_added", False), ("id", False)],
        shows=None,
        include_total=False,
    )
    addenda = await dao_encounter_addenda.for_patient(
        db,
        account_id,
        patient_id,
        include_invalidated_encounters=include_entered_in_error,
    )
    if not include_entered_in_error:
        valid_encounter_ids = {row.id for row in encounters}
        diagnoses = [d for d in diagnoses if d.encounter_id in valid_encounter_ids]
    return (
        [encounter_response(row) for row in encounters],
        [diagnosis_response(row) for row in diagnoses],
        [addendum_response(row) for row in addenda],
    )
