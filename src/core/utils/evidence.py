SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF-", "application/pdf"),
)


def detect_content_type(content: bytes) -> str | None:
    """Detect allowed evidence content types from file magic bytes."""
    for signature, content_type in SIGNATURES:
        if content.startswith(signature):
            return content_type

    return None
