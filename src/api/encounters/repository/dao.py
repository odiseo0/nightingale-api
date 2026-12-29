from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.encounters.domain.addenda import EncounterAddendumQuery
from src.api.encounters.domain.diagnoses import EncounterDiagnosisQuery
from src.api.encounters.domain.encounters import EncounterQuery
from src.api.encounters.repository.models import (
    ClinicalEncounter,
    ClinicalEncounterAddendum,
    ClinicalEncounterHistory,
    EncounterDiagnosis,
    EncounterDiagnosisHistory,
)
from src.core.db import DAO
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType


class ClinicalEncounterDAO(DAO[ClinicalEncounter, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: EncounterQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[ClinicalEncounter], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        if query.from_ is not None:
            statement = statement.where(self.model.occurred_at >= query.from_)

        if query.until is not None:
            statement = statement.where(self.model.occurred_at < query.until)

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.occurred_at, self.model.id),
            offset=(query.page - 1) * query.shows,
            limit=query.shows,
        )

    async def valid_snapshot(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> list[ClinicalEncounter]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.record_status == "valid"
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        rows = await db.scalars(statement)

        return list(rows)

    async def latest_valid(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> ClinicalEncounter | EmptyType:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.record_status == "valid",
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        row = await db.scalar(
            statement.order_by(
                self.model.occurred_at.desc(), self.model.id.desc()
            ).limit(1)
        )

        if row is None:
            return Empty

        return row

    async def existing_ids_for_patient(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        encounter_ids: Sequence[UUID],
        *,
        include_confidential: bool = True,
    ) -> set[UUID]:
        if not encounter_ids:
            return set()
        statement = select(self.model.id).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.id.in_(encounter_ids),
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        rows = await db.scalars(statement)
        return set(rows)

    async def linked_non_confidential_child_types(
        self,
        db: AsyncSession,
        account_id: UUID,
        encounter_id: UUID,
    ) -> list[str]:
        """Return active/non-confidential child record types linked to encounter_id (D58/O5)."""
        checks: tuple[tuple[str, str], ...] = (
            (
                "patient_notes",
                "EXISTS(SELECT 1 FROM nightingale.patient_notes WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid' AND is_adolescent_confidential = false)",
            ),
            (
                "pediatric_adolescent_assessments",
                "EXISTS(SELECT 1 FROM nightingale.pediatric_adolescent_assessments WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid' AND is_confidential = false)",
            ),
            (
                "pediatric_physical_exams",
                "EXISTS(SELECT 1 FROM nightingale.pediatric_physical_exams WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "pediatric_development_assessments",
                "EXISTS(SELECT 1 FROM nightingale.pediatric_development_assessments WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "pediatric_screenings",
                "EXISTS(SELECT 1 FROM nightingale.pediatric_screenings WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "patient_measurements",
                "EXISTS(SELECT 1 FROM nightingale.patient_measurements WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "patient_antecedents",
                "EXISTS(SELECT 1 FROM nightingale.patient_antecedents WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "patient_immunizations",
                "EXISTS(SELECT 1 FROM nightingale.patient_immunizations WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "declared_medications",
                "EXISTS(SELECT 1 FROM nightingale.declared_medications WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "clinical_documents",
                "EXISTS(SELECT 1 FROM nightingale.clinical_documents WHERE account_id = :aid AND encounter_id = :eid AND status <> 'voided')",
            ),
            (
                "care_plans",
                "EXISTS(SELECT 1 FROM nightingale.care_plans WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "diagnostic_reports",
                "EXISTS(SELECT 1 FROM nightingale.diagnostic_reports WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "specialty_records",
                "EXISTS(SELECT 1 FROM nightingale.specialty_records WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "dental_findings",
                "EXISTS(SELECT 1 FROM nightingale.dental_findings WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "dental_periodontal_charts",
                "EXISTS(SELECT 1 FROM nightingale.dental_periodontal_charts WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "dental_session_notes",
                "EXISTS(SELECT 1 FROM nightingale.dental_session_notes WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "dental_lab_orders",
                "EXISTS(SELECT 1 FROM nightingale.dental_lab_orders WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "pediatric_dental_preventive_records",
                "EXISTS(SELECT 1 FROM nightingale.pediatric_dental_preventive_records WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "encounter_diagnoses",
                "EXISTS(SELECT 1 FROM nightingale.encounter_diagnoses WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid' AND is_adolescent_confidential = false)",
            ),
            (
                "general_physical_exams",
                "EXISTS(SELECT 1 FROM nightingale.general_physical_exams WHERE account_id = :aid AND encounter_id = :eid AND record_status = 'valid')",
            ),
            (
                "clinical_encounter_addenda",
                "EXISTS(SELECT 1 FROM nightingale.clinical_encounter_addenda WHERE account_id = :aid AND encounter_id = :eid AND is_adolescent_confidential = false)",
            ),
        )
        if not hasattr(db, "execute"):
            found: list[str] = []
            for label, expr in checks:
                if (
                    await db.scalar(
                        text(f"SELECT 1 WHERE {expr}"),
                        {"aid": account_id, "eid": encounter_id},
                    )
                    is not None
                ):
                    found.append(label)
            return found

        select_exprs = ", ".join(f"{expr} AS {label}" for label, expr in checks)
        row = (
            (
                await db.execute(
                    text(f"SELECT {select_exprs}"),
                    {"aid": account_id, "eid": encounter_id},
                )
            )
            .mappings()
            .one()
        )
        return [label for label, _ in checks if row[label]]


class EncounterDiagnosisDAO(DAO[EncounterDiagnosis, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: EncounterDiagnosisQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[EncounterDiagnosis], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        if query.encounter_id is not None:
            statement = statement.where(self.model.encounter_id == query.encounter_id)
        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.date_added, self.model.id),
            offset=(query.page - 1) * query.shows,
            limit=query.shows,
        )

    async def valid_snapshot(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> list[EncounterDiagnosis]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.record_status == "valid"
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        rows = await db.scalars(statement)
        return list(rows)

    async def list_for_encounter(
        self,
        db: AsyncSession,
        account_id: UUID,
        encounter_id: UUID,
    ) -> list[EncounterDiagnosis]:
        statement = (
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.encounter_id == encounter_id,
            )
            .execution_options(populate_existing=True)
        )
        rows = await db.scalars(statement)
        return list(rows)


class ClinicalEncounterAddendumDAO(
    DAO[ClinicalEncounterAddendum, BaseModel, BaseModel]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: EncounterAddendumQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[ClinicalEncounterAddendum], int]:
        statement = (
            select(self.model)
            .join(
                ClinicalEncounter,
                (ClinicalEncounter.account_id == self.model.account_id)
                & (ClinicalEncounter.id == self.model.encounter_id),
            )
            .where(
                self.model.account_id == account_id,
                self.model.patient_id == patient_id,
                ClinicalEncounter.record_status == "valid",
            )
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        if query.encounter_id is not None:
            statement = statement.where(self.model.encounter_id == query.encounter_id)

        return await self.paginate(
            db,
            statement,
            ordered=statement.order_by(self.model.date_added, self.model.id),
            offset=(query.page - 1) * query.shows,
            limit=query.shows,
        )

    async def valid_snapshot(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> list[ClinicalEncounterAddendum]:
        statement = (
            select(self.model)
            .join(
                ClinicalEncounter,
                (ClinicalEncounter.account_id == self.model.account_id)
                & (ClinicalEncounter.id == self.model.encounter_id),
            )
            .where(
                self.model.account_id == account_id,
                ClinicalEncounter.record_status == "valid",
            )
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
        )
        return list(rows)

    async def for_patient(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        *,
        include_invalidated_encounters: bool = False,
    ) -> list[ClinicalEncounterAddendum]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
        )
        if not include_invalidated_encounters:
            statement = statement.join(
                ClinicalEncounter,
                (ClinicalEncounter.account_id == self.model.account_id)
                & (ClinicalEncounter.id == self.model.encounter_id),
            ).where(ClinicalEncounter.record_status == "valid")
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
        )
        return list(rows)

    async def list_for_encounter(
        self,
        db: AsyncSession,
        account_id: UUID,
        encounter_id: UUID,
    ) -> list[ClinicalEncounterAddendum]:
        statement = (
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.encounter_id == encounter_id,
            )
            .order_by(self.model.date_added, self.model.id)
            .execution_options(populate_existing=True)
        )
        rows = await db.scalars(statement)
        return list(rows)


dao_encounters = ClinicalEncounterDAO(ClinicalEncounter)
dao_encounter_histories = DAO(ClinicalEncounterHistory)
dao_encounter_diagnoses = EncounterDiagnosisDAO(EncounterDiagnosis)
dao_encounter_diagnosis_histories = DAO(EncounterDiagnosisHistory)
dao_encounter_addenda = ClinicalEncounterAddendumDAO(ClinicalEncounterAddendum)
