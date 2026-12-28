from __future__ import annotations

from typing import TYPE_CHECKING

from src.api.accounts.domain.accounts import AccountContext, ClinicalSection
from src.api.clinical_records.application.allergies_cases import allergy_response
from src.api.clinical_records.application.antecedents_cases import antecedent_response
from src.api.clinical_records.application.clinical_cases import (
    clinical_profile_response,
)
from src.api.clinical_records.application.conditions_cases import condition_response
from src.api.clinical_records.application.entries_cases import section_review_response
from src.api.clinical_records.application.general_exam_cases import (
    general_physical_exam_response,
)
from src.api.clinical_records.application.immunizations_cases import (
    immunization_response,
)
from src.api.clinical_records.application.measurements_cases import measurement_response
from src.api.clinical_records.application.notes_cases import note_response
from src.api.clinical_records.application.pediatric_cases import (
    adolescent_assessment_response,
    development_response,
    physical_exam_response,
    screening_response,
)
from src.api.clinical_records.repository.pediatric_dao import (
    dao_pediatric_adolescent,
    dao_pediatric_development,
    dao_pediatric_physical_exams,
    dao_pediatric_screenings,
)
from src.api.clinical_records.repository.dao import (
    dao_allergies,
    dao_antecedents,
    dao_clinical_profiles,
    dao_conditions,
    dao_general_physical_exams,
    dao_immunizations,
    dao_measurements,
    dao_notes,
    dao_section_reviews,
)
from src.api.patients.application.patients_cases import clinical_patients, clinical_today
from src.api.sync.domain.downloads import SyncItem

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.ext.asyncio import AsyncSession


async def snapshot_clinical(
    db: AsyncSession,
    context: AccountContext,
    sections: list[ClinicalSection],
    *,
    today: date | None = None,
    presence: dict[str, bool] | None = None,
) -> list[SyncItem]:
    items: list[SyncItem] = []
    if not sections:
        return items

    def has(key: str) -> bool:
        return presence is None or bool(presence.get(key, True))

    account_id = context.account.id
    if "profile" in sections and has("clinical_profiles") and today is None:
        today = await clinical_today(db, context.account.time_zone)

    profiles = (
        (
            await dao_clinical_profiles.get_multi(
                db,
                where={"account_id": account_id},
                ordering=[("patient_id", False)],
                shows=None,
                include_total=False,
            )
        )[0]
        if "profile" in sections and has("clinical_profiles")
        else []
    )
    measurements = (
        await dao_measurements.valid_snapshot(db, account_id)
        if "measurements" in sections and has("clinical_measurements")
        else []
    )
    needed_patients = {
        *(profile.patient_id for profile in profiles),
        *(measurement.patient_id for measurement in measurements),
    }
    patients_by_id = (
        await clinical_patients(db, account_id, list(needed_patients))
        if needed_patients
        else {}
    )

    for profile in profiles:
        patient = patients_by_id.get(profile.patient_id)

        if patient is not None:
            items.append(
                SyncItem(
                    entity_type="patient_clinical_profile",
                    entity_key=profile.patient_id,
                    entity_version=profile.version,
                    state=clinical_profile_response(profile, patient, today),
                )
            )

    if "conditions" in sections:
        if has("clinical_conditions"):
            conditions, _ = await dao_conditions.get_multi(
                db,
                where={"account_id": account_id},
                ordering=[("patient_id", False), ("id", False)],
                shows=None,
                include_total=False,
            )
            items.extend(
                SyncItem(
                    entity_type="patient_condition",
                    entity_key=condition.id,
                    entity_version=condition.version,
                    state=condition_response(condition),
                )
                for condition in conditions
            )
        if has("clinical_section_reviews"):
            reviews, _ = await dao_section_reviews.get_multi(
                db,
                where={"account_id": account_id, "section": "conditions"},
                ordering=[("patient_id", False)],
                shows=None,
                include_total=False,
            )
            active_condition_counts = await dao_conditions.active_counts_by_patient(
                db, account_id, [review.patient_id for review in reviews]
            )

            for review in reviews:
                items.append(
                    SyncItem(
                        entity_type="patient_clinical_section_review",
                        entity_key={
                            "patientId": review.patient_id,
                            "section": "conditions",
                        },
                        entity_version=review.version,
                        state=section_review_response(
                            "conditions",
                            review.patient_id,
                            review,
                            active_condition_counts.get(review.patient_id, 0),
                        ),
                    )
                )

    if "allergies" in sections:
        if has("clinical_allergies"):
            allergies, _ = await dao_allergies.get_multi(
                db,
                where={"account_id": account_id},
                ordering=[("patient_id", False), ("id", False)],
                shows=None,
                include_total=False,
            )
            items.extend(
                SyncItem(
                    entity_type="patient_allergy_intolerance",
                    entity_key=allergy.id,
                    entity_version=allergy.version,
                    state=allergy_response(allergy),
                )
                for allergy in allergies
            )
        if has("clinical_section_reviews"):
            reviews, _ = await dao_section_reviews.get_multi(
                db,
                where={"account_id": account_id, "section": "allergies"},
                ordering=[("patient_id", False)],
                shows=None,
                include_total=False,
            )
            active_allergy_counts = await dao_allergies.active_counts_by_patient(
                db, account_id, [review.patient_id for review in reviews]
            )

            for review in reviews:
                items.append(
                    SyncItem(
                        entity_type="patient_clinical_section_review",
                        entity_key={"patientId": review.patient_id, "section": "allergies"},
                        entity_version=review.version,
                        state=section_review_response(
                            "allergies",
                            review.patient_id,
                            review,
                            active_allergy_counts.get(review.patient_id, 0),
                        ),
                    )
                )

    if "antecedents" in sections and has("clinical_antecedents"):
        items.extend(
            SyncItem(
                entity_type="patient_antecedent",
                entity_key=antecedent.id,
                entity_version=antecedent.version,
                state=antecedent_response(antecedent),
            )
            for antecedent in await dao_antecedents.valid_snapshot(db, account_id)
        )

    if "immunizations" in sections and has("clinical_immunizations"):
        items.extend(
            SyncItem(
                entity_type="patient_immunization",
                entity_key=immunization.id,
                entity_version=immunization.version,
                state=immunization_response(immunization),
            )
            for immunization in await dao_immunizations.valid_snapshot(db, account_id)
        )

    for measurement in measurements:
        items.append(
            SyncItem(
                entity_type="patient_measurement",
                entity_key=measurement.id,
                entity_version=measurement.version,
                state=await measurement_response(
                    db,
                    context,
                    measurement,
                    patient=patients_by_id.get(measurement.patient_id),
                ),
            )
        )

    if "notes" in sections and has("clinical_notes"):
        items.extend(
            SyncItem(
                entity_type="patient_note",
                entity_key=note.id,
                entity_version=note.version,
                state=note_response(note),
            )
            for note in await dao_notes.valid_snapshot(
                db, account_id, include_confidential=context.owner
            )
        )

    if "encounters" in sections:
        if has("clinical_pediatric_development"):
            items.extend(
                SyncItem(
                    entity_type="pediatric_development_assessment",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=development_response(row),
                )
                for row in await dao_pediatric_development.valid_snapshot(db, account_id)
            )
        if has("clinical_pediatric_screenings"):
            items.extend(
                SyncItem(
                    entity_type="pediatric_screening",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=screening_response(row),
                )
                for row in await dao_pediatric_screenings.valid_snapshot(db, account_id)
            )
        if has("clinical_pediatric_physical_exams"):
            items.extend(
                SyncItem(
                    entity_type="pediatric_physical_exam",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=physical_exam_response(row),
                )
                for row in await dao_pediatric_physical_exams.valid_snapshot(db, account_id)
            )
        if has("clinical_general_physical_exams"):
            items.extend(
                SyncItem(
                    entity_type="general_physical_exam",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=general_physical_exam_response(row),
                )
                for row in await dao_general_physical_exams.valid_snapshot(db, account_id)
            )
        if has("clinical_pediatric_adolescent"):
            items.extend(
                SyncItem(
                    entity_type="pediatric_adolescent_assessment",
                    entity_key=row.id,
                    entity_version=row.version,
                    state=adolescent_assessment_response(row),
                )
                for row in await dao_pediatric_adolescent.valid_snapshot(
                    db, account_id, include_confidential=context.owner
                )
            )

    return items
