import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import Field

from src.core.schema import BaseModel, PageQuery

ICD10_CODE_PATTERN = re.compile(r"^[A-Z][0-9]{2}(\.[0-9])?$")
ICD10_DATASET_SHA256 = (
    "f8fe760f6f1e73029527832fee73b1f24162d6f48841d19485545efc4669da33"
)
_DOMAIN_DIR = Path(__file__).resolve().parent
ICD10_DATASET_PATH = _DOMAIN_DIR / "icd10_dataset.json"
ICD10_MANIFEST_PATH = _DOMAIN_DIR / "icd10_manifest.json"


class Icd10Query(PageQuery):
    q: str | None = Field(default=None, max_length=120)


class Icd10EntryResponse(BaseModel):
    code: str
    display: str


@dataclass(frozen=True, slots=True)
class Icd10CatalogEntry:
    code: str
    code_compact: str
    display: str
    normalized_display: str


@dataclass(frozen=True, slots=True)
class Icd10Catalog:
    entries: tuple[Icd10CatalogEntry, ...]
    by_code: dict[str, Icd10CatalogEntry]
    sha256: str
    catalog_version: str


def normalize_icd10_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.casefold().split())


def normalize_icd10_code(value: str) -> str:
    return "".join(value.strip().upper().split())


def _load_icd10_catalog_from_paths(
    dataset_path: Path,
    manifest_path: Path,
    expected_sha256: str,
) -> Icd10Catalog:
    raw_dataset = dataset_path.read_bytes()
    normalized_dataset = raw_dataset.replace(b"\r\n", b"\n")
    actual_sha256 = hashlib.sha256(normalized_dataset).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ValueError(
            f"El catálogo CIE-10 falló la verificación SHA-256: esperado {expected_sha256}, obtenido {actual_sha256}"
        )

    manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
    if manifest.get("sha256") != expected_sha256:
        raise ValueError(
            "El manifiesto CIE-10 no coincide con el hash SHA-256 esperado"
        )
    if manifest.get("filename") != dataset_path.name:
        raise ValueError(
            "El manifiesto CIE-10 no corresponde al archivo de catálogo esperado"
        )

    payload = json.loads(normalized_dataset.decode("utf-8"))
    raw_entries = payload.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("El catálogo CIE-10 no contiene una lista válida de entradas")  # noqa: TRY004

    entries: list[Icd10CatalogEntry] = []
    by_code: dict[str, Icd10CatalogEntry] = {}
    for item in raw_entries:
        if not isinstance(item, dict):
            raise ValueError("Entrada inválida en el catálogo CIE-10")  # noqa: TRY004
        code = item.get("code")
        display = item.get("display")
        if not isinstance(code, str) or not ICD10_CODE_PATTERN.fullmatch(code):
            raise ValueError(f"Código CIE-10 inválido en el catálogo: {code!r}")
        if not isinstance(display, str) or not display.strip():
            raise ValueError(f"Descripción CIE-10 vacía para el código {code}")
        if code in by_code:
            raise ValueError(f"Código CIE-10 duplicado en el catálogo: {code}")

        entry = Icd10CatalogEntry(
            code=code,
            code_compact=code.replace(".", ""),
            display=display,
            normalized_display=normalize_icd10_text(display),
        )
        entries.append(entry)
        by_code[code] = entry

    if manifest.get("entryCount") != len(entries):
        raise ValueError("El conteo de entradas del manifiesto CIE-10 no coincide")

    catalog_version = payload.get("catalogVersion")
    if not isinstance(catalog_version, str) or not catalog_version:
        raise ValueError("El catálogo CIE-10 no declara catalogVersion")

    return Icd10Catalog(
        entries=tuple(entries),
        by_code=by_code,
        sha256=actual_sha256,
        catalog_version=catalog_version,
    )


@lru_cache(maxsize=1)
def load_icd10_catalog() -> Icd10Catalog:
    return _load_icd10_catalog_from_paths(
        ICD10_DATASET_PATH,
        ICD10_MANIFEST_PATH,
        ICD10_DATASET_SHA256,
    )


def lookup_icd10_code(code: str) -> Icd10EntryResponse | None:
    canonical = normalize_icd10_code(code)
    catalog = load_icd10_catalog()
    entry = catalog.by_code.get(canonical)
    if entry is None:
        return None
    return Icd10EntryResponse(code=entry.code, display=entry.display)


@lru_cache(maxsize=256)
def _search_icd10_cached(
    query: str | None,
    page: int,
    shows: int,
) -> tuple[tuple[Icd10EntryResponse, ...], int]:
    catalog = load_icd10_catalog()
    offset = (page - 1) * shows

    if query is None or not query.strip():
        slice_entries = catalog.entries[offset : offset + shows]
        return (
            tuple(
                Icd10EntryResponse(code=e.code, display=e.display)
                for e in slice_entries
            ),
            len(catalog.entries),
        )

    q_code = normalize_icd10_code(query)
    q_compact = q_code.replace(".", "")
    q_text = normalize_icd10_text(query)
    q_tokens = q_text.split()

    ranked: list[tuple[int, int, str, Icd10CatalogEntry]] = []
    for entry in catalog.entries:
        rank: int | None = None
        if entry.code == q_code or entry.code_compact == q_compact:
            rank = 0
        elif entry.code.startswith(q_code) or (
            q_compact and entry.code_compact.startswith(q_compact)
        ):
            rank = 1
        elif q_text and entry.normalized_display.startswith(q_text):
            rank = 2
        elif q_tokens and all(token in entry.normalized_display for token in q_tokens):
            rank = 3

        if rank is not None:
            ranked.append((rank, len(entry.code), entry.code, entry))

    ranked.sort(key=lambda item: (item[0], item[1], item[2]))
    total = len(ranked)
    page_items = tuple(
        Icd10EntryResponse(code=item[3].code, display=item[3].display)
        for item in ranked[offset : offset + shows]
    )
    return page_items, total


def search_icd10_catalog(
    query: str | None,
    page: int,
    shows: int,
) -> tuple[list[Icd10EntryResponse], int]:
    items, total = _search_icd10_cached(query, page, shows)
    return list(items), total


def normalize_icd10_update_changes(
    changes: dict[str, object],
    current_code: str | None,
    current_display: str | None,
) -> dict[str, object] | None:
    """Normalize ICD-10 update fields while preserving custom display on unchanged codes."""
    normalized = dict(changes)
    if "icd10_code" in normalized:
        code = normalized["icd10_code"]
        if code is None and "icd10_display" not in normalized:
            normalized["icd10_display"] = None
        elif (
            isinstance(code, str)
            and "icd10_display" not in normalized
            and (code != current_code or current_display is None)
        ):
            matched = lookup_icd10_code(code)
            if matched is not None:
                normalized["icd10_display"] = matched.display

    effective_code = normalized.get("icd10_code", current_code)
    effective_display = normalized.get("icd10_display", current_display)
    if (effective_code is None) != (effective_display is None):
        return None
    return normalized
