from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType
from typing import Literal

from src.api.accounts.domain.accounts import (
    AccountContext,
    BillingAction,
    BillingPermissions,
    ClinicalDocumentAction,
    ClinicalDocumentPermissions,
    ClinicalLevel,
    ClinicalPermissions,
    ClinicalSection,
    InventoryAction,
    InventoryPermissions,
)
from src.core.schema import BaseModel

type ObjectRule = Literal[
    "account",
    "own_device",
    "account_device",
    "patient",
    "contact",
    "schedule",
    "block",
    "appointment",
    "clinical_record",
    "membership",
    "invitation",
    "own_professional",
    "own_catalog",
    "own_offer",
    "billing_charge",
    "clinical_document",
    "inventory",
]


class OperationPolicy(BaseModel):
    name: str
    owner_only: bool
    object_rule: ObjectRule
    sections: tuple[ClinicalSection, ...] = ()
    required_level: Literal["read_write"] | None = None
    # Financial grant of D27 required from assistants; the owner always passes.
    billing: BillingAction | None = None
    # Printable clinical documents grant of D29 required from assistants.
    clinical_document: ClinicalDocumentAction | None = None
    # Practice inventory grant of D44 required from assistants.
    inventory: InventoryAction | None = None
    changes_scope: bool = False
    # A shared review has two public positions, but only one descriptor.
    publication: tuple[tuple[int, ClinicalSection | None], ...] = ()


@lru_cache(maxsize=1)
def operation_policies() -> Mapping[str, OperationPolicy]:
    groups: tuple[tuple[str, bool, ClinicalSection | None, ObjectRule], ...] = (
        ("RegisterAccountDevice", False, None, "own_device"),
        (
            "RegisterPatient UpdatePatientProfile SetPatientProfileStatus SetPatientCompletion AddPatientIdentifier",
            False,
            None,
            "patient",
        ),
        (
            "CreateContactPerson UpdateContactPerson SetContactPersonStatus CreatePatientContactRelationship UpdatePatientContactRelationship SetPatientContactRelationshipStatus",
            False,
            None,
            "contact",
        ),
        (
            "CreateScheduleRule UpdateScheduleRule SetScheduleRuleStatus CreateScheduleException UpdateScheduleException SetScheduleExceptionStatus",
            False,
            None,
            "schedule",
        ),
        (
            "CreateScheduleBlock UpdateScheduleBlock SetScheduleBlockStatus",
            False,
            None,
            "block",
        ),
        (
            "CreateAppointment ConfirmAppointment RescheduleAppointment CancelAppointment CompleteAppointment MarkAppointmentNoShow CheckInAppointment StartAppointmentConsultation CheckOutAppointment",
            False,
            None,
            "appointment",
        ),
        (
            "SetPatientSexAtBirth SetPatientPerinatalProfile",
            False,
            "profile",
            "clinical_record",
        ),
        (
            "CreatePatientCondition UpdatePatientCondition InvalidatePatientCondition SetPatientClinicalSectionReview",
            False,
            "conditions",
            "clinical_record",
        ),
        (
            "CreatePatientAllergyIntolerance UpdatePatientAllergyIntolerance InvalidatePatientAllergyIntolerance SetPatientClinicalSectionReview",
            False,
            "allergies",
            "clinical_record",
        ),
        (
            "CreatePatientEncounter UpdatePatientEncounter InvalidatePatientEncounter",
            False,
            "encounters",
            "clinical_record",
        ),
        (
            "AddEncounterDiagnosis UpdateEncounterDiagnosis InvalidateEncounterDiagnosis",
            False,
            "encounters",
            "clinical_record",
        ),
        (
            "AddPatientEncounterAddendum",
            False,
            "encounters",
            "clinical_record",
        ),
        (
            "CreatePatientNote UpdatePatientNote InvalidatePatientNote",
            False,
            "notes",
            "clinical_record",
        ),
        (
            "RecordPatientMeasurement CorrectPatientMeasurement InvalidatePatientMeasurement",
            False,
            "measurements",
            "clinical_record",
        ),
        (
            "RecordPatientImmunization UpdatePatientImmunization InvalidatePatientImmunization",
            False,
            "immunizations",
            "clinical_record",
        ),
        (
            "RecordPediatricDevelopmentAssessment UpdatePediatricDevelopmentAssessment InvalidatePediatricDevelopmentAssessment RecordPediatricScreening UpdatePediatricScreening InvalidatePediatricScreening RecordPediatricPhysicalExam UpdatePediatricPhysicalExam InvalidatePediatricPhysicalExam RecordPediatricAdolescentAssessment UpdatePediatricAdolescentAssessment InvalidatePediatricAdolescentAssessment",
            False,
            "encounters",
            "clinical_record",
        ),
        (
            "CaptureGeneralPhysicalExam UpdateGeneralPhysicalExam InvalidateGeneralPhysicalExam",
            False,
            "encounters",
            "clinical_record",
        ),
        (
            "CreatePatientAntecedent UpdatePatientAntecedent InvalidatePatientAntecedent",
            False,
            "antecedents",
            "clinical_record",
        ),
        (
            "DeclarePatientMedication UpdatePatientDeclaredMedication ReviewPatientDeclaredMedication InvalidatePatientDeclaredMedication",
            False,
            "declared_medications",
            "clinical_record",
        ),
        (
            "CreatePatientCarePlan UpdatePatientCarePlan InvalidatePatientCarePlan AddCarePlanGoal UpdateCarePlanGoal EvaluateCarePlanGoal InvalidateCarePlanGoal AddCarePlanAction UpdateCarePlanAction CompleteCarePlanAction InvalidateCarePlanAction AddCarePlanReview InvalidateCarePlanReview",
            False,
            "care_plans",
            "clinical_record",
        ),
        (
            "CreateDiagnosticReport UpdateDiagnosticReport CorrectDiagnosticReport AddDiagnosticReportResult UpdateDiagnosticReportResult InvalidateDiagnosticReportResult InvalidateReportAttachment",
            False,
            "diagnostic_reports",
            "clinical_record",
        ),
        (
            "CreateSpecialtyTemplate UpdateSpecialtyTemplate RetireSpecialtyTemplate CaptureSpecialtyRecord UpdateSpecialtyRecord InvalidateSpecialtyRecord",
            False,
            "specialty_templates",
            "clinical_record",
        ),
        (
            "RecordDentalFinding UpdateDentalFinding ResolveDentalFinding InvalidateDentalFinding AddDentalTreatment UpdateDentalTreatment InvalidateDentalTreatment RecordDentalPeriodontalChart UpdateDentalPeriodontalChart InvalidateDentalPeriodontalChart RecordDentalSessionNote UpdateDentalSessionNote InvalidateDentalSessionNote CreateDentalLabOrder UpdateDentalLabOrder InvalidateDentalLabOrder RecordPediatricDentalPreventive UpdatePediatricDentalPreventive InvalidatePediatricDentalPreventive",
            False,
            "specialty_templates",
            "clinical_record",
        ),
        ("CreateInvitation RevokeInvitation", True, None, "invitation"),
        ("SetMembershipStatus SetMemberClinicalPermissions", True, None, "membership"),
        (
            "UpdateAccountDetails UpdateAccountPolicy UpdateAccountSpecialtyModules SetAccountStatus",
            True,
            None,
            "account",
        ),
        ("RevokeAccountDevice RestoreAccountDevice", True, None, "account_device"),
        ("UpdateProfessionalProfile", True, None, "own_professional"),
        (
            "CreateService UpdateService SetServiceStatus SetServicePrice",
            True,
            None,
            "own_catalog",
        ),
        (
            "OfferService UpdateServiceOffer SetServiceOfferStatus SetServiceOfferPrice RemoveServiceOfferPrice",
            True,
            None,
            "own_offer",
        ),
        (
            "CreatePatientCharge CreateAndIssuePatientCharge UpdatePatientCharge IssuePatientCharge CancelPatientCharge",
            False,
            None,
            "billing_charge",
        ),
        ("SetMemberBillingPermissions", True, None, "membership"),
        (
            "CreatePrescriptionDraft UpdatePrescriptionDraft CreateDiagnosticOrderDraft UpdateDiagnosticOrderDraft CreateInformedConsentDraft UpdateInformedConsentDraft CreateParentGuidanceDraft UpdateParentGuidanceDraft CreateVaccinationCertificateDraft UpdateVaccinationCertificateDraft CreateMedicalLeaveDraft UpdateMedicalLeaveDraft CreateMedicalCertificateDraft UpdateMedicalCertificateDraft CreateSpecialistReferralDraft UpdateSpecialistReferralDraft",
            False,
            None,
            "clinical_document",
        ),
        (
            "CreateAndEmitClinicalDocument EmitClinicalDocument SupersedeClinicalDocument VoidClinicalDocument",
            True,
            None,
            "clinical_document",
        ),
        ("ClosePatientEncounter", True, None, "clinical_record"),
        ("SetMemberClinicalDocumentPermissions", True, None, "membership"),
        ("SetMemberInventoryPermissions SetMemberPermissions", True, None, "membership"),
        (
            "RecordInventoryUsage SubmitInventoryCycleCount",
            False,
            None,
            "inventory",
        ),
        (
            (
                "CreateInventoryLocation UpdateInventoryLocation SetInventoryLocationStatus "
                "CreateInventorySupplier UpdateInventorySupplier SetInventorySupplierStatus "
                "CreateInventoryItem UpdateInventoryItem SetInventoryItemStatus "
                "ApplyInventoryTemplate RecordInventoryRestockIn RecordInventoryWaste "
                "SetInventoryBatchQuarantine UpdateInventoryInstrumentStatus "
                "CreateInventoryRestockOrder UpdateInventoryRestockOrder "
                "MarkInventoryRestockOrderSent ReceiveInventoryRestockOrder "
                "CancelInventoryRestockOrder"
            ),
            False,
            None,
            "inventory",
        ),
    )
    policies: dict[str, OperationPolicy] = {}
    position = 0

    for actions, owner_only, section, object_rule in groups:
        for action in actions.split():
            policy = policies.get(action)

            if policy is None:
                policy = OperationPolicy(
                    name=action,
                    owner_only=owner_only,
                    object_rule=object_rule,
                    billing="billing_charges"
                    if object_rule == "billing_charge"
                    else None,
                    clinical_document="clinical_documents_draft"
                    if object_rule == "clinical_document" and not owner_only
                    else None,
                    inventory=(
                        "inventory_use"
                        if action
                        in ("RecordInventoryUsage", "SubmitInventoryCycleCount")
                        else "inventory_manage"
                        if object_rule == "inventory"
                        else None
                    ),
                    changes_scope=action
                    in (
                        "RegisterAccountDevice",
                        "SetAccountStatus",
                        "SetMembershipStatus",
                        "SetMemberClinicalPermissions",
                        "SetMemberBillingPermissions",
                        "SetMemberClinicalDocumentPermissions",
                        "SetMemberInventoryPermissions",
                        "SetMemberPermissions",
                        "RevokeAccountDevice",
                        "RestoreAccountDevice",
                    ),
                )
                policies[action] = policy

            if section is not None:
                policy.sections += (section,)
                policy.required_level = "read_write"

            publication_entry: tuple[int, ClinicalSection | None] = (position, section)
            policy.publication += (publication_entry,)
            position += 1

    policies["AcceptInvitation"] = OperationPolicy(
        name="AcceptInvitation",
        owner_only=False,
        object_rule="invitation",
        changes_scope=True,
    )

    return MappingProxyType(policies)


def policy_allows(
    context: AccountContext,
    action: str,
    section: ClinicalSection | None = None,
    *,
    discovery: bool = False,
) -> bool:
    """Decide base access only; the resource owner still checks object relations."""
    policy = operation_policies().get(action)

    if policy is None or (policy.owner_only and not context.owner):
        return False

    if context.device_status == "revoked":
        return False

    if context.account.status != "active":
        return (
            policy.name == "SetAccountStatus"
            and context.owner
            and context.device_status == "active"
        )

    if (
        policy.name not in ("RegisterAccountDevice", "AcceptInvitation")
        and context.device_status != "active"
    ):
        return False

    if policy.billing is not None:
        return context.owner or context.billing_permissions.granted(policy.billing)

    if policy.clinical_document is not None:
        return context.owner or context.clinical_document_permissions.granted(
            policy.clinical_document
        )

    if policy.inventory is not None:
        return context.owner or context.inventory_permissions.granted(policy.inventory)

    if policy.sections:
        if section not in policy.sections:
            return False

        return section is not None and (
            (context.owner and not discovery)
            or context.clinical_permissions.level(section) == policy.required_level
        )

    return section is None


def published_actions(context: AccountContext) -> list[str]:
    policies = operation_policies()
    positions = sorted(
        (position, policy.name, section)
        for policy in policies.values()
        for position, section in policy.publication
    )

    return [
        name
        for _, name, section in positions
        if policy_allows(context, name, section, discovery=True)
    ]


def clinical_section_for_action(
    action: str,
    payload_section: ClinicalSection | None = None,
) -> ClinicalSection | None:
    policy = operation_policies().get(action)

    if policy is None or not policy.sections:
        return None

    if len(policy.sections) == 1:
        return policy.sections[0]

    return payload_section if payload_section in policy.sections else None


@lru_cache(maxsize=1)
def catalog_clinical_sections() -> tuple[ClinicalSection, ...]:
    return tuple(
        dict.fromkeys(
            section
            for policy in operation_policies().values()
            for section in policy.sections
        )
    )


def clinical_level_allows(
    context: AccountContext,
    section: ClinicalSection | None,
    required_level: Literal["read", "read_write"],
) -> bool:
    if section is None or section not in catalog_clinical_sections():
        return False

    level = context.clinical_permissions.level(section)

    if required_level == "read_write":
        return context.owner or level == required_level

    return level != "none"


@lru_cache(maxsize=1)
def clinical_audiences() -> Mapping[str, ClinicalSection]:
    return MappingProxyType(
        {"clinical_" + section: section for section in catalog_clinical_sections()}
    )


@lru_cache(maxsize=1)
def projection_audiences() -> Mapping[str, tuple[str, ...]]:
    rules: dict[str, tuple[str, ...]] = dict.fromkeys(
        (
            "account",
            "professional",
            "patient_profile",
            "patient_identifier",
            "contact_person",
            "patient_contact",
            "service_offer",
            "service_offer_price",
            "schedule_rule",
            "schedule_exception",
            "schedule_block",
            "appointment",
            "appointment_history",
            "subscription",
        ),
        ("members",),
    )

    rules.update(
        dict.fromkeys(
            (
                "account_device",
                "membership",
                "invitation",
                "service",
                "service_price",
                "subscription_admin",
            ),
            ("owner",),
        )
    )
    rules["billing_charge"] = ("billing",)
    rules["billing_payment"] = ("billing",)
    rules["clinical_document"] = ("clinical_documents",)
    for entity in (
        "inventory_location",
        "inventory_supplier",
        "inventory_item",
        "inventory_batch",
        "inventory_movement",
        "inventory_restock_order",
    ):
        rules[entity] = ("inventory",)
    rules["appointment_booking_reason"] = ("clinical_encounters",)
    policies = operation_policies()

    for entity, action in (
        ("patient_clinical_profile", "SetPatientSexAtBirth"),
        ("patient_condition", "CreatePatientCondition"),
        ("patient_allergy_intolerance", "CreatePatientAllergyIntolerance"),
        ("patient_clinical_section_review", "SetPatientClinicalSectionReview"),
        ("clinical_encounter", "CreatePatientEncounter"),
        ("patient_note", "CreatePatientNote"),
        ("patient_measurement", "RecordPatientMeasurement"),
        ("patient_immunization", "RecordPatientImmunization"),
        ("patient_antecedent", "CreatePatientAntecedent"),
        ("declared_medication", "DeclarePatientMedication"),
        ("care_plan", "CreatePatientCarePlan"),
        ("care_plan_goal", "AddCarePlanGoal"),
        ("care_plan_action", "AddCarePlanAction"),
        ("care_plan_review", "AddCarePlanReview"),
        ("diagnostic_report", "CreateDiagnosticReport"),
        ("diagnostic_report_result", "AddDiagnosticReportResult"),
        ("report_attachment", "InvalidateReportAttachment"),
        ("specialty_template", "CreateSpecialtyTemplate"),
        ("specialty_record", "CaptureSpecialtyRecord"),
        ("dental_finding", "RecordDentalFinding"),
        ("dental_treatment", "AddDentalTreatment"),
        ("dental_periodontal_chart", "RecordDentalPeriodontalChart"),
        ("dental_session_note", "RecordDentalSessionNote"),
        ("dental_lab_order", "CreateDentalLabOrder"),
        ("pediatric_dental_preventive_record", "RecordPediatricDentalPreventive"),
        ("pediatric_development_assessment", "RecordPediatricDevelopmentAssessment"),
        ("pediatric_screening", "RecordPediatricScreening"),
        ("pediatric_physical_exam", "RecordPediatricPhysicalExam"),
        ("general_physical_exam", "CaptureGeneralPhysicalExam"),
    ):
        rules[entity] = tuple(
            "clinical_" + section for section in policies[action].sections
        )

    rules["clinical_encounter"] = ("clinical_encounters", "owner")
    rules["encounter_diagnosis"] = ("clinical_encounters", "owner")
    rules["clinical_encounter_addendum"] = ("clinical_encounters", "owner")
    rules["patient_note"] = ("clinical_notes", "owner")
    rules["pediatric_adolescent_assessment"] = ("clinical_encounters", "owner")

    return MappingProxyType(rules)


def projection_allowed(
    entity: str,
    audience: str | None,
    owner: bool,
    sections: list[ClinicalSection],
    section: ClinicalSection | None = None,
    billing: bool = False,
    clinical_documents: bool = False,
    inventory: bool = False,
) -> bool:
    audiences = projection_audiences().get(entity)

    if audiences is None:
        return False

    if audience is None:
        audience = (
            "clinical_" + section
            if section is not None
            else (audiences[0] if len(audiences) == 1 else None)
        )

    if audience is None or audience not in audiences:
        return False

    if audience == "members":
        return True

    if audience == "owner":
        if not owner:
            return False
        clinical_map = clinical_audiences()
        clinical_reqs = [clinical_map[a] for a in audiences if a in clinical_map]
        if clinical_reqs:
            return any(req in sections for req in clinical_reqs)
        return True

    if audience == "billing":
        # Closed financial audience (D27/D28): never derived from clinical sections.
        return owner or billing

    if audience == "clinical_documents":
        # Closed clinical documents audience (D29): never derived from clinical sections.
        return owner or clinical_documents

    if audience == "inventory":
        # Closed practice inventory audience (D44): never derived from clinical or billing.
        return owner or inventory

    clinical_section = clinical_audiences().get(audience)

    return clinical_section is not None and clinical_section in sections


def sync_scope_matches(
    context: AccountContext,
    audience: str,
    sections: list[ClinicalSection],
    permission_epoch: int,
    current_epoch: int,
) -> bool:
    return (
        audience == ("owner" if context.owner else "members")
        and permission_epoch == current_epoch
        and all(clinical_level_allows(context, section, "read") for section in sections)
    )


def scope_changes(action: str) -> bool:
    policy = operation_policies().get(action)

    return policy is not None and policy.changes_scope


def clinical_permission_values(
    permissions: ClinicalPermissions,
) -> dict[str, ClinicalLevel]:
    return {
        ("clinical_profile" if section == "profile" else section)
        + "_access": permissions.level(section)
        for section in catalog_clinical_sections()
    }


def billing_permission_values(permissions: BillingPermissions) -> dict[str, str]:
    return {
        "billing_read_access": permissions.billing_read,
        "billing_charges_access": permissions.billing_charges,
        "billing_review_access": permissions.billing_review,
    }


def clinical_document_permission_values(
    permissions: ClinicalDocumentPermissions,
) -> dict[str, str]:
    return {
        "clinical_documents_read_access": permissions.clinical_documents_read,
        "clinical_documents_draft_access": permissions.clinical_documents_draft,
    }


def inventory_permission_values(
    permissions: InventoryPermissions,
) -> dict[str, str]:
    return {
        "inventory_read_access": permissions.inventory_read,
        "inventory_use_access": permissions.inventory_use,
        "inventory_manage_access": permissions.inventory_manage,
    }
