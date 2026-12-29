from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.api.accounts.application.accounts_cases import (
    account_context,
    get_account_context,
)
from src.api.accounts.domain.errors import AccountNotFound, AccountObjectNotFound
from src.api.audit.application.audit_cases import record_control
from src.api.audit.domain.audit import ControlAudit
from src.api.authorization.application.authorization_cases import authenticate
from src.api.authorization.domain.errors import AccessDenied, InvalidCredential
from src.api.care_plans.application.snapshot_cases import export_patient_care_plans
from src.api.clinical_documents.application.projection_cases import (
    export_patient_clinical_documents,
)
from src.api.clinical_records.application.snapshot_cases import export_patient_clinical
from src.api.diagnostic_results.application.snapshot_cases import (
    export_patient_diagnostic_reports,
)
from src.api.encounters.application.snapshot_cases import export_patient_encounters
from src.api.medications.application.snapshot_cases import export_patient_medications
from src.api.patients.application.snapshot_cases import export_patient_admin
from src.api.specialties.application.snapshot_cases import export_patient_specialties
from src.api.sync.domain.exports import (
    ExportClinicalDocumentEntry,
    ExportReportAttachmentReference,
    PatientClinicalExportResponse,
    PatientExportQuery,
)
from src.api.sync.repository.dao import dao_heads
from src.core import Err, Ok, Result
from src.core.db import parallel_snapshot_reads, transaction

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


_DEFAULT_AUTHENTICATE = authenticate
_DEFAULT_ACCOUNT_CONTEXT = account_context


async def export_patient_clinical_record(
    db: AsyncSession,
    credential: str | None,
    account_id: UUID,
    patient_id: UUID,
    query: PatientExportQuery,
    correlation_id: UUID,
) -> Result[
    PatientClinicalExportResponse,
    InvalidCredential | AccountNotFound | AccountObjectNotFound | AccessDenied,
]:
    include_errors = query.include_entered_in_error
    async with transaction(db, isolation_level="REPEATABLE READ"):
        if (
            authenticate is not _DEFAULT_AUTHENTICATE
            or account_context is not _DEFAULT_ACCOUNT_CONTEXT
        ):
            identity = await authenticate(db, credential)
            if isinstance(identity, Err):
                return identity
            scope = await account_context(
                db, identity.value, account_id, require_device=True
            )
        else:
            scope = await get_account_context(
                db, credential, account_id, require_device=True
            )
        if isinstance(scope, Err):
            return scope
        context = scope.value
        if not context.owner or context.account.status != "active":
            return Err(AccessDenied())

        admin = await export_patient_admin(db, account_id, patient_id)
        if admin is None:
            return Err(AccountObjectNotFound())
        patient, identifiers, contacts, relationships = admin

        now = await dao_heads.get_server_time(db)
        today = await dao_heads.local_date(db, context.account.time_zone, now)

        (
            clinical,
            (encounters, diagnoses, addenda),
            medications,
            (care_plans, goals, actions, reviews),
            (reports, results, attachments),
            documents,
            specialties,
        ) = await parallel_snapshot_reads(
            db,
            [
                lambda sub: export_patient_clinical(
                    sub,
                    context,
                    patient_id,
                    today=today,
                    include_entered_in_error=include_errors,
                ),
                lambda sub: export_patient_encounters(
                    sub,
                    account_id,
                    patient_id,
                    include_entered_in_error=include_errors,
                ),
                lambda sub: export_patient_medications(
                    sub,
                    account_id,
                    patient_id,
                    include_entered_in_error=include_errors,
                ),
                lambda sub: export_patient_care_plans(
                    sub,
                    account_id,
                    patient_id,
                    include_entered_in_error=include_errors,
                ),
                lambda sub: export_patient_diagnostic_reports(
                    sub,
                    account_id,
                    patient_id,
                    include_entered_in_error=include_errors,
                ),
                lambda sub: export_patient_clinical_documents(
                    sub,
                    account_id,
                    patient_id,
                    include_voided=include_errors,
                ),
                lambda sub: export_patient_specialties(
                    sub,
                    account_id,
                    patient_id,
                    include_entered_in_error=include_errors,
                ),
            ],
        )

        valid_encounter_ids = {enc.encounter_id for enc in encounters}
        general_physical_exams = (
            clinical.general_physical_exams
            if include_errors
            else [
                exam
                for exam in clinical.general_physical_exams
                if exam.encounter_id is None or exam.encounter_id in valid_encounter_ids
            ]
        )

        attachment_refs = [
            ExportReportAttachmentReference(
                attachment=attachment,
                download_path=(
                    f"/v1/accounts/{account_id}/patients/{patient_id}"
                    f"/report-attachments/{attachment.attachment_id}/content"
                ),
            )
            for attachment in attachments
        ]
        document_entries = [
            ExportClinicalDocumentEntry(
                document=doc,
                artifact_download_paths={
                    artifact.copy_kind: (
                        f"/v1/accounts/{account_id}/clinical-documents/{doc.id}"
                        f"/artifacts/{artifact.copy_kind}/download"
                    )
                    for artifact in doc.artifacts
                    if doc.status != "draft" and artifact.status in ("ready", "pending")
                },
            )
            for doc in documents
        ]

        await record_control(
            db,
            ControlAudit(
                account_id=account_id,
                actor_user_id=context.actor.user_id,
                actor_device_id=context.actor.device_id,
                action="ExportPatientClinicalRecord",
                object_type="patient",
                object_key=str(patient_id),
                outcome="accepted",
                correlation_id=correlation_id,
                occurred_at=now,
            ),
        )

        response = PatientClinicalExportResponse(
            exported_at=now,
            account_id=account_id,
            patient_id=patient_id,
            include_entered_in_error=include_errors,
            patient=patient,
            identifiers=identifiers,
            contacts=contacts,
            contact_relationships=relationships,
            clinical_profile=clinical.clinical_profile,
            section_reviews=clinical.section_reviews,
            conditions=clinical.conditions,
            allergies=clinical.allergies,
            antecedents=clinical.antecedents,
            encounters=encounters,
            encounter_diagnoses=diagnoses,
            encounter_addenda=addenda,
            notes=clinical.notes,
            measurements=clinical.measurements,
            immunizations=clinical.immunizations,
            general_physical_exams=general_physical_exams,
            pediatric_physical_exams=clinical.pediatric_physical_exams,
            pediatric_development_assessments=clinical.pediatric_development_assessments,
            pediatric_screenings=clinical.pediatric_screenings,
            pediatric_adolescent_assessments=clinical.pediatric_adolescent_assessments,
            declared_medications=medications,
            care_plans=care_plans,
            care_plan_goals=goals,
            care_plan_actions=actions,
            care_plan_reviews=reviews,
            diagnostic_reports=reports,
            diagnostic_report_results=results,
            report_attachments=attachment_refs,
            clinical_documents=document_entries,
            specialty_templates=specialties.specialty_templates,
            specialty_records=specialties.specialty_records,
            dental_findings=specialties.dental_findings,
            dental_treatments=specialties.dental_treatments,
            dental_periodontal_charts=specialties.dental_periodontal_charts,
            dental_session_notes=specialties.dental_session_notes,
            dental_lab_orders=specialties.dental_lab_orders,
            pediatric_dental_preventive_records=specialties.pediatric_dental_preventive_records,
        )

    return Ok(response)
