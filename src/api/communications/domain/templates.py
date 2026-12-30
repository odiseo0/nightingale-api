from collections.abc import Mapping
from urllib.parse import urlparse

REDACTED_VALUE = "[REDACTED]"
MAX_TEMPLATE_PARAM_LENGTH = 500

ALLOWED_PATIENT_DOCUMENT_GRANT_TYPES = frozenset(
    {"prescription", "diagnostic_order"}
)
FORBIDDEN_PATIENT_DOCUMENT_GRANT_TYPES = frozenset(
    {
        "informed_consent",
        "parent_guidance",
        "vaccination_certificate",
        "medical_leave",
        "medical_certificate",
        "specialist_referral",
    }
)

# Exact forbidden parameter names (CM-D07).
FORBIDDEN_TEMPLATE_PARAM_KEYS = frozenset(
    {
        "diagnosis",
        "diagnoses",
        "diagnostico",
        "diagnosticos",
        "icd10",
        "cie10",
        "allergy",
        "allergies",
        "alergia",
        "alergias",
        "medication",
        "medications",
        "medicamento",
        "medicamentos",
        "drug",
        "dose",
        "dosis",
        "vaccine",
        "vaccines",
        "vacuna",
        "vacunas",
        "clinical_note",
        "clinical_notes",
        "nota_clinica",
        "notas_clinicas",
        "result",
        "results",
        "resultado",
        "resultados",
        "lab_result",
        "study_result",
        "consent",
        "informed_consent",
        "parent_guidance",
        "z_score",
        "percentile",
        "percentil",
        "symptom",
        "symptoms",
        "sintoma",
        "sintomas",
        "condition",
        "conditions",
        "condicion",
        "condiciones",
        "odontogram",
        "periodontogram",
    }
)

# Clinical stems also block composite keys like primary_diagnosis, icd10_code, clinical_reason.
_FORBIDDEN_CLINICAL_STEMS = (
    "diagnos",
    "icd10",
    "cie10",
    "allerg",
    "alerg",
    "medicat",
    "medicament",
    "vaccin",
    "vacun",
    "clinical",
    "clinica",
    "clinico",
    "symptom",
    "sintom",
    "consent",
    "guidance",
    "z_score",
    "percentil",
    "odontogram",
    "periodontogram",
    "lab_result",
    "study_result",
    "pathology",
    "patolog",
)

EPHEMERAL_SECRET_PARAM_KEYS = frozenset(
    {"grant_url", "grant_secret", "invitation_token"}
)


class ClinicalContentForbiddenError(ValueError):
    """Raised when clinical data or unsafe content is passed into outbound templates."""


class ForbiddenDocumentTypeError(ClinicalContentForbiddenError):
    """Raised when attempting to send a restricted document grant externally."""


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _clean_text(value: str, *, field: str) -> str:
    if _has_control_chars(value):
        raise ValueError(f"{field} contains control characters")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field} must not be empty")
    if len(cleaned) > MAX_TEMPLATE_PARAM_LENGTH:
        raise ValueError(f"{field} exceeds maximum template parameter length")
    return cleaned


def _validate_http_url(value: str, *, field: str) -> str:
    cleaned = _clean_text(value, field=field)
    parsed = urlparse(cleaned)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or any(ch.isspace() for ch in cleaned)
    ):
        raise ValueError(f"{field} must be a valid http(s) URL")
    return cleaned


def _is_forbidden_key(normalized_key: str) -> bool:
    if normalized_key in FORBIDDEN_TEMPLATE_PARAM_KEYS:
        return True
    return any(stem in normalized_key for stem in _FORBIDDEN_CLINICAL_STEMS)


def validate_administrative_params(params: Mapping[str, str]) -> dict[str, str]:
    """Validate template parameters contain only neutral administrative fields (CM-D07)."""
    validated: dict[str, str] = {}
    for raw_key, raw_value in params.items():
        key = raw_key.strip().lower()
        if not key:
            raise ValueError("Template parameter key must not be empty")
        if _is_forbidden_key(key):
            raise ClinicalContentForbiddenError(
                f"Clinical parameter '{key}' is forbidden in outbound messages"
            )
        cleaned = _clean_text(raw_value, field=key)
        if key in ("grant_url", "appointment_url"):
            cleaned = _validate_http_url(cleaned, field=key)
        validated[key] = cleaned
    return validated


def build_appointment_reminder_params(
    *,
    practice_display_name: str,
    starts_at_local: str,
    professional_name: str,
    service_name: str,
    location_name: str,
    location_address: str | None = None,
    appointment_url: str | None = None,
) -> dict[str, str]:
    params: dict[str, str] = {
        "practice_display_name": practice_display_name,
        "starts_at_local": starts_at_local,
        "professional_name": professional_name,
        "service_name": service_name,
        "location_name": location_name,
    }
    if location_address is not None:
        params["location_address"] = location_address
    if appointment_url is not None:
        params["appointment_url"] = appointment_url
    return validate_administrative_params(params)


def build_billing_grant_params(
    *,
    practice_display_name: str,
    grant_url: str,
    expires_at_local: str,
    amount_summary: str | None = None,
) -> dict[str, str]:
    params: dict[str, str] = {
        "practice_display_name": practice_display_name,
        "grant_url": grant_url,
        "expires_at_local": expires_at_local,
    }
    if amount_summary is not None:
        params["amount_summary"] = amount_summary
    return validate_administrative_params(params)


def build_document_grant_params(
    *,
    document_type: str,
    practice_display_name: str,
    grant_url: str,
    expires_at_local: str,
) -> dict[str, str]:
    """Allow only prescription and diagnostic_order grants (hard block on CON/guides/etc.)."""
    normalized_type = document_type.strip().lower()
    if normalized_type in FORBIDDEN_PATIENT_DOCUMENT_GRANT_TYPES:
        raise ForbiddenDocumentTypeError(
            f"Document type '{normalized_type}' cannot be sent via external communications"
        )
    if normalized_type not in ALLOWED_PATIENT_DOCUMENT_GRANT_TYPES:
        raise ForbiddenDocumentTypeError(
            f"Document type '{normalized_type}' is not allowed for patient grant delivery"
        )
    return validate_administrative_params(
        {
            "document_type": normalized_type,
            "practice_display_name": practice_display_name,
            "grant_url": grant_url,
            "expires_at_local": expires_at_local,
        }
    )


def build_neutral_follow_up_params(
    *,
    practice_display_name: str,
    neutral_booking_label: str,
    suggested_date_label: str,
    contact_hint: str,
) -> dict[str, str]:
    """Build neutral follow-up reminder using D43 closed label only."""
    return validate_administrative_params(
        {
            "practice_display_name": practice_display_name,
            "neutral_booking_label": neutral_booking_label,
            "suggested_date_label": suggested_date_label,
            "contact_hint": contact_hint,
        }
    )


def scrub_ephemeral_params(params: Mapping[str, str]) -> dict[str, str]:
    """Redact ephemeral secrets/links/tokens after a communication job finishes."""
    scrubbed: dict[str, str] = {}
    for key, value in params.items():
        lowered = key.strip().lower()
        if (
            lowered in EPHEMERAL_SECRET_PARAM_KEYS
            or "secret" in lowered
            or "token" in lowered
        ):
            scrubbed[key] = REDACTED_VALUE
        else:
            scrubbed[key] = value
    return scrubbed
