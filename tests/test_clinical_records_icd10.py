import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from httpx import ASGITransport, AsyncClient

from src.api.accounts.domain.accounts import AccountContext, ClinicalPermissions
from src.api.accounts.domain.errors import AccountNotFound
from src.api.authorization.domain.authorization import AuthenticatedActor
from src.api.authorization.domain.errors import InvalidCredential
from src.api.clinical_records.application.icd10_cases import search_icd10
from src.api.clinical_records.domain.icd10 import (
    ICD10_CODE_PATTERN,
    ICD10_DATASET_SHA256,
    ICD10_MANIFEST_PATH,
    Icd10Query,
    _load_icd10_catalog_from_paths,
    load_icd10_catalog,
    lookup_icd10_code,
    search_icd10_catalog,
)
from src.application import app
from src.core import Err, Ok
from src.core.db import get_db


def _make_context(
    *,
    account_id=None,
    status: str = "active",
    owner: bool = False,
    conditions: str = "none",
    encounters: str = "none",
) -> AccountContext:
    return AccountContext(
        actor=AuthenticatedActor(user_id=uuid7(), device_id=uuid7(), token_id=uuid7()),
        account=SimpleNamespace(
            id=account_id or uuid7(),
            time_zone="America/Caracas",
            status=status,
            enabled_specialty_modules=[],
        ),
        device_status="active",
        owner=owner,
        clinical_permissions=ClinicalPermissions(
            conditions=conditions,
            encounters=encounters,
        ),
    )


class ClinicalRecordsIcd10Tests(unittest.IsolatedAsyncioTestCase):
    def test_catalog_integrity_and_dgis_metadata(self):
        catalog = load_icd10_catalog()
        self.assertEqual(catalog.sha256, ICD10_DATASET_SHA256)
        self.assertGreaterEqual(len(catalog.entries), 10_000)
        self.assertLessEqual(len(catalog.entries), 16_000)

        manifest = json.loads(ICD10_MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sha256"], ICD10_DATASET_SHA256)
        self.assertEqual(manifest["entryCount"], len(catalog.entries))
        self.assertEqual(manifest["source"]["license"], "Términos de Libre Uso MX")
        self.assertIn("DGIS", manifest["source"]["authority"])

        seen: set[str] = set()
        for entry in catalog.entries:
            self.assertRegex(entry.code, ICD10_CODE_PATTERN)
            self.assertLessEqual(len(entry.code), 5)
            self.assertNotIn(entry.code, seen)
            seen.add(entry.code)
            self.assertTrue(entry.display.strip())

    def test_catalog_rejects_sha256_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            bad_dataset = tmp_dir / "icd10_dataset.json"
            bad_dataset.write_text(
                '{"catalogVersion":"bad","entries":[]}', encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                _load_icd10_catalog_from_paths(
                    bad_dataset, ICD10_MANIFEST_PATH, ICD10_DATASET_SHA256
                )

    def test_search_by_code_prefix_and_spanish_text_normalization(self):
        exact = lookup_icd10_code("i10")
        self.assertIsNotNone(exact)
        assert exact is not None
        self.assertEqual(exact.code, "I10")
        self.assertIn("HIPERTENSI", exact.display.upper())

        e11_items, e11_total = search_icd10_catalog("E11", page=1, shows=20)
        self.assertGreater(e11_total, 1)
        self.assertEqual(e11_items[0].code, "E11")
        self.assertTrue(all(item.code.startswith("E11") for item in e11_items))

        ht_plain, ht_total = search_icd10_catalog("hipertension", page=1, shows=10)
        ht_accent, ht_accent_total = search_icd10_catalog(
            "HIPERTENSIÓN", page=1, shows=10
        )
        self.assertGreater(ht_total, 0)
        self.assertEqual(ht_total, ht_accent_total)
        self.assertEqual([i.code for i in ht_plain], [i.code for i in ht_accent])
        self.assertTrue(any(i.code == "I10" for i in ht_plain))

        far_items, far_total = search_icd10_catalog(
            "faringitis aguda", page=1, shows=10
        )
        self.assertGreater(far_total, 0)
        self.assertTrue(any(i.code.startswith("J02") for i in far_items))

        page1, total1 = search_icd10_catalog(None, page=1, shows=5)
        page2, total2 = search_icd10_catalog(None, page=2, shows=5)
        self.assertEqual(total1, total2)
        self.assertEqual(len(page1), 5)
        self.assertEqual(len(page2), 5)
        self.assertNotEqual([i.code for i in page1], [i.code for i in page2])

    async def test_application_use_case_permissions(self):
        class _NoopTx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *args):
                return False

        account_id = uuid7()
        fake_db = object()

        with (
            patch(
                "src.api.clinical_records.application.icd10_cases.transaction",
                new=lambda *_a: _NoopTx(),
            ),
            patch(
                "src.api.clinical_records.application.icd10_cases.authenticate",
                new=AsyncMock(return_value=Err(InvalidCredential())),
            ),
        ):
            res = await search_icd10(fake_db, None, account_id, Icd10Query(q="I10"))
            self.assertIsInstance(res, Err)
            assert isinstance(res, Err)
            self.assertIsInstance(res.error, InvalidCredential)

        for perm_kwargs in ({"conditions": "read"}, {"encounters": "read"}):
            ctx = _make_context(account_id=account_id, **perm_kwargs)
            with (
                patch(
                    "src.api.clinical_records.application.icd10_cases.transaction",
                    new=lambda *_a: _NoopTx(),
                ),
                patch(
                    "src.api.clinical_records.application.icd10_cases.authenticate",
                    new=AsyncMock(return_value=Ok(ctx.actor)),
                ),
                patch(
                    "src.api.clinical_records.application.icd10_cases.account_context",
                    new=AsyncMock(return_value=Ok(ctx)),
                ),
            ):
                res = await search_icd10(
                    fake_db, "tok", account_id, Icd10Query(q="I10")
                )
                self.assertIsInstance(res, Ok)
                assert isinstance(res, Ok)
                self.assertEqual(res.value.items[0].code, "I10")

        for denied_ctx in (
            _make_context(account_id=account_id, conditions="none", encounters="none"),
            _make_context(account_id=account_id, status="suspended", conditions="read"),
        ):
            with (
                patch(
                    "src.api.clinical_records.application.icd10_cases.transaction",
                    new=lambda *_a: _NoopTx(),
                ),
                patch(
                    "src.api.clinical_records.application.icd10_cases.authenticate",
                    new=AsyncMock(return_value=Ok(denied_ctx.actor)),
                ),
                patch(
                    "src.api.clinical_records.application.icd10_cases.account_context",
                    new=AsyncMock(return_value=Ok(denied_ctx)),
                ),
            ):
                res = await search_icd10(
                    fake_db, "tok", account_id, Icd10Query(q="I10")
                )
                self.assertIsInstance(res, Err)

    async def test_http_endpoint_auth_and_query_probe(self):
        class _NoopTx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *args):
                return False

        account_id = uuid7()

        async def override_get_db():
            yield object()

        app.dependency_overrides[get_db] = override_get_db
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                with (
                    patch(
                        "src.api.clinical_records.application.icd10_cases.transaction",
                        new=lambda *_a: _NoopTx(),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.authenticate",
                        new=AsyncMock(return_value=Err(InvalidCredential())),
                    ),
                ):
                    r401 = await client.get(
                        f"/v1/accounts/{account_id}/clinical/icd10?q=hipertension"
                    )
                    self.assertEqual(r401.status_code, 401)

                ctx_ok = _make_context(account_id=account_id, conditions="read")
                with (
                    patch(
                        "src.api.clinical_records.application.icd10_cases.transaction",
                        new=lambda *_a: _NoopTx(),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.authenticate",
                        new=AsyncMock(return_value=Ok(ctx_ok.actor)),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.account_context",
                        new=AsyncMock(return_value=Ok(ctx_ok)),
                    ),
                ):
                    r200 = await client.get(
                        f"/v1/accounts/{account_id}/clinical/icd10?q=hipertension&page=1&shows=10",
                        headers={"Authorization": "Bearer test-token"},
                    )
                    self.assertEqual(r200.status_code, 200)
                    body = r200.json()
                    self.assertGreater(body["total"], 0)
                    self.assertTrue(
                        any(item["code"] == "I10" for item in body["items"])
                    )
                    for item in body["items"]:
                        self.assertRegex(item["code"], ICD10_CODE_PATTERN)

                    r422 = await client.get(
                        f"/v1/accounts/{account_id}/clinical/icd10?unknown=1",
                        headers={"Authorization": "Bearer test-token"},
                    )
                    self.assertEqual(r422.status_code, 422)

                ctx_denied = _make_context(
                    account_id=account_id, conditions="none", encounters="none"
                )
                with (
                    patch(
                        "src.api.clinical_records.application.icd10_cases.transaction",
                        new=lambda *_a: _NoopTx(),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.authenticate",
                        new=AsyncMock(return_value=Ok(ctx_denied.actor)),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.account_context",
                        new=AsyncMock(return_value=Ok(ctx_denied)),
                    ),
                ):
                    r403 = await client.get(
                        f"/v1/accounts/{account_id}/clinical/icd10?q=I10",
                        headers={"Authorization": "Bearer test-token"},
                    )
                    self.assertEqual(r403.status_code, 403)

                with (
                    patch(
                        "src.api.clinical_records.application.icd10_cases.transaction",
                        new=lambda *_a: _NoopTx(),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.authenticate",
                        new=AsyncMock(return_value=Ok(ctx_ok.actor)),
                    ),
                    patch(
                        "src.api.clinical_records.application.icd10_cases.account_context",
                        new=AsyncMock(return_value=Err(AccountNotFound(account_id))),
                    ),
                ):
                    r404 = await client.get(
                        f"/v1/accounts/{account_id}/clinical/icd10?q=I10",
                        headers={"Authorization": "Bearer test-token"},
                    )
                    self.assertEqual(r404.status_code, 404)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
