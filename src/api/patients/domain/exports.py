import csv
import io
from collections.abc import Sequence
from datetime import UTC, date, datetime

CSV_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r", "\n")

PATIENTS_CSV_HEADERS: tuple[str, ...] = (
    "patient_id",
    "medical_record_number",
    "full_name",
    "birth_date",
    "phone_code",
    "phone",
    "home_address",
    "status",
    "completion_status",
    "identification_basis",
    "identifiers",
    "created_at",
    "updated_at",
)


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection and serialize dates/times deterministically."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    if text and (
        text[0] in CSV_FORMULA_PREFIXES
        or ((stripped := text.lstrip(" ")) and stripped[0] in CSV_FORMULA_PREFIXES)
    ):
        return f"'{text}"
    return text


def format_csv_rows(rows: Sequence[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return buffer.getvalue()
