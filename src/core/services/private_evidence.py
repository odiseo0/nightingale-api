import hashlib
from dataclasses import dataclass

from src.core import Err, Ok, Result
from src.core.utils.evidence import SIGNATURES, detect_content_type


@dataclass(frozen=True, slots=True)
class EvidenceRejected:
    reason: str


def validate_capture(
    content: bytes, max_bytes: int
) -> Result[tuple[str, str], EvidenceRejected]:
    """Shared private-capture validation for subscriptions and billing (D24/D28):
    size bound, real signature and integrity digest. Bytes never enter the
    database, the journal or logs."""
    if len(content) == 0 or len(content) > max_bytes:
        return Err(EvidenceRejected("invalid_size"))

    content_type = detect_content_type(content)

    if content_type is None:
        return Err(EvidenceRejected("invalid_type"))

    return Ok((content_type, hashlib.sha256(content).hexdigest()))
