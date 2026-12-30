from contextvars import ContextVar
from datetime import timedelta, timezone
from typing import Literal
from uuid import UUID

REQUEST_TIMEOUT_SECONDS = 15
DELAY_BETWEEN_REQUESTS_SECONDS = 1.5
MAX_BATCH_OPERATIONS: Literal[100] = 100
MAX_BODY_BYTES: Literal[1048576] = 1024 * 1024
MAX_EVIDENCE_BODY_BYTES: Literal[6291456] = 6 * 1024 * 1024
MAX_ATTACHMENT_BYTES: Literal[15728640] = 15 * 1024 * 1024
MAX_ATTACHMENT_BODY_BYTES: Literal[16777216] = 16 * 1024 * 1024
MAX_OPERATION_BYTES: Literal[65536] = 64 * 1024
MAX_PAGE_SIZE: Literal[500] = 500
TZ = timezone(timedelta(hours=-4), name="America/Caracas")
CORRELATION_ID: ContextVar[UUID | None] = ContextVar("correlation_id", default=None)
CLINICAL_DOCUMENT_TEMPLATE_VERSION: Literal["v1"] = "v1"
CLINICAL_DOCUMENT_NOT_REGISTERED = "No registrado"
MAX_CLINICAL_DOCUMENT_ITEMS = 50
DOCUMENT_GRANT_DAYS = 30
MAX_DOCUMENT_PDF_BYTES = 10 * 1024 * 1024
OFFLINE_ALLOWED_DOCUMENT_ACTIONS: frozenset[str] = frozenset(
    {
        "CreatePrescriptionDraft",
        "UpdatePrescriptionDraft",
        "CreateDiagnosticOrderDraft",
        "UpdateDiagnosticOrderDraft",
        "CreateInformedConsentDraft",
        "UpdateInformedConsentDraft",
        "CreateParentGuidanceDraft",
        "UpdateParentGuidanceDraft",
        "CreateVaccinationCertificateDraft",
        "UpdateVaccinationCertificateDraft",
        "CreateMedicalLeaveDraft",
        "UpdateMedicalLeaveDraft",
        "CreateMedicalCertificateDraft",
        "UpdateMedicalCertificateDraft",
        "CreateSpecialistReferralDraft",
        "UpdateSpecialistReferralDraft",
    }
)
ONLINE_ONLY_DOCUMENT_ACTIONS: frozenset[str] = frozenset(
    {
        "CreateAndEmitClinicalDocument",
        "EmitClinicalDocument",
        "SupersedeClinicalDocument",
        "VoidClinicalDocument",
        "SetMemberClinicalDocumentPermissions",
    }
)
ONLINE_ONLY_INVENTORY_ACTIONS: frozenset[str] = frozenset(
    {
        "SetMemberInventoryPermissions",
    }
)
SPECIALTY_MODULES: tuple[str, ...] = (
    "pediatrics",
    "dentistry",
    "neonatology",
    "adolescent_medicine",
    "orthodontics",
    "endodontics",
    "pediatric_dentistry",
)
SPECIALTY_SUBMODULE_PARENTS: dict[str, str] = {
    "neonatology": "pediatrics",
    "adolescent_medicine": "pediatrics",
    "orthodontics": "dentistry",
    "endodontics": "dentistry",
}
MEASUREMENT_KINDS: tuple[str, ...] = (
    "weight",
    "temperature",
    "oxygen_saturation",
    "heart_rate",
    "blood_pressure",
    "length",
    "height",
    "head_circumference",
    "respiratory_rate",
    "mid_upper_arm_circumference",
    "abdominal_circumference",
    "thoracic_circumference",
    "anterior_fontanelle",
)
