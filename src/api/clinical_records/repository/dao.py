from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.clinical_records.domain.allergies import (
    AllergyQuery,
    PatientAllergyIntoleranceResponse,
)
from src.api.clinical_records.domain.antecedents import (
    AntecedentQuery,
    PatientAntecedentResponse,
)
from src.api.clinical_records.domain.conditions import (
    ConditionQuery,
    PatientConditionResponse,
)
from src.api.clinical_records.domain.general_exam import (
    GeneralPhysicalExamQuery,
    GeneralPhysicalExamResponse,
)
from src.api.clinical_records.domain.history import ClinicalHistoryQuery
from src.api.clinical_records.domain.immunizations import (
    ImmunizationQuery,
    PatientImmunizationResponse,
)
from src.api.clinical_records.domain.measurements import (
    MeasurementQuery,
    PatientMeasurementResponse,
)
from src.api.clinical_records.domain.notes import NoteQuery, PatientNoteResponse
from src.api.encounters.domain.encounters import PatientEncounterResponse
from src.core.db import DAO
from src.core.schema import BaseModel
from src.core.utils.utils import Empty, EmptyType

from .allergies import PatientAllergyIntolerance, PatientAllergyIntoleranceHistory
from .conditions import (
    PatientClinicalSectionReview,
    PatientClinicalSectionReviewHistory,
    PatientCondition,
    PatientConditionHistory,
)
from .models import (
    GeneralPhysicalExam,
    GeneralPhysicalExamHistory,
    PatientAntecedent,
    PatientAntecedentHistory,
    PatientClinicalProfile,
    PatientClinicalProfileHistory,
    PatientClinicalTimeline,
    PatientImmunization,
    PatientImmunizationHistory,
    PatientMeasurement,
    PatientMeasurementHistory,
    PatientNote,
    PatientNoteHistory,
)


class ClinicalEntryDAO[Entry: PatientCondition | PatientAllergyIntolerance](
    DAO[Entry, BaseModel, BaseModel]
):
    async def revise(
        self, db: AsyncSession, row: Entry, changes: dict[str, object], now: datetime
    ) -> Entry:
        for name, value in changes.items():
            setattr(row, name, value)

        row.version += 1
        row.date_updated = now
        await self.flush(db)

        return row

    async def has_pertinent(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID
    ) -> bool:
        return await db.scalar(
            select(
                select(self.model.id)
                .where(
                    self.model.account_id == account_id,
                    self.model.patient_id == patient_id,
                    self.model.verification_status.not_in(
                        ("refuted", "entered-in-error")
                    ),
                )
                .exists()
            )
        )


class PatientConditionDAO(ClinicalEntryDAO[PatientCondition]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: ConditionQuery,
    ) -> tuple[list[PatientCondition], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.clinical_status is not None:
            statement = statement.where(
                self.model.clinical_status == query.clinical_status
            )

        if query.verification_status is not None:
            statement = statement.where(
                self.model.verification_status == query.verification_status
            )

        if (
            not query.include_entered_in_error
            and query.verification_status != "entered-in-error"
        ):
            statement = statement.where(
                self.model.verification_status != "entered-in-error"
            )

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )
        return list(rows), total

    async def active_count(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID
    ) -> int:
        return (
            await db.scalar(
                select(func.count())
                .select_from(self.model)
                .where(
                    self.model.account_id == account_id,
                    self.model.patient_id == patient_id,
                    self.model.clinical_status.in_(("active", "recurrence", "relapse")),
                    self.model.verification_status.not_in(
                        ("refuted", "entered-in-error")
                    ),
                )
            )
            or 0
        )

    async def active_counts_by_patient(
        self, db: AsyncSession, account_id: UUID, patient_ids: Sequence[UUID]
    ) -> dict[UUID, int]:
        if not patient_ids:
            return {}

        rows = (
            await db.execute(
                select(self.model.patient_id, func.count())
                .where(
                    self.model.account_id == account_id,
                    self.model.patient_id.in_(patient_ids),
                    self.model.clinical_status.in_(("active", "recurrence", "relapse")),
                    self.model.verification_status.not_in(
                        ("refuted", "entered-in-error")
                    ),
                )
                .group_by(self.model.patient_id)
            )
        ).all()

        return {patient_id: count for patient_id, count in rows}


class PatientAllergyIntoleranceDAO(ClinicalEntryDAO[PatientAllergyIntolerance]):
    async def page(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID, query: AllergyQuery
    ) -> tuple[list[PatientAllergyIntolerance], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.clinical_status is not None:
            statement = statement.where(
                self.model.clinical_status == query.clinical_status
            )

        if query.verification_status is not None:
            statement = statement.where(
                self.model.verification_status == query.verification_status
            )

        if query.type is not None:
            statement = statement.where(self.model.type == query.type)

        if (
            not query.include_entered_in_error
            and query.verification_status != "entered-in-error"
        ):
            statement = statement.where(
                self.model.verification_status != "entered-in-error"
            )

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )
        return list(rows), total

    async def active_count(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID
    ) -> int:
        return (
            await db.scalar(
                select(func.count())
                .select_from(self.model)
                .where(
                    self.model.account_id == account_id,
                    self.model.patient_id == patient_id,
                    self.model.clinical_status == "active",
                    self.model.verification_status.not_in(
                        ("refuted", "entered-in-error")
                    ),
                )
            )
            or 0
        )

    async def active_counts_by_patient(
        self, db: AsyncSession, account_id: UUID, patient_ids: Sequence[UUID]
    ) -> dict[UUID, int]:
        if not patient_ids:
            return {}

        rows = (
            await db.execute(
                select(self.model.patient_id, func.count())
                .where(
                    self.model.account_id == account_id,
                    self.model.patient_id.in_(patient_ids),
                    self.model.clinical_status == "active",
                    self.model.verification_status.not_in(
                        ("refuted", "entered-in-error")
                    ),
                )
                .group_by(self.model.patient_id)
            )
        ).all()

        return {patient_id: count for patient_id, count in rows}


class PatientNoteDAO(DAO[PatientNote, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: NoteQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[PatientNote], int]:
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

        if query.encounter_id is not None:
            statement = statement.where(self.model.encounter_id == query.encounter_id)

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        include_confidential: bool = False,
    ) -> list[PatientNote]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.record_status == "valid"
        )
        if not include_confidential:
            statement = statement.where(
                self.model.is_adolescent_confidential.is_(False)
            )
        rows = await db.scalars(statement)

        return list(rows)


class PatientMeasurementDAO(DAO[PatientMeasurement, BaseModel, BaseModel]):
    async def series_for_kind(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        kind: str,
        *,
        from_at: datetime | None = None,
        until_at: datetime | None = None,
    ) -> list[PatientMeasurement]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.kind == kind,
            self.model.record_status == "valid",
        )
        if from_at is not None:
            statement = statement.where(self.model.measured_at >= from_at)
        if until_at is not None:
            statement = statement.where(self.model.measured_at <= until_at)
        rows = await db.scalars(
            statement.order_by(self.model.measured_at, self.model.id)
        )

        return list(rows)

    async def page_for_kind(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        kind: str,
        offset: int,
        shows: int,
    ) -> tuple[list[PatientMeasurement], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.kind == kind,
            self.model.record_status == "valid",
        )
        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.measured_at, self.model.id)
            .offset(offset)
            .limit(shows)
        )

        return list(rows), total

    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: MeasurementQuery,
    ) -> tuple[list[PatientMeasurement], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.kind is not None:
            statement = statement.where(self.model.kind == query.kind)

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        if query.from_ is not None:
            statement = statement.where(self.model.measured_at >= query.from_)

        if query.until is not None:
            statement = statement.where(self.model.measured_at < query.until)

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.measured_at, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PatientMeasurement]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)

    async def valid_for_rebuild(self, db: AsyncSession) -> list[PatientMeasurement]:
        rows = await db.scalars(
            select(self.model)
            .where(self.model.record_status == "valid")
            .order_by(self.model.account_id, self.model.id)
        )

        return list(rows)

    async def latest_by_kind(
        self, db: AsyncSession, account_id: UUID, patient_id: UUID
    ) -> list[PatientMeasurement]:
        rows = await db.scalars(
            select(self.model)
            .where(
                self.model.account_id == account_id,
                self.model.patient_id == patient_id,
                self.model.record_status == "valid",
            )
            .order_by(
                self.model.kind, self.model.measured_at.desc(), self.model.id.desc()
            )
        )
        latest = {}

        for row in rows:
            latest.setdefault(row.kind, row)

        return list(latest.values())


class PatientImmunizationDAO(DAO[PatientImmunization, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: ImmunizationQuery,
    ) -> tuple[list[PatientImmunization], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.record_kind is not None:
            statement = statement.where(self.model.record_kind == query.record_kind)

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.occurrence_date, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PatientImmunization]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)


class PatientAntecedentDAO(DAO[PatientAntecedent, BaseModel, BaseModel]):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: AntecedentQuery,
    ) -> tuple[list[PatientAntecedent], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id, self.model.patient_id == patient_id
        )

        if query.category is not None:
            statement = statement.where(self.model.category == query.category)

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(self.model.date_added, self.model.id)
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[PatientAntecedent]:
        rows = await db.scalars(
            select(self.model).where(
                self.model.account_id == account_id, self.model.record_status == "valid"
            )
        )

        return list(rows)


class PatientClinicalTimelineDAO(DAO[PatientClinicalTimeline, BaseModel, BaseModel]):
    @staticmethod
    def _instant_sort_key(value: datetime) -> str:
        return value.astimezone(UTC).isoformat(timespec="microseconds")

    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        sections: list[str],
        query: ClinicalHistoryQuery,
        *,
        include_confidential: bool = False,
    ) -> tuple[list[PatientClinicalTimeline], int]:
        statement = select(self.model).where(
            self.model.account_id == account_id,
            self.model.patient_id == patient_id,
            self.model.source_section.in_(sections),
        )

        if not include_confidential:
            statement = statement.where(self.model.is_confidential.is_(False))

        if query.entry_types is not None:
            statement = statement.where(self.model.entry_type.in_(query.entry_types))

        if query.record_status is not None:
            statement = statement.where(self.model.record_status == query.record_status)
        else:
            statement = statement.where(self.model.record_status == "valid")

        if query.from_ is not None:
            statement = statement.where(
                (self.model.occurred_at >= query.from_)
                | (self.model.occurrence_date >= query.from_.date().isoformat())
            )

        if query.until is not None:
            statement = statement.where(
                (self.model.occurred_at < query.until)
                | (self.model.occurrence_date < query.until.date().isoformat())
            )

        total = await self.count(db, statement)
        rows = await db.scalars(
            statement.order_by(
                self.model.sort_key, self.model.entry_type, self.model.entry_id
            )
            .offset((query.page - 1) * query.shows)
            .limit(query.shows)
        )

        return list(rows), total

    async def project_entry(
        self,
        db: AsyncSession,
        account_id: UUID,
        entry: PatientConditionResponse | PatientAllergyIntoleranceResponse,
    ) -> PatientClinicalTimeline:
        condition = isinstance(entry, PatientConditionResponse)
        entry_type = "condition" if condition else "allergy_intolerance"
        entry_id = entry.condition_id if condition else entry.allergy_id
        day = entry.onset_date
        precision = (
            "reference" if day is None else {4: "year", 7: "month", 10: "day"}[len(day)]
        )
        status = (
            "entered-in-error"
            if entry.verification_status == "entered-in-error"
            else "valid"
        )
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": entry.patient_id,
                "entry_type": entry_type,
                "entry_id": entry_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": entry.updated_at if day is None else None,
            "occurrence_date": day,
            "date_precision": precision,
            "sort_key": day or self._instant_sort_key(entry.updated_at),
            "accepted_at": entry.updated_at,
            "entity_version": entry.version,
            "record_status": status,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=entry.patient_id,
                entry_type=entry_type,
                entry_id=entry_id,
                source_section="conditions" if condition else "allergies",
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)

            await self.flush(db)

        return row

    async def project_antecedent(
        self, db: AsyncSession, account_id: UUID, antecedent: PatientAntecedentResponse
    ) -> PatientClinicalTimeline:
        day = antecedent.occurrence_date
        precision = (
            "reference" if day is None else {4: "year", 7: "month", 10: "day"}[len(day)]
        )
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": antecedent.patient_id,
                "entry_type": "antecedent",
                "entry_id": antecedent.antecedent_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": antecedent.created_at if day is None else None,
            "occurrence_date": day,
            "date_precision": precision,
            "sort_key": day or self._instant_sort_key(antecedent.created_at),
            "accepted_at": antecedent.updated_at,
            "entity_version": antecedent.version,
            "record_status": antecedent.record_status,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=antecedent.patient_id,
                entry_type="antecedent",
                entry_id=antecedent.antecedent_id,
                source_section="antecedents",
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)

            await self.flush(db)

        return row

    async def project_generic(
        self,
        db: AsyncSession,
        account_id: UUID,
        *,
        patient_id: UUID,
        entry_type: str,
        entry_id: UUID,
        source_section: str,
        occurrence_date: str | None,
        occurred_at,
        date_precision: str,
        accepted_at,
        entity_version: int,
        record_status: str,
        is_confidential: bool = False,
    ) -> PatientClinicalTimeline:
        sort_key = occurrence_date or self._instant_sort_key(occurred_at)
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": patient_id,
                "entry_type": entry_type,
                "entry_id": entry_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": occurred_at if occurrence_date is None else None,
            "occurrence_date": occurrence_date,
            "date_precision": date_precision,
            "sort_key": sort_key,
            "accepted_at": accepted_at,
            "entity_version": entity_version,
            "record_status": record_status,
            "is_confidential": is_confidential,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=patient_id,
                entry_type=entry_type,
                entry_id=entry_id,
                source_section=source_section,
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)
            await self.flush(db)

        return row

    async def project_immunization(
        self,
        db: AsyncSession,
        account_id: UUID,
        immunization: PatientImmunizationResponse,
    ) -> PatientClinicalTimeline:
        precision = {4: "year", 7: "month", 10: "day"}[
            len(immunization.occurrence_date)
        ]
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": immunization.patient_id,
                "entry_type": "immunization",
                "entry_id": immunization.immunization_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": None,
            "occurrence_date": immunization.occurrence_date,
            "date_precision": precision,
            "sort_key": immunization.occurrence_date,
            "accepted_at": immunization.updated_at,
            "entity_version": immunization.version,
            "record_status": immunization.record_status,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=immunization.patient_id,
                entry_type="immunization",
                entry_id=immunization.immunization_id,
                source_section="immunizations",
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)

            await self.flush(db)

        return row

    async def project_measurement(
        self,
        db: AsyncSession,
        account_id: UUID,
        measurement: PatientMeasurementResponse,
    ) -> PatientClinicalTimeline:
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": measurement.patient_id,
                "entry_type": "measurement",
                "entry_id": measurement.measurement_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": measurement.measured_at,
            "occurrence_date": None,
            "date_precision": "instant",
            "sort_key": self._instant_sort_key(measurement.measured_at),
            "accepted_at": measurement.updated_at,
            "entity_version": measurement.version,
            "record_status": measurement.record_status,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=measurement.patient_id,
                entry_type="measurement",
                entry_id=measurement.measurement_id,
                source_section="measurements",
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)

            await self.flush(db)

        return row

    async def project_note(
        self, db: AsyncSession, account_id: UUID, note: PatientNoteResponse
    ) -> PatientClinicalTimeline:
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": note.patient_id,
                "entry_type": "note",
                "entry_id": note.note_id,
            },
            execution_options={"populate_existing": True},
        )
        values = {
            "occurred_at": note.created_at,
            "occurrence_date": None,
            "date_precision": "reference",
            "sort_key": self._instant_sort_key(note.created_at),
            "accepted_at": note.updated_at,
            "entity_version": note.version,
            "record_status": note.record_status,
            "is_confidential": note.is_adolescent_confidential,
        }

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=note.patient_id,
                entry_type="note",
                entry_id=note.note_id,
                source_section="notes",
                **values,
            )
            await self.add(db, row)
        else:
            for name, value in values.items():
                setattr(row, name, value)

            await self.flush(db)

        return row

    async def project_encounter(
        self, db: AsyncSession, account_id: UUID, encounter: PatientEncounterResponse
    ) -> PatientClinicalTimeline:
        row = await self.get_by(
            db,
            where={
                "account_id": account_id,
                "patient_id": encounter.patient_id,
                "entry_type": "encounter",
                "entry_id": encounter.encounter_id,
            },
            execution_options={"populate_existing": True},
        )

        if row is Empty:
            row = PatientClinicalTimeline(
                account_id=account_id,
                patient_id=encounter.patient_id,
                entry_type="encounter",
                entry_id=encounter.encounter_id,
                source_section="encounters",
                occurred_at=encounter.occurred_at,
                occurrence_date=None,
                date_precision="instant",
                sort_key=self._instant_sort_key(encounter.occurred_at),
                accepted_at=encounter.updated_at,
                entity_version=encounter.version,
                record_status=encounter.record_status,
                is_confidential=encounter.is_adolescent_confidential,
            )
            await self.add(db, row)
        else:
            row.occurred_at = encounter.occurred_at
            row.sort_key = self._instant_sort_key(encounter.occurred_at)
            row.accepted_at = encounter.updated_at
            row.entity_version = encounter.version
            row.record_status = encounter.record_status
            row.is_confidential = encounter.is_adolescent_confidential
            await self.flush(db)

        return row


class GeneralPhysicalExamDAO(
    DAO[GeneralPhysicalExam, BaseModel, GeneralPhysicalExamResponse]
):
    async def page(
        self,
        db: AsyncSession,
        account_id: UUID,
        patient_id: UUID,
        query: GeneralPhysicalExamQuery,
    ) -> tuple[list[GeneralPhysicalExam], int]:
        where: dict[str, object] = {
            "account_id": account_id,
            "patient_id": patient_id,
        }
        if not query.include_invalidated:
            where["record_status"] = "valid"
        if query.encounter_id is not None:
            where["encounter_id"] = query.encounter_id
        return await self.get_multi(
            db,
            where=where,
            page=(query.page - 1) * query.shows,
            shows=query.shows,
            ordering=[("examined_at", True), ("id", False)],
        )

    async def active_for_encounter(
        self, db: AsyncSession, account_id: UUID, encounter_id: UUID
    ) -> GeneralPhysicalExam | EmptyType:
        return await self.get_by(
            db,
            where={
                "account_id": account_id,
                "encounter_id": encounter_id,
                "record_status": "valid",
            },
            execution_options={"populate_existing": True},
        )

    async def valid_snapshot(
        self, db: AsyncSession, account_id: UUID
    ) -> list[GeneralPhysicalExam]:
        rows, _ = await self.get_multi(
            db,
            where={"account_id": account_id, "record_status": "valid"},
            ordering=None,
            shows=None,
            include_total=False,
        )
        return rows


dao_antecedents = PatientAntecedentDAO(PatientAntecedent)
dao_antecedent_histories = DAO(PatientAntecedentHistory)
dao_general_physical_exams = GeneralPhysicalExamDAO(GeneralPhysicalExam)
dao_general_physical_exam_histories = DAO(GeneralPhysicalExamHistory)
dao_immunizations = PatientImmunizationDAO(PatientImmunization)
dao_immunization_histories = DAO(PatientImmunizationHistory)
dao_measurements = PatientMeasurementDAO(PatientMeasurement)
dao_measurement_histories = DAO(PatientMeasurementHistory)
dao_notes = PatientNoteDAO(PatientNote)
dao_note_histories = DAO(PatientNoteHistory)
dao_clinical_timeline = PatientClinicalTimelineDAO(PatientClinicalTimeline)
dao_allergies = PatientAllergyIntoleranceDAO(PatientAllergyIntolerance)
dao_allergy_histories = DAO(PatientAllergyIntoleranceHistory)
dao_conditions = PatientConditionDAO(PatientCondition)
dao_condition_histories = DAO(PatientConditionHistory)
dao_section_reviews = DAO(PatientClinicalSectionReview)
dao_section_review_histories = DAO(PatientClinicalSectionReviewHistory)
dao_clinical_profiles = DAO(PatientClinicalProfile)
dao_clinical_profile_histories = DAO(PatientClinicalProfileHistory)
