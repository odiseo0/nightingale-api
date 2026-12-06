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

    pass
