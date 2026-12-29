import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

from pydantic import ValidationError

from src.api.accounts.domain.errors import AccountRuleError
from src.api.patients.application.patients_cases import (
    apply_patient_operation,
    patient_identifier_label,
    profile_satisfies,
)
from src.api.patients.domain.contacts import (
    ContactData,
    ContactPatch,
    RelationshipData,
    RelationshipPatch,
)
from src.api.patients.domain.patients import (
    AddPatientIdentifierPayload,
    IdentifierInput,
    PatientCompletionPayload,
    PatientFields,
    PatientIdentifierResponse,
    PatientPatch,
    PatientProfileResponse,
    PatientQuery,
    RegisterPatientPayload,
)
from src.core import Ok
from src.core.utils.utils import Empty


class PatientSchemaTests(unittest.TestCase):
    def test_minor_boundary_uses_the_local_calendar_and_keeps_leap_day(self):
        profile = PatientProfileResponse.model_construct(birth_date=date(2010, 1, 1))
        self.assertTrue(profile.is_minor_on(date(2027, 12, 31)))
        self.assertFalse(profile.is_minor_on(date(2028, 1, 1)))
        profile.birth_date = date(2012, 2, 29)
        self.assertTrue(profile.is_minor_on(date(2030, 2, 28)))
        self.assertFalse(profile.is_minor_on(date(2030, 3, 1)))

    def test_completion_and_added_documents_do_not_claim_verification(self):
        self.assertEqual(
            PatientCompletionPayload(completion_status="complete").completion_status,
            "complete",
        )
        for extra in (
            {"verificationStatus": "verified"},
            {"verifiedAt": "2026-10-26T00:00:00Z"},
            {"issuingCountry": "ZZ"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                AddPatientIdentifierPayload.model_validate(
                    {
                        "patientId": str(uuid7()),
                        "documentType": "passport",
                        "documentNumber": "FICT-001",
                        **extra,
                    }
                )

    def test_calendar_dates_and_instants_do_not_coerce_numeric_times(self):
        for value in ("20261026", "2026-10-26T00:00:00Z", "1792962000"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                PatientFields(birth_date=value)
        for value in (True, 1792962000, "1792962000"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                RelationshipData(relationship_kind="other", valid_from=value)
        data = RelationshipData(
            relationship_kind="other", valid_from="2026-01-01T00:00:00-04:00"
        )
        self.assertIsInstance(data.model_dump()["valid_from"], datetime)
        self.assertEqual(
            data.model_dump(mode="json")["valid_from"], "2026-01-01T04:00:00Z"
        )

    def test_contact_patches_preserve_required_name_and_document_sets(self):
        for payload in (
            {"fullName": "Fixture", "documentNumber": "ALONE"},
            {"fullName": "Fixture", "phoneCode": "+58"},
            {"fullName": "Fixture", "accountId": str(uuid7())},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                ContactData.model_validate(payload)
        for payload in ({}, {"fullName": None}, {"phone": None}):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                ContactPatch.model_validate(payload)

    def test_relationship_does_not_accept_verification_or_invalid_ranges(self):
        payload = {"relationshipKind": "guardian", "validFrom": "2026-01-01T00:00:00Z"}
        self.assertFalse(
            RelationshipData.model_validate(payload).is_responsible_contact
        )
        for extra in (
            {"representationStatus": "verified"},
            {"verifiedByUserId": str(uuid7())},
            {"isResponsibleContact": 1},
            {"validUntil": "2025-01-01T00:00:00Z"},
            {"validFrom": "2026-01-01T00:00:00"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                RelationshipData.model_validate({**payload, **extra})
        with self.assertRaises(ValidationError):
            RelationshipPatch(valid_from=None)

    def test_draft_can_be_empty_but_cannot_claim_identity_or_completion(self):
        self.assertIsNone(RegisterPatientPayload().full_name)
        for payload in (
            {"patientId": str(uuid7())},
            {"completionStatus": "complete"},
            {"status": "inactive"},
            {"birthDate": True},
            {"birthDate": 0},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                RegisterPatientPayload.model_validate(payload)

    def test_patch_preserves_absence_and_allows_explicit_nulls(self):
        patch = PatientPatch.model_validate({"fullName": None})
        self.assertEqual(
            patch.model_dump(by_alias=True, exclude_unset=True), {"fullName": None}
        )
        for payload in (
            {},
            {"fullName": "  "},
            {"phone": None},
            {"phoneCode": None},
            {"version": 2},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                PatientPatch.model_validate(payload)

    def test_phone_structure_and_significant_zeros(self):
        number = PatientFields(phone_code="+39", phone="0212345678")
        self.assertEqual(number.phone, "0212345678")
        normalized = PatientFields(phone_code="+58", phone="04120000000")
        self.assertEqual(normalized.phone, "4120000000")
        for payload in (
            {"phoneCode": "+58"},
            {"phoneCode": "+999", "phone": "1234567890"},
            {"phoneCode": "+58", "phone": "1"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                PatientFields.model_validate(payload)

    def test_documents_keep_text_and_do_not_accept_verification(self):
        payload = {
            "id": str(uuid7()),
            "documentType": "passport",
            "documentNumber": "  AB-00001  ",
        }
        item = IdentifierInput.model_validate(payload)
        self.assertEqual(item.document_number, "AB-00001")
        self.assertEqual(item.issuing_country, "VE")
        for extra in (
            {"issuingCountry": "ZZ"},
            {"verificationStatus": "verified"},
            {"verifiedAt": "2026-10-26T00:00:00Z"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                IdentifierInput.model_validate({**payload, **extra})
        with self.assertRaises(ValidationError):
            RegisterPatientPayload(identifiers=[item, item])

    def test_query_uses_public_aliases_and_bounds(self):
        self.assertEqual(
            PatientQuery.model_validate(
                {"completionStatus": "draft"}
            ).completion_status,
            "draft",
        )
        for payload in ({"page": 0}, {"shows": 501}, {"q": " "}, {"cursor": "retired"}):
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                PatientQuery.model_validate(payload)

    def test_venezuelan_document_types_preserve_leading_zeros(self):
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        for doc_type, raw_number in (
            ("school_id", "  118202600123  "),
            ("birth_certificate", "  00045-2026  "),
        ):
            item = IdentifierInput.model_validate(
                {
                    "id": str(uuid7()),
                    "documentType": doc_type,
                    "documentNumber": raw_number,
                }
            )
            self.assertEqual(item.document_type, doc_type)
            self.assertEqual(item.document_number, raw_number.strip())
            added = AddPatientIdentifierPayload.model_validate(
                {
                    "patientId": str(uuid7()),
                    "documentType": doc_type,
                    "documentNumber": raw_number,
                }
            )
            self.assertEqual(added.document_type, doc_type)
            response = PatientIdentifierResponse(
                id=item.id,
                patient_id=added.patient_id,
                issuing_country="VE",
                document_type=doc_type,
                document_number=raw_number.strip(),
                verification_status="declared",
                created_at=now,
                updated_at=now,
                version=1,
            )
            dumped = response.model_dump(mode="json", by_alias=True)
            self.assertEqual(dumped["documentType"], doc_type)
            self.assertEqual(dumped["documentNumber"], raw_number.strip())

    def test_home_address_and_readonly_medical_record_number(self):
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        created = RegisterPatientPayload.model_validate(
            {"fullName": "Niña Prueba", "homeAddress": "Av. Principal, Caracas"}
        )
        self.assertEqual(created.home_address, "Av. Principal, Caracas")
        cleared = PatientPatch.model_validate({"homeAddress": None})
        self.assertEqual(
            cleared.model_dump(by_alias=True, exclude_unset=True), {"homeAddress": None}
        )
        for bad in (
            {"homeAddress": "   "},
            {"homeAddress": "A" * 501},
            {"medicalRecordNumber": "HC-000001"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                RegisterPatientPayload.model_validate(bad)
            with self.subTest(patch_bad=bad), self.assertRaises(ValidationError):
                PatientPatch.model_validate(bad)
        for mrn in (None, "HC-000001"):
            profile = PatientProfileResponse(
                account_id=uuid7(),
                patient_id=uuid7(),
                full_name="Niña Prueba",
                birth_date=date(2020, 5, 10),
                phone_code=None,
                phone=None,
                home_address="Av. Principal, Caracas",
                medical_record_number=mrn,
                identification_basis="own_document",
                completion_status="draft",
                status="active",
                created_at=now,
                updated_at=now,
                version=1,
            )
            dumped = profile.model_dump(mode="json", by_alias=True)
            self.assertEqual(dumped["homeAddress"], "Av. Principal, Caracas")
            self.assertEqual(dumped["medicalRecordNumber"], mrn)


class PatientVenezuelanRuleTests(unittest.IsolatedAsyncioTestCase):
    def _context(self) -> SimpleNamespace:
        return SimpleNamespace(
            account=SimpleNamespace(
                id=uuid7(), status="active", time_zone="America/Caracas"
            ),
            actor=SimpleNamespace(user_id=uuid7()),
        )

    def _profile(
        self, *, birth_date: date, phone: str | None = "4121234567"
    ) -> PatientProfileResponse:
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        return PatientProfileResponse(
            account_id=uuid7(),
            patient_id=uuid7(),
            full_name="Paciente VE",
            birth_date=birth_date,
            phone_code="+58" if phone else None,
            phone=phone,
            home_address="Urbanización Los Palos Grandes",
            medical_record_number="HC-000001",
            identification_basis="own_document",
            completion_status="complete",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )

    def _responsible_pair(self) -> list[tuple[SimpleNamespace, SimpleNamespace]]:
        rel = SimpleNamespace(
            contact_person_id=uuid7(),
            status="active",
            is_responsible_contact=True,
            valid_from=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
            valid_until=None,
        )
        contact = SimpleNamespace(
            id=rel.contact_person_id,
            status="active",
            phone_code="+58",
            phone="4140000000",
        )
        return [(rel, contact)]

    async def test_register_patient_assigns_mrn_and_emits_ve_fields(self):
        ctx = self._context()
        patient_id = uuid7()
        now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
        payload = RegisterPatientPayload.model_validate(
            {
                "fullName": "Mateo Prueba",
                "birthDate": "2022-03-14",
                "homeAddress": "Calle 2, Chacao",
                "identificationBasis": "minor_without_document",
            }
        )

        async def _fake_create_profile(_db, values, *, commit=True):
            self.assertFalse(commit)
            return SimpleNamespace(
                account_id=values["account_id"],
                patient_id=values["patient_id"],
                full_name=values["full_name"],
                birth_date=values["birth_date"],
                phone_code=values.get("phone_code"),
                phone=values.get("phone"),
                home_address=values.get("home_address"),
                medical_record_number=values.get("medical_record_number"),
                identification_basis=values.get("identification_basis"),
                completion_status=values["completion_status"],
                status=values["status"],
                created_at=values["date_added"],
                updated_at=values["date_updated"],
                version=values["version"],
            )

        mrn_mock = AsyncMock(return_value="HC-000007")
        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_today",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.available_ids",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.reserve_id",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_mrn_sequences.next_medical_record_number",
                new=mrn_mock,
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.create_profile",
                new=AsyncMock(side_effect=_fake_create_profile),
            ),
        ):
            result = await apply_patient_operation(
                AsyncMock(), ctx, "RegisterPatient", patient_id, 0, payload, uuid7()
            )

        self.assertIsInstance(result, Ok)
        assert isinstance(result, Ok)
        assert isinstance(result.value.state, PatientProfileResponse)
        mrn_mock.assert_awaited_once()
        self.assertEqual(result.value.state.medical_record_number, "HC-000007")
        self.assertEqual(result.value.state.home_address, "Calle 2, Chacao")
        assert isinstance(result.value.changes[0].state, PatientProfileResponse)
        emitted = result.value.changes[0].state.model_dump(mode="json", by_alias=True)
        self.assertEqual(emitted["medicalRecordNumber"], "HC-000007")
        self.assertEqual(emitted["homeAddress"], "Calle 2, Chacao")

    async def test_lopnna_minor_under_18_requires_responsible_even_with_own_document_and_phone(
        self,
    ):
        ctx = self._context()
        instant = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
        minor = self._profile(birth_date=date(2014, 5, 1), phone="4121234567")
        adult_boundary = self._profile(
            birth_date=date(2008, 12, 21), phone="4121234567"
        )

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[]),
            ),
        ):
            self.assertFalse(await profile_satisfies(AsyncMock(), ctx, minor, instant))
            self.assertTrue(
                await profile_satisfies(AsyncMock(), ctx, adult_boundary, instant)
            )

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=True),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=self._responsible_pair()),
            ),
        ):
            self.assertTrue(await profile_satisfies(AsyncMock(), ctx, minor, instant))

    async def test_patient_identifier_label_formats_all_four_ve_document_types(self):
        cases = (
            ("national_id", "20123456", "CI 20123456"),
            ("passport", "P-00123", "Pasaporte P-00123"),
            ("school_id", "118202600123", "Cédula Escolar 118202600123"),
            ("birth_certificate", "00045-2026", "Partida de Nacimiento 00045-2026"),
        )
        for doc_type, number, expected in cases:
            row = SimpleNamespace(
                id=uuid7(),
                document_type=doc_type,
                document_number=number,
                verification_status="declared",
            )
            with patch(
                "src.api.patients.application.patients_cases.dao_identifiers.page",
                new=AsyncMock(return_value=([row], 1)),
            ):
                label, valid = await patient_identifier_label(AsyncMock(), uuid7())
            self.assertTrue(valid)
            self.assertEqual(label, expected)

    async def test_inactivating_last_responsible_contact_of_minor_returns_completeness_conflict(
        self,
    ):
        from src.api.patients.application.contacts_cases import apply_contact_operation
        from src.api.patients.domain.patients import PatientStatusPayload
        from src.core import Err

        ctx = self._context()
        now = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
        minor_row = SimpleNamespace(
            account_id=ctx.account.id,
            patient_id=uuid7(),
            full_name="Menor VE",
            birth_date=date(2014, 5, 1),
            phone_code="+58",
            phone="4121234567",
            home_address="Caracas",
            medical_record_number="HC-000010",
            identification_basis="own_document",
            completion_status="complete",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        contact_id = uuid7()
        rel_row = SimpleNamespace(
            account_id=ctx.account.id,
            patient_id=minor_row.patient_id,
            contact_person_id=contact_id,
            relationship_kind="mother",
            is_responsible_contact=True,
            representation_status="unverified",
            verified_at=None,
            verified_by_user_id=None,
            valid_from=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
            valid_until=None,
            status="active",
            version=1,
        )
        contact_row = SimpleNamespace(
            id=contact_id,
            account_id=ctx.account.id,
            full_name="Madre VE",
            phone_code="+58",
            phone="4140000000",
            issuing_country=None,
            document_type=None,
            document_number=None,
            status="active",
            version=1,
        )
        payload = PatientStatusPayload(status="inactive")

        with (
            patch(
                "src.api.patients.application.contacts_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=minor_row),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_contacts.get_by",
                new=AsyncMock(return_value=contact_row),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_relationships.get_by",
                new=AsyncMock(return_value=rel_row),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_patients.server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[(rel_row, contact_row)]),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=True),
            ),
        ):
            res_rel = await apply_contact_operation(
                AsyncMock(),
                ctx,
                "SetPatientContactRelationshipStatus",
                {"patientId": minor_row.patient_id, "contactPersonId": contact_id},
                1,
                payload,
            )
        self.assertIsInstance(res_rel, Err)
        assert isinstance(res_rel, Err)
        assert isinstance(res_rel.error, AccountRuleError)
        self.assertEqual(res_rel.error.code, "COMPLETENESS_CONFLICT")

        with (
            patch(
                "src.api.patients.application.contacts_cases.dao_contacts.get_by",
                new=AsyncMock(return_value=contact_row),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_patients.server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.patients.application.contacts_cases.dao_profiles.complete_for_contact",
                new=AsyncMock(return_value=[minor_row]),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[(rel_row, contact_row)]),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=True),
            ),
        ):
            res_contact = await apply_contact_operation(
                AsyncMock(),
                ctx,
                "SetContactPersonStatus",
                contact_id,
                1,
                payload,
            )
        self.assertIsInstance(res_contact, Err)
        assert isinstance(res_contact, Err)
        assert isinstance(res_contact.error, AccountRuleError)
        self.assertEqual(res_contact.error.code, "COMPLETENESS_CONFLICT")

    async def test_updating_complete_patient_birthdate_to_minor_without_responsible_conflicts(
        self,
    ):
        from src.core import Err

        ctx = self._context()
        now = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
        adult_row = SimpleNamespace(
            account_id=ctx.account.id,
            patient_id=uuid7(),
            full_name="Paciente Completo",
            birth_date=date(2000, 1, 1),
            phone_code="+58",
            phone="4121234567",
            home_address="Caracas",
            medical_record_number="HC-000011",
            identification_basis="own_document",
            completion_status="complete",
            status="active",
            created_at=now,
            updated_at=now,
            version=1,
        )
        patch_payload = PatientPatch.model_validate({"birthDate": "2014-05-01"})

        with (
            patch(
                "src.api.patients.application.patients_cases.dao_profiles.get_by",
                new=AsyncMock(return_value=adult_row),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_today",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.local_date",
                new=AsyncMock(return_value=date(2026, 12, 21)),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_patients.server_time",
                new=AsyncMock(return_value=now),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_relationships.candidates",
                new=AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.patients.application.patients_cases.dao_identifiers.has_document",
                new=AsyncMock(return_value=True),
            ),
        ):
            res = await apply_patient_operation(
                AsyncMock(),
                ctx,
                "UpdatePatientProfile",
                adult_row.patient_id,
                1,
                patch_payload,
                uuid7(),
            )
        self.assertIsInstance(res, Err)
        assert isinstance(res, Err)
        assert isinstance(res.error, AccountRuleError)
        self.assertEqual(res.error.code, "COMPLETENESS_CONFLICT")

    def test_mrn_sequence_orm_upsert_and_migration_20261221_01_invariants(self):
        from pathlib import Path

        from sqlalchemy.dialects import postgresql
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        from src.api.patients.repository.models import AccountMedicalRecordSequence
        from src.core.db.model import UpdatedDate

        self.assertTrue(issubclass(AccountMedicalRecordSequence, UpdatedDate))
        updated_col = AccountMedicalRecordSequence.__table__.columns["updated_at"]
        self.assertIsNotNone(updated_col.server_default)
        now = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
        stmt = (
            pg_insert(AccountMedicalRecordSequence)
            .values(account_id=uuid7(), last_value=1, date_updated=now)
            .on_conflict_do_update(
                index_elements=[AccountMedicalRecordSequence.account_id],
                set_={
                    "last_value": AccountMedicalRecordSequence.last_value + 1,
                    "updated_at": now,
                },
            )
            .returning(AccountMedicalRecordSequence.last_value)
        )
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.assertIn("INSERT INTO account_medical_record_sequences", sql)
        self.assertIn("updated_at", sql)
        self.assertIn("ON CONFLICT (account_id) DO UPDATE", sql)
        self.assertIn("RETURNING account_medical_record_sequences.last_value", sql)

        migration_src = (
            Path(__file__).resolve().parents[1]
            / "migrations/versions/20261221_01_patients_ve_legal_fields.py"
        ).read_text(encoding="utf-8")
        for token in (
            "ck_patient_identifiers_document_type",
            "uq_account_patients_mrn",
            "account_medical_record_sequences",
            "Medical record number is immutable",
            "(minor AND NOT responsible)",
        ):
            self.assertIn(token, migration_src)
