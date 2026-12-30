from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ClinicalDocumentNotFound:
    pass


@dataclass(frozen=True, slots=True)
class ClinicalDocumentRuleError:
    code: str
    current_version: int | None = None


@dataclass(frozen=True, slots=True)
class DocumentGrantNotUsable:
    """Expired, revoked, foreign or action-less links fail uniformly (D28 / D30)."""


@dataclass(frozen=True, slots=True)
class DocumentStorageUnavailable:
    """Backing object storage is temporarily unavailable (never leaks endpoint/secrets)."""
