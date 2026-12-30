from datetime import UTC, datetime
from typing import Annotated, Literal, Self, get_args
from uuid import UUID

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_serializer,
    field_validator,
    model_validator,
)

from src.api.accounts.domain.accounts import (
    AccountDetailsPatch,
    AccountDeviceResponse,
    AccountPolicyPayload,
    AccountResponse,
    AccountSpecialtyModulesPayload,
    BillingPermissionsPayload,
    ClinicalDocumentPermissionsPayload,
    ClinicalPermissionsPayload,
    CreateInvitationPayload,
    InventoryPermissionsPayload,
    InvitationAcceptanceResult,
    InvitationResponse,
    MemberBillingPermissionsResponse,
    MemberClinicalDocumentPermissionsResponse,
    MemberClinicalPermissionsResponse,
    MemberInventoryPermissionsResponse,
    MemberPermissionsPayload,
    MemberPermissionsResponse,
    MemberResponse,
    MembershipStatusPayload,
    ProfessionalPayload,
    ProfessionalResponse,
)
from src.api.appointments.domain.appointments import (
    AppointmentBookingReasonResponse,
    AppointmentInterval,
    AppointmentReasonPayload,
    AppointmentResponse,
    CreateAppointmentPayload,
    EmptyAppointmentPayload,
)
from src.api.billing.domain.charges import (
    CancelPatientChargePayload,
    ChargeResponse,
    CreatePatientChargePayload,
    IssuePatientChargePayload,
    UpdatePatientChargePayload,
)
from src.api.billing.domain.payments import BillingPaymentProjection
from src.api.care_plans.domain.goals import (
    AddCarePlanActionPayload,
    AddCarePlanGoalPayload,
    AddCarePlanReviewPayload,
    CarePlanActionResponse,
    CarePlanGoalResponse,
    CarePlanReviewResponse,
    CompleteCarePlanActionPayload,
    EvaluateCarePlanGoalPayload,
    InvalidateCarePlanActionPayload,
    InvalidateCarePlanGoalPayload,
    InvalidateCarePlanReviewPayload,
    UpdateCarePlanActionPayload,
    UpdateCarePlanGoalPayload,
)
from src.api.care_plans.domain.plans import (
    CarePlanResponse,
    CreatePatientCarePlanPayload,
    InvalidatePatientCarePlanPayload,
    UpdatePatientCarePlanPayload,
)
from src.api.clinical_documents.domain.documents import (
    ClinicalDocumentResponse,
    CreateAndEmitClinicalDocumentPayload,
    CreateDiagnosticOrderDraftPayload,
    CreateInformedConsentDraftPayload,
    CreateMedicalCertificateDraftPayload,
    CreateMedicalLeaveDraftPayload,
    CreateParentGuidanceDraftPayload,
    CreatePrescriptionDraftPayload,
    CreateSpecialistReferralDraftPayload,
    CreateVaccinationCertificateDraftPayload,
    EmitClinicalDocumentPayload,
    SupersedeClinicalDocumentPayload,
    UpdateDiagnosticOrderDraftPayload,
    UpdateInformedConsentDraftPayload,
    UpdateMedicalCertificateDraftPayload,
    UpdateMedicalLeaveDraftPayload,
    UpdateParentGuidanceDraftPayload,
    UpdatePrescriptionDraftPayload,
    UpdateSpecialistReferralDraftPayload,
    UpdateVaccinationCertificateDraftPayload,
    VoidClinicalDocumentPayload,
)
from src.api.clinical_records.domain.allergies import (
    CreatePatientAllergyIntolerancePayload,
    InvalidatePatientAllergyIntolerancePayload,
    PatientAllergyIntoleranceResponse,
    UpdatePatientAllergyIntolerancePayload,
)
from src.api.clinical_records.domain.antecedents import (
    CreatePatientAntecedentPayload,
    InvalidatePatientAntecedentPayload,
    PatientAntecedentResponse,
    UpdatePatientAntecedentPayload,
)
from src.api.clinical_records.domain.clinical import (
    ClinicalProfileResponse,
    SetPatientPerinatalProfilePayload,
    SetPatientSexAtBirthPayload,
)
from src.api.clinical_records.domain.conditions import (
    ClinicalSectionReviewResponse,
    CreatePatientConditionPayload,
    InvalidatePatientConditionPayload,
    PatientConditionResponse,
    SetPatientClinicalSectionReviewPayload,
    UpdatePatientConditionPayload,
)
from src.api.clinical_records.domain.general_exam import (
    CaptureGeneralPhysicalExamPayload,
    GeneralPhysicalExamResponse,
    InvalidateGeneralPhysicalExamPayload,
    UpdateGeneralPhysicalExamPayload,
)
from src.api.clinical_records.domain.immunizations import (
    InvalidatePatientImmunizationPayload,
    PatientImmunizationResponse,
    RecordPatientImmunizationPayload,
    UpdatePatientImmunizationPayload,
)
from src.api.clinical_records.domain.measurements import (
    CorrectPatientMeasurementPayload,
    InvalidatePatientMeasurementPayload,
    PatientMeasurementResponse,
    RecordPatientMeasurementPayload,
)
from src.api.clinical_records.domain.notes import (
    CreatePatientNotePayload,
    InvalidatePatientNotePayload,
    PatientNoteResponse,
    UpdatePatientNotePayload,
)
from src.api.clinical_records.domain.pediatric_adolescent import (
    InvalidatePediatricAdolescentAssessmentPayload,
    PediatricAdolescentAssessmentResponse,
    RecordPediatricAdolescentAssessmentPayload,
    UpdatePediatricAdolescentAssessmentPayload,
)
from src.api.clinical_records.domain.pediatric_development import (
    InvalidatePediatricDevelopmentAssessmentPayload,
    InvalidatePediatricScreeningPayload,
    PediatricDevelopmentAssessmentResponse,
    PediatricScreeningResponse,
    RecordPediatricDevelopmentAssessmentPayload,
    RecordPediatricScreeningPayload,
    UpdatePediatricDevelopmentAssessmentPayload,
    UpdatePediatricScreeningPayload,
)
from src.api.clinical_records.domain.pediatric_physical_exam import (
    InvalidatePediatricPhysicalExamPayload,
    PediatricPhysicalExamResponse,
    RecordPediatricPhysicalExamPayload,
    UpdatePediatricPhysicalExamPayload,
)
from src.api.diagnostic_results.domain.reports import (
    CorrectDiagnosticReportPayload,
    CreateDiagnosticReportPayload,
    DiagnosticReportResponse,
    UpdateDiagnosticReportPayload,
)
from src.api.diagnostic_results.domain.results import (
    AddDiagnosticReportResultPayload,
    DiagnosticReportResultResponse,
    InvalidateDiagnosticReportResultPayload,
    InvalidateReportAttachmentPayload,
    ReportAttachmentResponse,
    UpdateDiagnosticReportResultPayload,
)
from src.api.encounters.domain.addenda import (
    AddPatientEncounterAddendumPayload,
    ClinicalEncounterAddendumResponse,
)
from src.api.encounters.domain.diagnoses import (
    AddEncounterDiagnosisPayload,
    EncounterDiagnosisResponse,
    InvalidateEncounterDiagnosisPayload,
    UpdateEncounterDiagnosisPayload,
)
from src.api.encounters.domain.encounters import (
    ClosePatientEncounterPayload,
    CreatePatientEncounterPayload,
    InvalidatePatientEncounterPayload,
    PatientEncounterResponse,
    UpdatePatientEncounterPayload,
)
from src.api.inventory.domain.items import (
    CreateInventoryItemPayload,
    CreateInventoryLocationPayload,
    CreateInventorySupplierPayload,
    InventoryBatchResponse,
    InventoryItemResponse,
    InventoryLocationResponse,
    InventoryStatusPayload,
    InventorySupplierResponse,
    UpdateInventoryItemPayload,
    UpdateInventoryLocationPayload,
    UpdateInventorySupplierPayload,
)
from src.api.inventory.domain.movements import (
    InventoryMovementResponse,
    RecordInventoryRestockInPayload,
    RecordInventoryUsagePayload,
    RecordInventoryWastePayload,
    SetInventoryBatchQuarantinePayload,
    SubmitInventoryCycleCountPayload,
    SubmitInventoryCycleCountResult,
    UpdateInventoryInstrumentStatusPayload,
)
from src.api.inventory.domain.restock import (
    CancelInventoryRestockOrderPayload,
    CreateInventoryRestockOrderPayload,
    MarkInventoryRestockOrderSentPayload,
    ReceiveInventoryRestockOrderPayload,
    RestockOrderResponse,
    UpdateInventoryRestockOrderPayload,
)
from src.api.inventory.domain.templates import (
    ApplyInventoryTemplatePayload,
    ApplyInventoryTemplateResult,
)
from src.api.medications.domain.medications import (
    DeclaredMedicationResponse,
    DeclarePatientMedicationPayload,
    InvalidatePatientDeclaredMedicationPayload,
    UpdatePatientDeclaredMedicationPayload,
)
from src.api.medications.domain.reviews import ReviewPatientDeclaredMedicationPayload
from src.api.patients.domain.contacts import (
    CONTACT_SCHEMAS,
    ContactResponse,
    RelationshipResponse,
)
from src.api.patients.domain.patients import (
    AddPatientIdentifierPayload,
    PatientCompletionPayload,
    PatientIdentifierResponse,
    PatientPatch,
    PatientProfileResponse,
    PatientStatusPayload,
    RegisterPatientPayload,
)
from src.api.schedule.domain.schedule import (
    CreateScheduleBlockPayload,
    CreateScheduleExceptionPayload,
    CreateScheduleRulePayload,
    ScheduleBlockPatch,
    ScheduleBlockResponse,
    ScheduleExceptionPatch,
    ScheduleExceptionResponse,
    ScheduleRulePatch,
    ScheduleRuleResponse,
    ScheduleRuleStatusPayload,
)
from src.api.services.domain.offers import (
    OfferServicePayload,
    RemoveServiceOfferPricePayload,
    ServiceOfferPriceResponse,
    ServiceOfferResponse,
    SetServiceOfferPricePayload,
    UpdateServiceOfferPayload,
)
from src.api.services.domain.services import (
    CreateServicePayload,
    ServicePatch,
    ServicePriceResponse,
    ServiceResponse,
    ServiceStatusPayload,
    SetServicePricePayload,
)
from src.api.specialties.domain.dental_sessions import (
    CreateDentalLabOrderPayload,
    DentalLabOrderResponse,
    DentalSessionNoteResponse,
    InvalidateDentalLabOrderPayload,
    InvalidateDentalSessionNotePayload,
    RecordDentalSessionNotePayload,
    UpdateDentalLabOrderPayload,
    UpdateDentalSessionNotePayload,
)
from src.api.specialties.domain.odontogram import (
    AddDentalTreatmentPayload,
    DentalFindingResponse,
    DentalTreatmentResponse,
    InvalidateDentalFindingPayload,
    InvalidateDentalTreatmentPayload,
    RecordDentalFindingPayload,
    ResolveDentalFindingPayload,
    UpdateDentalFindingPayload,
    UpdateDentalTreatmentPayload,
)
from src.api.specialties.domain.pediatric_preventive import (
    InvalidatePediatricDentalPreventivePayload,
    PediatricDentalPreventiveResponse,
    RecordPediatricDentalPreventivePayload,
    UpdatePediatricDentalPreventivePayload,
)
from src.api.specialties.domain.periodontogram import (
    DentalPeriodontalChartResponse,
    InvalidateDentalPeriodontalChartPayload,
    RecordDentalPeriodontalChartPayload,
    UpdateDentalPeriodontalChartPayload,
)
from src.api.specialties.domain.records import (
    CaptureSpecialtyRecordPayload,
    InvalidateSpecialtyRecordPayload,
    SpecialtyRecordResponse,
    UpdateSpecialtyRecordPayload,
)
from src.api.specialties.domain.templates import (
    CreateSpecialtyTemplatePayload,
    RetireSpecialtyTemplatePayload,
    SpecialtyTemplateResponse,
    UpdateSpecialtyTemplatePayload,
)
from src.api.subscriptions.domain.subscriptions import (
    SubscriptionAdminProjection,
    SubscriptionProjection,
)
from src.core.constants import MAX_BATCH_OPERATIONS
from src.core.schema import ApiError, BaseModel
from src.core.schema.http import SerializedInstant

SERVICE_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateService": CreateServicePayload,
    "UpdateService": ServicePatch,
    "SetServiceStatus": ServiceStatusPayload,
    "SetServicePrice": SetServicePricePayload,
}
OFFER_SCHEMAS: dict[str, type[BaseModel]] = {
    "OfferService": OfferServicePayload,
    "UpdateServiceOffer": UpdateServiceOfferPayload,
    "SetServiceOfferStatus": ServiceStatusPayload,
    "SetServiceOfferPrice": SetServiceOfferPricePayload,
    "RemoveServiceOfferPrice": RemoveServiceOfferPricePayload,
}
BILLING_CHARGE_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientCharge": CreatePatientChargePayload,
    "CreateAndIssuePatientCharge": CreatePatientChargePayload,
    "UpdatePatientCharge": UpdatePatientChargePayload,
    "IssuePatientCharge": IssuePatientChargePayload,
    "CancelPatientCharge": CancelPatientChargePayload,
}
RULE_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateScheduleRule": CreateScheduleRulePayload,
    "UpdateScheduleRule": ScheduleRulePatch,
    "SetScheduleRuleStatus": ScheduleRuleStatusPayload,
}
EXCEPTION_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateScheduleException": CreateScheduleExceptionPayload,
    "UpdateScheduleException": ScheduleExceptionPatch,
    "SetScheduleExceptionStatus": ScheduleRuleStatusPayload,
}
BLOCK_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateScheduleBlock": CreateScheduleBlockPayload,
    "UpdateScheduleBlock": ScheduleBlockPatch,
    "SetScheduleBlockStatus": ScheduleRuleStatusPayload,
}
ALLERGY_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientAllergyIntolerance": CreatePatientAllergyIntolerancePayload,
    "UpdatePatientAllergyIntolerance": UpdatePatientAllergyIntolerancePayload,
    "InvalidatePatientAllergyIntolerance": InvalidatePatientAllergyIntolerancePayload,
}


CONDITION_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientCondition": CreatePatientConditionPayload,
    "UpdatePatientCondition": UpdatePatientConditionPayload,
    "InvalidatePatientCondition": InvalidatePatientConditionPayload,
    "SetPatientClinicalSectionReview": SetPatientClinicalSectionReviewPayload,
}


ANTECEDENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientAntecedent": CreatePatientAntecedentPayload,
    "UpdatePatientAntecedent": UpdatePatientAntecedentPayload,
    "InvalidatePatientAntecedent": InvalidatePatientAntecedentPayload,
}


IMMUNIZATION_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPatientImmunization": RecordPatientImmunizationPayload,
    "UpdatePatientImmunization": UpdatePatientImmunizationPayload,
    "InvalidatePatientImmunization": InvalidatePatientImmunizationPayload,
}

PEDIATRIC_DEVELOPMENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPediatricDevelopmentAssessment": RecordPediatricDevelopmentAssessmentPayload,
    "UpdatePediatricDevelopmentAssessment": UpdatePediatricDevelopmentAssessmentPayload,
    "InvalidatePediatricDevelopmentAssessment": InvalidatePediatricDevelopmentAssessmentPayload,
}

PEDIATRIC_SCREENING_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPediatricScreening": RecordPediatricScreeningPayload,
    "UpdatePediatricScreening": UpdatePediatricScreeningPayload,
    "InvalidatePediatricScreening": InvalidatePediatricScreeningPayload,
}

PEDIATRIC_PHYSICAL_EXAM_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPediatricPhysicalExam": RecordPediatricPhysicalExamPayload,
    "UpdatePediatricPhysicalExam": UpdatePediatricPhysicalExamPayload,
    "InvalidatePediatricPhysicalExam": InvalidatePediatricPhysicalExamPayload,
}


GENERAL_PHYSICAL_EXAM_SCHEMAS: dict[str, type[BaseModel]] = {
    "CaptureGeneralPhysicalExam": CaptureGeneralPhysicalExamPayload,
    "UpdateGeneralPhysicalExam": UpdateGeneralPhysicalExamPayload,
    "InvalidateGeneralPhysicalExam": InvalidateGeneralPhysicalExamPayload,
}

PEDIATRIC_ADOLESCENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPediatricAdolescentAssessment": RecordPediatricAdolescentAssessmentPayload,
    "UpdatePediatricAdolescentAssessment": UpdatePediatricAdolescentAssessmentPayload,
    "InvalidatePediatricAdolescentAssessment": InvalidatePediatricAdolescentAssessmentPayload,
}


CARE_PLAN_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientCarePlan": CreatePatientCarePlanPayload,
    "UpdatePatientCarePlan": UpdatePatientCarePlanPayload,
    "InvalidatePatientCarePlan": InvalidatePatientCarePlanPayload,
    "AddCarePlanGoal": AddCarePlanGoalPayload,
    "UpdateCarePlanGoal": UpdateCarePlanGoalPayload,
    "EvaluateCarePlanGoal": EvaluateCarePlanGoalPayload,
    "InvalidateCarePlanGoal": InvalidateCarePlanGoalPayload,
    "AddCarePlanAction": AddCarePlanActionPayload,
    "UpdateCarePlanAction": UpdateCarePlanActionPayload,
    "CompleteCarePlanAction": CompleteCarePlanActionPayload,
    "InvalidateCarePlanAction": InvalidateCarePlanActionPayload,
    "AddCarePlanReview": AddCarePlanReviewPayload,
    "InvalidateCarePlanReview": InvalidateCarePlanReviewPayload,
}


DIAGNOSTIC_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateDiagnosticReport": CreateDiagnosticReportPayload,
    "UpdateDiagnosticReport": UpdateDiagnosticReportPayload,
    "CorrectDiagnosticReport": CorrectDiagnosticReportPayload,
    "AddDiagnosticReportResult": AddDiagnosticReportResultPayload,
    "UpdateDiagnosticReportResult": UpdateDiagnosticReportResultPayload,
    "InvalidateDiagnosticReportResult": InvalidateDiagnosticReportResultPayload,
    "InvalidateReportAttachment": InvalidateReportAttachmentPayload,
}


SPECIALTY_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateSpecialtyTemplate": CreateSpecialtyTemplatePayload,
    "UpdateSpecialtyTemplate": UpdateSpecialtyTemplatePayload,
    "RetireSpecialtyTemplate": RetireSpecialtyTemplatePayload,
    "CaptureSpecialtyRecord": CaptureSpecialtyRecordPayload,
    "UpdateSpecialtyRecord": UpdateSpecialtyRecordPayload,
    "InvalidateSpecialtyRecord": InvalidateSpecialtyRecordPayload,
}


DENTAL_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordDentalFinding": RecordDentalFindingPayload,
    "UpdateDentalFinding": UpdateDentalFindingPayload,
    "ResolveDentalFinding": ResolveDentalFindingPayload,
    "InvalidateDentalFinding": InvalidateDentalFindingPayload,
    "AddDentalTreatment": AddDentalTreatmentPayload,
    "UpdateDentalTreatment": UpdateDentalTreatmentPayload,
    "InvalidateDentalTreatment": InvalidateDentalTreatmentPayload,
    "RecordDentalPeriodontalChart": RecordDentalPeriodontalChartPayload,
    "UpdateDentalPeriodontalChart": UpdateDentalPeriodontalChartPayload,
    "InvalidateDentalPeriodontalChart": InvalidateDentalPeriodontalChartPayload,
    "RecordDentalSessionNote": RecordDentalSessionNotePayload,
    "UpdateDentalSessionNote": UpdateDentalSessionNotePayload,
    "InvalidateDentalSessionNote": InvalidateDentalSessionNotePayload,
    "CreateDentalLabOrder": CreateDentalLabOrderPayload,
    "UpdateDentalLabOrder": UpdateDentalLabOrderPayload,
    "InvalidateDentalLabOrder": InvalidateDentalLabOrderPayload,
    "RecordPediatricDentalPreventive": RecordPediatricDentalPreventivePayload,
    "UpdatePediatricDentalPreventive": UpdatePediatricDentalPreventivePayload,
    "InvalidatePediatricDentalPreventive": InvalidatePediatricDentalPreventivePayload,
}


MEDICATION_SCHEMAS: dict[str, type[BaseModel]] = {
    "DeclarePatientMedication": DeclarePatientMedicationPayload,
    "UpdatePatientDeclaredMedication": UpdatePatientDeclaredMedicationPayload,
    "ReviewPatientDeclaredMedication": ReviewPatientDeclaredMedicationPayload,
    "InvalidatePatientDeclaredMedication": InvalidatePatientDeclaredMedicationPayload,
}


MEASUREMENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "RecordPatientMeasurement": RecordPatientMeasurementPayload,
    "CorrectPatientMeasurement": CorrectPatientMeasurementPayload,
    "InvalidatePatientMeasurement": InvalidatePatientMeasurementPayload,
}


NOTE_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientNote": CreatePatientNotePayload,
    "UpdatePatientNote": UpdatePatientNotePayload,
    "InvalidatePatientNote": InvalidatePatientNotePayload,
}


ENCOUNTER_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePatientEncounter": CreatePatientEncounterPayload,
    "UpdatePatientEncounter": UpdatePatientEncounterPayload,
    "ClosePatientEncounter": ClosePatientEncounterPayload,
    "InvalidatePatientEncounter": InvalidatePatientEncounterPayload,
}


ENCOUNTER_ADDENDUM_SCHEMAS: dict[str, type[BaseModel]] = {
    "AddPatientEncounterAddendum": AddPatientEncounterAddendumPayload,
}


ENCOUNTER_DIAGNOSIS_SCHEMAS: dict[str, type[BaseModel]] = {
    "AddEncounterDiagnosis": AddEncounterDiagnosisPayload,
    "UpdateEncounterDiagnosis": UpdateEncounterDiagnosisPayload,
    "InvalidateEncounterDiagnosis": InvalidateEncounterDiagnosisPayload,
}


APPOINTMENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateAppointment": CreateAppointmentPayload,
    "ConfirmAppointment": EmptyAppointmentPayload,
    "RescheduleAppointment": AppointmentInterval,
    "CancelAppointment": AppointmentReasonPayload,
    "CompleteAppointment": AppointmentReasonPayload,
    "MarkAppointmentNoShow": AppointmentReasonPayload,
    "CheckInAppointment": EmptyAppointmentPayload,
    "StartAppointmentConsultation": EmptyAppointmentPayload,
    "CheckOutAppointment": EmptyAppointmentPayload,
}

CLINICAL_DOCUMENT_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreatePrescriptionDraft": CreatePrescriptionDraftPayload,
    "UpdatePrescriptionDraft": UpdatePrescriptionDraftPayload,
    "CreateDiagnosticOrderDraft": CreateDiagnosticOrderDraftPayload,
    "UpdateDiagnosticOrderDraft": UpdateDiagnosticOrderDraftPayload,
    "CreateInformedConsentDraft": CreateInformedConsentDraftPayload,
    "UpdateInformedConsentDraft": UpdateInformedConsentDraftPayload,
    "CreateParentGuidanceDraft": CreateParentGuidanceDraftPayload,
    "UpdateParentGuidanceDraft": UpdateParentGuidanceDraftPayload,
    "CreateVaccinationCertificateDraft": CreateVaccinationCertificateDraftPayload,
    "UpdateVaccinationCertificateDraft": UpdateVaccinationCertificateDraftPayload,
    "CreateMedicalLeaveDraft": CreateMedicalLeaveDraftPayload,
    "UpdateMedicalLeaveDraft": UpdateMedicalLeaveDraftPayload,
    "CreateMedicalCertificateDraft": CreateMedicalCertificateDraftPayload,
    "UpdateMedicalCertificateDraft": UpdateMedicalCertificateDraftPayload,
    "CreateSpecialistReferralDraft": CreateSpecialistReferralDraftPayload,
    "UpdateSpecialistReferralDraft": UpdateSpecialistReferralDraftPayload,
    "CreateAndEmitClinicalDocument": CreateAndEmitClinicalDocumentPayload,
    "EmitClinicalDocument": EmitClinicalDocumentPayload,
    "SupersedeClinicalDocument": SupersedeClinicalDocumentPayload,
    "VoidClinicalDocument": VoidClinicalDocumentPayload,
}

INVENTORY_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateInventoryLocation": CreateInventoryLocationPayload,
    "UpdateInventoryLocation": UpdateInventoryLocationPayload,
    "SetInventoryLocationStatus": InventoryStatusPayload,
    "CreateInventorySupplier": CreateInventorySupplierPayload,
    "UpdateInventorySupplier": UpdateInventorySupplierPayload,
    "SetInventorySupplierStatus": InventoryStatusPayload,
    "CreateInventoryItem": CreateInventoryItemPayload,
    "UpdateInventoryItem": UpdateInventoryItemPayload,
    "SetInventoryItemStatus": InventoryStatusPayload,
    "ApplyInventoryTemplate": ApplyInventoryTemplatePayload,
    "RecordInventoryUsage": RecordInventoryUsagePayload,
    "RecordInventoryWaste": RecordInventoryWastePayload,
    "RecordInventoryRestockIn": RecordInventoryRestockInPayload,
    "SetInventoryBatchQuarantine": SetInventoryBatchQuarantinePayload,
    "SubmitInventoryCycleCount": SubmitInventoryCycleCountPayload,
    "UpdateInventoryInstrumentStatus": UpdateInventoryInstrumentStatusPayload,
    "CreateInventoryRestockOrder": CreateInventoryRestockOrderPayload,
    "UpdateInventoryRestockOrder": UpdateInventoryRestockOrderPayload,
    "MarkInventoryRestockOrderSent": MarkInventoryRestockOrderSentPayload,
    "ReceiveInventoryRestockOrder": ReceiveInventoryRestockOrderPayload,
    "CancelInventoryRestockOrder": CancelInventoryRestockOrderPayload,
}

OPERATION_SCHEMAS: dict[str, type[BaseModel]] = {
    "CreateInvitation": CreateInvitationPayload,
    "SetMembershipStatus": MembershipStatusPayload,
    "SetMemberClinicalPermissions": ClinicalPermissionsPayload,
    "SetMemberBillingPermissions": BillingPermissionsPayload,
    "SetMemberClinicalDocumentPermissions": ClinicalDocumentPermissionsPayload,
    "SetMemberInventoryPermissions": InventoryPermissionsPayload,
    "SetMemberPermissions": MemberPermissionsPayload,
    "UpdateAccountDetails": AccountDetailsPatch,
    "UpdateAccountPolicy": AccountPolicyPayload,
    "UpdateAccountSpecialtyModules": AccountSpecialtyModulesPayload,
    "SetAccountStatus": MembershipStatusPayload,
    "UpdateProfessionalProfile": ProfessionalPayload,
    "RegisterPatient": RegisterPatientPayload,
    "UpdatePatientProfile": PatientPatch,
    "SetPatientProfileStatus": PatientStatusPayload,
    "SetPatientCompletion": PatientCompletionPayload,
    "AddPatientIdentifier": AddPatientIdentifierPayload,
    "SetPatientSexAtBirth": SetPatientSexAtBirthPayload,
    "SetPatientPerinatalProfile": SetPatientPerinatalProfilePayload,
    **CONDITION_SCHEMAS,
    **ALLERGY_SCHEMAS,
    **ENCOUNTER_SCHEMAS,
    **ENCOUNTER_ADDENDUM_SCHEMAS,
    **ENCOUNTER_DIAGNOSIS_SCHEMAS,
    **NOTE_SCHEMAS,
    **MEASUREMENT_SCHEMAS,
    **IMMUNIZATION_SCHEMAS,
    **PEDIATRIC_DEVELOPMENT_SCHEMAS,
    **PEDIATRIC_SCREENING_SCHEMAS,
    **PEDIATRIC_PHYSICAL_EXAM_SCHEMAS,
    **GENERAL_PHYSICAL_EXAM_SCHEMAS,
    **PEDIATRIC_ADOLESCENT_SCHEMAS,
    **ANTECEDENT_SCHEMAS,
    **MEDICATION_SCHEMAS,
    **CARE_PLAN_SCHEMAS,
    **DIAGNOSTIC_SCHEMAS,
    **SPECIALTY_SCHEMAS,
    **DENTAL_SCHEMAS,
    **CONTACT_SCHEMAS,
    **SERVICE_SCHEMAS,
    **OFFER_SCHEMAS,
    **BILLING_CHARGE_SCHEMAS,
    **CLINICAL_DOCUMENT_SCHEMAS,
    **INVENTORY_SCHEMAS,
    **RULE_SCHEMAS,
    **EXCEPTION_SCHEMAS,
    **BLOCK_SCHEMAS,
    **APPOINTMENT_SCHEMAS,
}

EMPTY_PAYLOAD_ACTIONS = {
    "AcceptInvitation",
    "RegisterAccountDevice",
    "RestoreAccountDevice",
    "RevokeAccountDevice",
    "RevokeInvitation",
}


class OperationEnvelope(BaseModel):
    operation_id: UUID7
    contract_version: int = Field(strict=True, ge=1, le=1)
    action: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1)]
    entity_key: UUID7 | dict[str, UUID7]
    expected_version: int = Field(strict=True, ge=0, le=2_147_483_647)
    payload: dict[str, JsonValue]
    depends_on: list[UUID7] = Field(default_factory=list, max_length=8)
    occurred_at_local: AwareDatetime | None = Field(
        default=None, json_schema_extra={"default": None}
    )

    # An invalid payload is hashed as received. The shared base strips text,
    # which would otherwise merge two distinct rejected requests.
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=False
    )

    def validated_payload(self) -> BaseModel | None:
        schema = OPERATION_SCHEMAS.get(self.action)

        if schema is None:
            return (
                BaseModel()
                if self.action in EMPTY_PAYLOAD_ACTIONS and not self.payload
                else None
            )

        try:
            return schema.model_validate(self.payload)
        except ValidationError:
            return None

    @field_validator("action")
    @classmethod
    def nonblank_action(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La acción no puede estar vacía")

        return value

    @field_validator("entity_key")
    @classmethod
    def known_key(cls, value: UUID | dict[str, UUID]) -> UUID | dict[str, UUID]:
        if isinstance(value, dict) and set(value) not in (
            {"patientId", "contactPersonId"},
            {"professionalId", "serviceId"},
        ):
            raise ValueError("La clave compuesta no pertenece al contrato")

        return value

    @field_serializer("occurred_at_local")
    def serialize_local_time(self, value: datetime | None) -> SerializedInstant | None:
        return (
            None
            if value is None
            else value.astimezone(UTC).isoformat().replace("+00:00", "Z")
        )


class OperationBatch(BaseModel):
    operations: list[OperationEnvelope] = Field(
        min_length=1, max_length=MAX_BATCH_OPERATIONS
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def ordered_dependencies(self) -> Self:
        positions = {
            item.operation_id: index for index, item in enumerate(self.operations)
        }

        if len(positions) != len(self.operations):
            raise ValueError("El lote repite una operación")

        for index, item in enumerate(self.operations):
            if len(set(item.depends_on)) != len(item.depends_on) or any(
                positions.get(dependency, -1) >= index for dependency in item.depends_on
            ):
                raise ValueError("Las dependencias del lote no tienen un orden válido")

        return self


type OperationState = (
    AccountDeviceResponse
    | AccountResponse
    | PediatricDevelopmentAssessmentResponse
    | PediatricScreeningResponse
    | PediatricPhysicalExamResponse
    | GeneralPhysicalExamResponse
    | PediatricAdolescentAssessmentResponse
    | InvitationResponse
    | InvitationAcceptanceResult
    | MemberResponse
    | MemberClinicalPermissionsResponse
    | ProfessionalResponse
    | PatientProfileResponse
    | PatientIdentifierResponse
    | ContactResponse
    | RelationshipResponse
    | ServiceResponse
    | ServicePriceResponse
    | ServiceOfferResponse
    | ServiceOfferPriceResponse
    | MemberBillingPermissionsResponse
    | MemberClinicalDocumentPermissionsResponse
    | MemberInventoryPermissionsResponse
    | MemberPermissionsResponse
    | ChargeResponse
    | ClinicalDocumentResponse
    | InventoryLocationResponse
    | InventorySupplierResponse
    | InventoryItemResponse
    | InventoryBatchResponse
    | InventoryMovementResponse
    | ApplyInventoryTemplateResult
    | SubmitInventoryCycleCountResult
    | RestockOrderResponse
    | BillingPaymentProjection
    | ScheduleRuleResponse
    | ScheduleExceptionResponse
    | ScheduleBlockResponse
    | AppointmentResponse
    | AppointmentBookingReasonResponse
    | ClinicalProfileResponse
    | PatientConditionResponse
    | ClinicalSectionReviewResponse
    | PatientAllergyIntoleranceResponse
    | PatientEncounterResponse
    | ClinicalEncounterAddendumResponse
    | EncounterDiagnosisResponse
    | PatientNoteResponse
    | PatientMeasurementResponse
    | PatientImmunizationResponse
    | PatientAntecedentResponse
    | DeclaredMedicationResponse
    | CarePlanResponse
    | CarePlanGoalResponse
    | CarePlanActionResponse
    | CarePlanReviewResponse
    | DiagnosticReportResponse
    | DiagnosticReportResultResponse
    | ReportAttachmentResponse
    | SpecialtyTemplateResponse
    | SpecialtyRecordResponse
    | DentalFindingResponse
    | DentalTreatmentResponse
    | DentalPeriodontalChartResponse
    | DentalSessionNoteResponse
    | DentalLabOrderResponse
    | PediatricDentalPreventiveResponse
    | SubscriptionAdminProjection
    | SubscriptionProjection
)


_OPERATION_STATE_TYPES = tuple(
    t for t in get_args(OperationState.__value__) if isinstance(t, type)
)


class OperationRecord(BaseModel):
    operation_id: UUID7
    status: Literal["accepted", "conflict", "rejected", "retryable_failure"]
    entity_version: int | None
    state: OperationState | None
    error: ApiError | None

    @field_validator("state", mode="wrap")
    @classmethod
    def _preserve_validated_state(
        cls,
        value: object,
        handler: ValidatorFunctionWrapHandler,
    ) -> object:
        if value is None or isinstance(value, _OPERATION_STATE_TYPES):
            return value

        return handler(value)


class OperationResult(OperationRecord):
    status: Literal[
        "accepted", "duplicate", "conflict", "rejected", "retryable_failure"
    ]
    original_result: OperationRecord | None = None


class OperationBatchResult(BaseModel):
    results: list[OperationResult]
    correlation_id: UUID7
