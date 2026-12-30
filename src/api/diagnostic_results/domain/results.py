import hashlib
import re
from decimal import Decimal
from typing import Literal, Self

from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from src.core.schema import BaseModel, PageQuery

ResultKind = Literal["numeric", "text"]


class DiagnosticReportResultFields(BaseModel):
    analyte_name: str = Field(min_length=1)
    result_kind: ResultKind
    value: Decimal | None = None
    text_value: str | None = Field(default=None, min_length=1)
    unit: str | None = Field(default=None, min_length=1)
    reference_low: Decimal | None = None
    reference_high: Decimal | None = None
    reference_text: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.result_kind is None:
            return self

        if self.result_kind == "numeric":
            if self.value is None or self.unit is None or self.text_value is not None:
                raise ValueError("El resultado numérico exige valor y unidad")
        elif self.text_value is None or self.value is not None or self.unit is not None:
            raise ValueError("El resultado textual exige texto sin valor ni unidad")

        has_interval = self.reference_low is not None or self.reference_high is not None
        if has_interval and self.reference_text is not None:
            raise ValueError("Una sola referencia por resultado")
        if (
            self.reference_low is not None
            and self.reference_high is not None
            and self.reference_high < self.reference_low
        ):
            raise ValueError("La referencia alta no puede ser menor")

        return self


class CorrectDiagnosticReportResultPayload(DiagnosticReportResultFields):
    result_id: UUID7


class AddDiagnosticReportResultPayload(DiagnosticReportResultFields):
    report_id: UUID7
    patient_id: UUID7


class UpdateDiagnosticReportResultPayload(DiagnosticReportResultFields):
    analyte_name: str | None = Field(default=None, min_length=1)
    result_kind: ResultKind | None = None
    correction_reason: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")
        return self


class InvalidateDiagnosticReportResultPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


class DiagnosticReportResultQuery(PageQuery):
    record_status: Literal["valid", "entered-in-error"] | None = None


class DiagnosticReportResultResponse(DiagnosticReportResultFields):
    result_id: UUID7
    report_id: UUID7
    patient_id: UUID7
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class DiagnosticReportResultHistoryResponse(DiagnosticReportResultResponse):
    action: Literal["created", "updated", "invalidated"]
    actor_user_id: UUID7
    operation_id: UUID7
    changed_at: AwareDatetime


class ReportAttachmentResponse(BaseModel):
    attachment_id: UUID7
    patient_id: UUID7
    report_id: UUID7 | None
    file_name: str
    content_type: str
    byte_size: int = Field(ge=1)
    sha256: str = Field(min_length=64, max_length=64)
    uploaded_at: AwareDatetime
    record_status: Literal["valid", "entered-in-error"]
    correction_reason: str | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int

    model_config = ConfigDict(extra="forbid", validate_default=True)


AttachmentContentType = Literal[
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/tiff",
    "application/dicom",
    "text/plain",
]


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ReportAttachmentUploadInput(BaseModel):
    """Multipart metadata for binary diagnostic report attachment uploads (D66)."""

    attachment_id: UUID7
    report_id: UUID7 | None = None
    file_name: str = Field(min_length=1, max_length=255)
    content_type: AttachmentContentType
    sha256: str = Field(min_length=64, max_length=64)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("file_name")
    @classmethod
    def check_file_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or stripped in (".", ".."):
            raise ValueError("El nombre del archivo no puede estar vacío")
        if "/" in stripped or "\\" in stripped:
            raise ValueError("El nombre del archivo no puede contener separadores")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in stripped):
            raise ValueError("El nombre del archivo contiene caracteres no permitidos")
        return stripped

    @field_validator("sha256")
    @classmethod
    def normalize_sha256(cls, value: str) -> str:
        normalized = value.strip().lower()
        if _SHA256_RE.match(normalized) is None:
            raise ValueError("La huella SHA-256 debe tener 64 caracteres hexadecimales")
        return normalized


def validate_attachment_bytes(
    content: bytes,
    content_type: AttachmentContentType,
    expected_sha256: str,
    max_bytes: int,
) -> str | None:
    """Validate uploaded attachment bytes against size, digest and content type.

    Returns None when valid or a domain error code string on rejection.
    """
    if not content:
        return "VALIDATION_ERROR"
    if len(content) > max_bytes:
        return "ATTACHMENT_TOO_LARGE"
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        return "SHA256_MISMATCH"
    if content_type == "application/pdf":
        if not content.startswith(b"%PDF-"):
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "image/png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "image/jpeg":
        if not content.startswith(b"\xff\xd8\xff"):
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "image/webp":
        if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WEBP":
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "image/tiff":
        if not content.startswith((b"II*\x00", b"MM\x00*")):
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "application/dicom":
        if len(content) < 132 or content[128:132] != b"DICM":
            return "INVALID_ATTACHMENT_CONTENT"
    elif content_type == "text/plain":
        if b"\x00" in content:
            return "INVALID_ATTACHMENT_CONTENT"
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            return "INVALID_ATTACHMENT_CONTENT"
    return None


class InvalidateReportAttachmentPayload(BaseModel):
    correction_reason: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")


__all__ = [
    "AddDiagnosticReportResultPayload",
    "AttachmentContentType",
    "CorrectDiagnosticReportResultPayload",
    "DiagnosticReportResultFields",
    "DiagnosticReportResultHistoryResponse",
    "DiagnosticReportResultQuery",
    "DiagnosticReportResultResponse",
    "InvalidateDiagnosticReportResultPayload",
    "InvalidateReportAttachmentPayload",
    "ReportAttachmentResponse",
    "ReportAttachmentUploadInput",
    "ResultKind",
    "UpdateDiagnosticReportResultPayload",
    "validate_attachment_bytes",
]
