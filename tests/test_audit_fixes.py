import os
import unittest
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid7

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI",
    "postgresql+asyncpg://fixture:fictional@127.0.0.1:1/test",
)

from pydantic import ValidationError

from src.api.accounts.domain.accounts import BillingPermissions, ClinicalPermissions
from src.api.accounts.domain.errors import AccountObjectNotFound, AccountRuleError
from src.api.analytics.application.growth_cases import (
    read_growth,
    read_pediatric_vitals,
)
from src.api.authorization.domain.errors import AccessDenied
from src.api.billing.application.correction_cases import (
    PaymentAnnulmentRequest,
    annul_payment,
)
from src.api.billing.application.direct_payment_cases import (
    DirectPaymentRequest,
    IdempotencyConflictError,
    register_direct_payment,
)
from src.api.billing.application.projection_cases import snapshot_billing
from src.api.billing.application.review_cases import (
    BillingApprovalRequest,
    BillingRejectionRequest,
    ReportNotPendingError,
    VersionConflictError,
    approve_report,
    reject_report,
)
from src.api.clinical_documents.application.artifact_cases import (
    _copy_matches_document,
)
from src.api.clinical_documents.application.prescription_templates import (
    render_parent_guidance_pdf,
)
from src.api.clinical_documents.domain.documents import (
    AccountHeaderSnapshot,
    ClinicalDocumentResponse,
    PatientSnapshot,
    ProfessionalSnapshot,
)
from src.api.clinical_records.domain.pediatric_development import screening_score_valid
from src.api.diagnostic_results.application.report_cases import (
    AttachmentStorageUnavailableError,
    read_attachment,
)
from src.api.diagnostic_results.domain.results import (
    ReportAttachmentUploadInput,
    validate_attachment_bytes,
)
from src.api.specialties.domain.dental_sessions import (
    DentalLabOrderResponse,
    DentalSessionNoteResponse,
)
from src.api.specialties.domain.periodontogram import (
    PERIODONTAL_SITE_ORDER,
    DentalPeriodontalChartResponse,
    PeriodontalSiteResponse,
    PeriodontalToothResponse,
    summarize_periodontal_teeth,
)
from src.api.subscriptions.domain.subscriptions import (
    SeatUsageView,
    SubscriptionAdminProjection,
    SubscriptionProjection,
)
from src.api.sync.application.operations_cases import get_operation, submit_batch
from src.api.sync.domain.downloads import SyncChange, SyncItem
from src.api.sync.domain.operations import OperationBatch, OperationEnvelope
from src.application import PathAwareBodyLimitMiddleware
from src.core import Err, Ok
from src.core.constants import MAX_ATTACHMENT_BYTES, MAX_OPERATION_BYTES
from src.core.schema import BaseModel
from src.core.services import report_storage
from src.core.utils.utils import Empty


class _SampleInput(BaseModel):
    text: str
    nested: dict[str, object] | None = None


class AuditFixesTests(unittest.TestCase):
    def test_operation_state_accepts_subscription_and_dental_3b_3d_projections(self):
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()

        sub = SubscriptionProjection(
            plan_code="pro",
            status="active",
            current_period_ends_at=now,
            grace_ends_at=None,
            subscription_version=1,
            updated_at=now,
        )
        sub_admin = SubscriptionAdminProjection(
            plan_code="pro",
            status="active",
            current_period_ends_at=now,
            grace_ends_at=None,
            subscription_version=1,
            updated_at=now,
            seats=SeatUsageView(used=1, limit=5),
        )
        teeth = [
            PeriodontalToothResponse(
                tooth_fdi=16,
                is_missing=False,
                is_implant=False,
                mobility_grade=0,
                furcation_grade=0,
                note=None,
                sites=[
                    PeriodontalSiteResponse(
                        site_code=code,
                        probing_depth_mm=2,
                        gingival_margin_mm=0,
                        bleeding_on_probing=False,
                        suppuration=False,
                        plaque=False,
                        nic_mm=2,
                        is_active_pocket=False,
                    )
                    for code in PERIODONTAL_SITE_ORDER
                ],
            )
        ]
        chart = DentalPeriodontalChartResponse(
            chart_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            charted_at=now,
            notes=None,
            captured_at_local=now,
            teeth=teeth,
            summary=summarize_periodontal_teeth(teeth),
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        session_note = DentalSessionNoteResponse(
            session_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            care_plan_id=None,
            session_at=now,
            branch="general",
            teeth_fdi=[16],
            post_op_bite_precaution=False,
            post_op_extraction_care=False,
            post_op_white_diet=False,
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )
        lab_order = DentalLabOrderResponse(
            order_id=uuid7(),
            patient_id=patient_id,
            encounter_id=None,
            care_plan_id=None,
            appointment_id=None,
            laboratory_name="Lab Dental",
            work_type="Corona",
            teeth_fdi=[16],
            clinical_stage="structure_try_in",
            order_status="ordered",
            record_status="valid",
            correction_reason=None,
            created_at=now,
            updated_at=now,
            version=1,
        )

        for entity_type, key, model in (
            ("subscription", account_id, sub),
            ("subscription_admin", account_id, sub_admin),
            ("dental_periodontal_chart", model_id := uuid7(), chart),
            ("dental_session_note", model_id, session_note),
            ("dental_lab_order", model_id, lab_order),
        ):
            item = SyncItem(
                entity_type=entity_type,
                entity_key=key,
                entity_version=1,
                state=model,
            )
            change = SyncChange(
                entity_type=entity_type,
                entity_key=key,
                entity_version=1,
                change_kind="upsert",
                state=model,
            )
            self.assertEqual(item.entity_type, entity_type)
            self.assertEqual(change.entity_type, entity_type)

    def test_screening_score_valid_checks_instrument_limits(self):
        self.assertTrue(screening_score_valid("mchat_rf", Decimal(20)))
        self.assertFalse(screening_score_valid("mchat_rf", Decimal(25)))
        self.assertFalse(screening_score_valid("phq9a", Decimal(28)))
        self.assertTrue(screening_score_valid("asq3", Decimal(60)))

    def test_base_model_rejects_null_bytes(self):
        with self.assertRaises(ValidationError):
            _SampleInput(text="hola\x00mundo")
        with self.assertRaises(ValidationError):
            _SampleInput(text="ok", nested={"items": ["a", "b\x00c"]})

    def test_attachment_content_type_allowlist(self):
        valid = ReportAttachmentUploadInput(
            attachment_id=uuid7(),
            file_name="nota.txt",
            content_type="text/plain",
            sha256="a" * 64,
        )
        self.assertEqual(valid.content_type, "text/plain")
        for bad_mime in ("text/html", "image/svg+xml"):
            with self.assertRaises(ValidationError):
                ReportAttachmentUploadInput(
                    attachment_id=uuid7(),
                    file_name="bad.html",
                    content_type=bad_mime,
                    sha256="a" * 64,
                )

    def test_parent_guidance_artifact_match_and_pdf_render(self):
        self.assertTrue(_copy_matches_document("parent_guidance", "parent_guidance"))
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()
        professional_id = uuid7()
        user_id = uuid7()
        doc = ClinicalDocumentResponse(
            id=uuid7(),
            account_id=account_id,
            patient_id=patient_id,
            document_type="parent_guidance",
            status="issued",
            professional_id=professional_id,
            draft_author_user_id=user_id,
            issued_by_user_id=user_id,
            document_number="GUI-2026-000001",
            issued_at=now,
            issued_date=date(2026, 12, 15),
            issued_time_zone="America/Caracas",
            safety_netting_notes="Consultar si hay fiebre persistente.",
            anticipatory_guidance_notes="Mantener hidratación oral frecuente.",
            header_snapshot=AccountHeaderSnapshot(
                account_id=account_id,
                display_name="Pediatría Central",
                location_name="Consultorio 1",
                location_address="Av. Principal",
                location_city="Caracas",
                location_state="Distrito Capital",
                location_country="VE",
            ),
            professional_snapshot=ProfessionalSnapshot(
                professional_id=professional_id,
                user_id=user_id,
                public_name="Dra. Ana Pérez",
            ),
            patient_snapshot=PatientSnapshot(
                patient_id=patient_id,
                full_name="Bebé Prueba",
            ),
            template_version="v1",
            created_at=now,
            updated_at=now,
            version=1,
        )
        pdf = render_parent_guidance_pdf(doc)
        self.assertTrue(pdf.startswith(b"%PDF-"))


class GrowthProfilePermissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_growth_hides_profile_data_when_profile_permission_is_none(self):
        account_id = uuid7()
        patient_id = uuid7()
        patient = SimpleNamespace(id=patient_id, birth_date=date(2025, 12, 1))
        profile = SimpleNamespace(
            sex_at_birth="male",
            gestational_age_weeks=34,
            gestational_age_days=0,
            birth_weight_g=2100,
        )
        measurement = SimpleNamespace(
            id=uuid7(),
            kind="weight",
            value=Decimal("8.5"),
            measured_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            record_status="valid",
            version=1,
        )
        scope = SimpleNamespace(
            account=SimpleNamespace(id=account_id),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            owner=False,
            clinical_permissions=ClinicalPermissions(
                clinical_profile="none",
                measurements="read",
            ),
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        profile_mock = AsyncMock(return_value=profile)
        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 12, 11)),
            ),
            patch(
                "src.api.clinical_records.repository.dao.dao_clinical_profiles.get_by",
                profile_mock,
            ),
            patch(
                "src.api.clinical_records.repository.dao.dao_measurements.series_for_kind",
                AsyncMock(return_value=[measurement]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_growth(
                None, "tok", account_id, patient_id, "weight_for_age"
            )

        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        profile_mock.assert_not_called()
        self.assertFalse(res.value.uses_corrected_age)
        self.assertIsNone(res.value.points[0].z_score)

    async def test_read_pediatric_vitals_hides_profile_when_profile_permission_is_none(
        self,
    ):
        account_id = uuid7()
        patient_id = uuid7()
        patient = SimpleNamespace(id=patient_id, birth_date=date(2020, 6, 1))
        scope = SimpleNamespace(
            account=SimpleNamespace(id=account_id),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
            owner=False,
            clinical_permissions=ClinicalPermissions(
                clinical_profile="none",
                measurements="read",
            ),
        )

        @asynccontextmanager
        async def fake_tx(_db):
            yield

        profile_mock = AsyncMock()
        with (
            patch("src.api.analytics.application.growth_cases.transaction", fake_tx),
            patch(
                "src.api.analytics.application.growth_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_patient",
                AsyncMock(return_value=patient),
            ),
            patch(
                "src.api.analytics.application.growth_cases.clinical_today",
                AsyncMock(return_value=date(2026, 12, 11)),
            ),
            patch(
                "src.api.analytics.application.growth_cases.read_patient_clinical_profile_row",
                profile_mock,
            ),
            patch(
                "src.api.analytics.application.growth_cases.dao_measurements_latest",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.analytics.application.growth_cases.record_clinical_read",
                AsyncMock(),
            ),
        ):
            res = await read_pediatric_vitals(None, "tok", account_id, patient_id)

        self.assertIsInstance(res, Ok)
        profile_mock.assert_not_called()


@asynccontextmanager
async def _fake_tx(_db):
    yield


def _billing_context(account_id):
    return SimpleNamespace(
        account=SimpleNamespace(id=account_id),
        actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
        owner=True,
        billing_permissions=BillingPermissions(),
    )


class RootCauseFixTests(unittest.IsolatedAsyncioTestCase):
    def test_base_model_rejects_deeply_nested_null_bytes_without_recursion_error(self):
        nested_ok: dict[str, object] = {"leaf": "clean"}
        for _ in range(1500):
            nested_ok = {"wrap": nested_ok}
        parsed = _SampleInput(text="ok", nested=nested_ok)
        self.assertEqual(parsed.text, "ok")

        nested_bad: dict[str, object] = {"leaf": "bad\x00value"}
        for _ in range(1500):
            nested_bad = {"wrap": nested_bad}
        with self.assertRaises(ValidationError):
            _SampleInput(text="ok", nested=nested_bad)

    def test_attachment_rejects_above_max_attachment_bytes(self):
        oversized = b"%PDF-" + (b"0" * MAX_ATTACHMENT_BYTES)
        self.assertEqual(
            validate_attachment_bytes(
                oversized,
                "application/pdf",
                "a" * 64,
                MAX_ATTACHMENT_BYTES,
            ),
            "ATTACHMENT_TOO_LARGE",
        )

    async def test_read_attachment_distinguishes_missing_bytes_from_storage_outage(
        self,
    ):
        account_id = uuid7()
        patient_id = uuid7()
        attachment_id = uuid7()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        row = SimpleNamespace(
            id=attachment_id,
            patient_id=patient_id,
            file_name="placa.png",
            content_type="image/png",
            byte_size=4,
            sha256="a" * 64,
            storage_key="s3://bucket/missing",
            uploaded_at=now,
            record_status="valid",
            correction_reason=None,
            date_added=now,
            date_updated=now,
            version=1,
        )
        scope = SimpleNamespace(
            account=SimpleNamespace(id=account_id),
            actor=SimpleNamespace(user_id=uuid7(), device_id=uuid7()),
        )

        with (
            patch(
                "src.api.diagnostic_results.application.report_cases.transaction",
                _fake_tx,
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                AsyncMock(return_value=row),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.dao_reports.for_attachment",
                AsyncMock(return_value=None),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.record_clinical_read",
                AsyncMock(),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.report_storage.fetch",
                AsyncMock(side_effect=report_storage.StorageNotFoundError("missing")),
            ),
        ):
            missing_res = await read_attachment(
                None, "tok", account_id, patient_id, attachment_id, load_content=True
            )
        self.assertIsInstance(missing_res, Err)
        assert isinstance(missing_res, Err)
        self.assertIsInstance(missing_res.error, AccountObjectNotFound)

        with (
            patch(
                "src.api.diagnostic_results.application.report_cases.transaction",
                _fake_tx,
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.clinical_read_scope",
                AsyncMock(return_value=Ok(scope)),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.dao_report_attachments.get_by",
                AsyncMock(return_value=row),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.dao_reports.for_attachment",
                AsyncMock(return_value=None),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.record_clinical_read",
                AsyncMock(),
            ),
            patch(
                "src.api.diagnostic_results.application.report_cases.report_storage.fetch",
                AsyncMock(side_effect=report_storage.StorageError("s3 timeout")),
            ),
        ):
            outage_res = await read_attachment(
                None, "tok", account_id, patient_id, attachment_id, load_content=True
            )
        self.assertIsInstance(outage_res, Err)
        assert isinstance(outage_res, Err)
        self.assertIsInstance(outage_res.error, AttachmentStorageUnavailableError)

    async def test_register_direct_payment_replay_uses_persisted_rate_and_detects_conflicts(
        self,
    ):
        account_id = uuid7()
        charge_id = uuid7()
        op_id = uuid7()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        ctx = _billing_context(account_id)
        charge = SimpleNamespace(
            id=charge_id,
            patient_id=uuid7(),
            amount=Decimal("100.00"),
            currency="USD",
            status="issued",
            version=1,
        )
        existing = SimpleNamespace(
            id=op_id,
            account_id=account_id,
            charge_id=charge_id,
            patient_id=charge.patient_id,
            origin="staff_entry",
            amount=Decimal("10.00"),
            currency="USD",
            source_amount=Decimal("500.00"),
            exchange_rate=Decimal("50.000000"),
            exchange_rate_date=date(2026, 12, 15),
            exchange_rate_source="BCV",
            paid_on=date(2026, 12, 15),
            method="pago móvil",
            reference_last4="1234",
            evidence_note="Recibo en caja",
            status="active",
            registered_by=ctx.actor.user_id,
            created_at=now,
            updated_at=now,
            version=1,
        )
        req = DirectPaymentRequest(
            operation_id=op_id,
            expected_version=1,
            paid_on=date(2026, 12, 15),
            amount=Decimal("500.00"),
            currency="VES",
            method="pago móvil",
            reference_last4="1234",
            evidence_note="Recibo en caja",
        )
        live_rate_mock = AsyncMock(
            side_effect=AssertionError("should not query live BCV rate")
        )
        with (
            patch(
                "src.api.billing.application.direct_payment_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.direct_payment_cases.dao_payments.get",
                AsyncMock(return_value=existing),
            ),
            patch(
                "src.api.billing.application.direct_payment_cases.resolve_applicable_rate",
                live_rate_mock,
            ),
            patch(
                "src.api.billing.application.direct_payment_cases.dao_payments.active_amounts_of",
                AsyncMock(return_value=[Decimal("10.00")]),
            ),
        ):
            replay = await register_direct_payment(None, ctx, charge_id, req)
        self.assertIsInstance(replay, Ok)
        assert isinstance(replay, Ok)
        self.assertEqual(replay.value.amount, Decimal("10.00"))
        live_rate_mock.assert_not_called()

        mismatched = req.model_copy(update={"amount": Decimal("600.00")})
        with (
            patch(
                "src.api.billing.application.direct_payment_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.direct_payment_cases.dao_payments.get",
                AsyncMock(return_value=existing),
            ),
        ):
            conflict = await register_direct_payment(None, ctx, charge_id, mismatched)
        self.assertIsInstance(conflict, Err)
        assert isinstance(conflict, Err)
        self.assertIsInstance(conflict.error, IdempotencyConflictError)

        fresh_req = req.model_copy(
            update={"operation_id": uuid7(), "expected_version": 99}
        )
        with (
            patch(
                "src.api.billing.application.direct_payment_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.direct_payment_cases.dao_payments.get",
                AsyncMock(return_value=Empty),
            ),
        ):
            stale = await register_direct_payment(None, ctx, charge_id, fresh_req)
        self.assertIsInstance(stale, Err)
        assert isinstance(stale, Err)
        self.assertIsInstance(stale.error, VersionConflictError)

    async def test_approve_and_reject_enforce_idempotency_and_atomic_status_first(self):
        account_id = uuid7()
        charge_id = uuid7()
        report_id = uuid7()
        op_id = uuid7()
        ctx = _billing_context(account_id)
        report = SimpleNamespace(
            id=report_id,
            charge_id=charge_id,
            patient_id=uuid7(),
            status="approved",
            version=2,
        )
        charge = SimpleNamespace(
            id=charge_id,
            patient_id=report.patient_id,
            amount=Decimal("50.00"),
            currency="USD",
            status="issued",
            version=1,
        )
        review = SimpleNamespace(
            id=op_id,
            account_id=account_id,
            report_id=report_id,
            decision="approved",
            verified_paid_on=date(2026, 12, 15),
            verified_amount=Decimal("50.00"),
            verified_currency="USD",
            internal_note="ok",
            reason=None,
        )
        payment = SimpleNamespace(
            id=op_id,
            account_id=account_id,
            charge_id=charge_id,
            patient_id=report.patient_id,
            origin_report_id=report_id,
            amount=Decimal("50.00"),
            currency="USD",
            source_amount=None,
            status="active",
            paid_on=date(2026, 12, 15),
            method="transferencia",
            reference_last4="4321",
            registered_by=ctx.actor.user_id,
            updated_at=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
            version=1,
        )
        approval_req = BillingApprovalRequest(
            operation_id=op_id,
            expected_version=1,
            verified_paid_on=date(2026, 12, 15),
            verified_amount=Decimal("50.00"),
            verified_currency="USD",
            method="transferencia",
            reference_last4="4321",
            internal_note="ok",
        )
        with (
            patch(
                "src.api.billing.application.review_cases.dao_reports.by_id_for_update",
                AsyncMock(return_value=report),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.get",
                AsyncMock(return_value=review),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.by_id_in_account",
                AsyncMock(return_value=payment),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.active_amounts_of",
                AsyncMock(return_value=[Decimal("50.00")]),
            ),
        ):
            dup = await approve_report(None, ctx, report_id, approval_req)
        self.assertIsInstance(dup, Ok)
        assert isinstance(dup, Ok)
        self.assertTrue(dup.value.duplicate)

        bad_replay = approval_req.model_copy(
            update={"verified_amount": Decimal("40.00")}
        )
        with (
            patch(
                "src.api.billing.application.review_cases.dao_reports.by_id_for_update",
                AsyncMock(return_value=report),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.get",
                AsyncMock(return_value=review),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.by_id_in_account",
                AsyncMock(return_value=payment),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
        ):
            conflict = await approve_report(None, ctx, report_id, bad_replay)
        self.assertIsInstance(conflict, Err)
        assert isinstance(conflict, Err)
        self.assertIsInstance(conflict.error, IdempotencyConflictError)

        pending_report = SimpleNamespace(
            id=report_id,
            charge_id=charge_id,
            patient_id=report.patient_id,
            status="pending",
            version=1,
        )
        insert_review_mock = AsyncMock()
        insert_payment_mock = AsyncMock()
        with (
            patch("src.api.billing.application.review_cases.savepoint", _fake_tx),
            patch(
                "src.api.billing.application.review_cases.dao_reports.by_id_for_update",
                AsyncMock(return_value=pending_report),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.get",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.get",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.active_amounts_of",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reports.apply_status",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.insert_review",
                insert_review_mock,
            ),
            patch(
                "src.api.billing.application.review_cases.dao_payments.insert_payment",
                insert_payment_mock,
            ),
        ):
            raced = await approve_report(
                None,
                ctx,
                report_id,
                approval_req.model_copy(update={"operation_id": uuid7()}),
            )
        self.assertIsInstance(raced, Err)
        assert isinstance(raced, Err)
        self.assertIsInstance(raced.error, ReportNotPendingError)
        assert isinstance(raced.error, ReportNotPendingError)
        insert_review_mock.assert_not_called()
        insert_payment_mock.assert_not_called()

        reject_req = BillingRejectionRequest(
            operation_id=op_id,
            expected_version=1,
            reason="Captura ilegible",
            internal_note=None,
        )
        with (
            patch("src.api.billing.application.review_cases.savepoint", _fake_tx),
            patch(
                "src.api.billing.application.review_cases.dao_reports.by_id_for_update",
                AsyncMock(return_value=pending_report),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.get",
                AsyncMock(return_value=Empty),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reports.apply_status",
                AsyncMock(return_value=False),
            ),
            patch(
                "src.api.billing.application.review_cases.dao_reviews.insert_review",
                insert_review_mock,
            ),
        ):
            raced_reject = await reject_report(None, ctx, report_id, reject_req)
        self.assertIsInstance(raced_reject, Err)
        assert isinstance(raced_reject, Err)
        self.assertIsInstance(raced_reject.error, ReportNotPendingError)
        insert_review_mock.assert_not_called()

    async def test_annul_payment_idempotency_and_version_conflict(self):
        account_id = uuid7()
        charge_id = uuid7()
        payment_id = uuid7()
        op_id = uuid7()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        ctx = _billing_context(account_id)
        charge = SimpleNamespace(id=charge_id, amount=Decimal("50.00"))
        annulled_payment = SimpleNamespace(
            id=payment_id,
            charge_id=charge_id,
            patient_id=uuid7(),
            origin="staff_entry",
            amount=Decimal("50.00"),
            currency="USD",
            source_amount=None,
            exchange_rate=None,
            exchange_rate_date=None,
            exchange_rate_source=None,
            paid_on=date(2026, 12, 15),
            method="efectivo",
            reference_last4=None,
            evidence_note=None,
            status="annulled",
            annulment_reason="duplicado",
            registered_by=ctx.actor.user_id,
            created_at=now,
            updated_at=now,
            version=2,
        )
        prior = SimpleNamespace(object_key=str(payment_id))
        req = PaymentAnnulmentRequest(
            operation_id=op_id, expected_version=1, reason="duplicado"
        )
        with (
            patch(
                "src.api.billing.application.correction_cases.dao_payments.by_id_in_account",
                AsyncMock(return_value=annulled_payment),
            ),
            patch(
                "src.api.billing.application.correction_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.correction_cases.find_control_event",
                AsyncMock(return_value=prior),
            ),
            patch(
                "src.api.billing.application.correction_cases.dao_payments.active_amounts_of",
                AsyncMock(return_value=[]),
            ),
        ):
            replay = await annul_payment(None, ctx, payment_id, req)
        self.assertIsInstance(replay, Ok)
        assert isinstance(replay, Ok)
        self.assertEqual(replay.value.status, "annulled")

        with (
            patch(
                "src.api.billing.application.correction_cases.dao_payments.by_id_in_account",
                AsyncMock(return_value=annulled_payment),
            ),
            patch(
                "src.api.billing.application.correction_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.correction_cases.find_control_event",
                AsyncMock(return_value=prior),
            ),
        ):
            conflict = await annul_payment(
                None, ctx, payment_id, req.model_copy(update={"reason": "otro motivo"})
            )
        self.assertIsInstance(conflict, Err)
        assert isinstance(conflict, Err)
        self.assertIsInstance(conflict.error, IdempotencyConflictError)

        active_payment = SimpleNamespace(
            id=payment_id,
            charge_id=charge_id,
            status="active",
            version=3,
        )
        with (
            patch(
                "src.api.billing.application.correction_cases.dao_payments.by_id_in_account",
                AsyncMock(return_value=active_payment),
            ),
            patch(
                "src.api.billing.application.correction_cases.dao_charges.by_id_for_update",
                AsyncMock(return_value=charge),
            ),
            patch(
                "src.api.billing.application.correction_cases.find_control_event",
                AsyncMock(return_value=Empty),
            ),
        ):
            stale = await annul_payment(None, ctx, payment_id, req)
        self.assertIsInstance(stale, Err)
        assert isinstance(stale, Err)
        self.assertIsInstance(stale.error, VersionConflictError)

    async def test_submit_batch_maps_conflicts_per_op_denials_and_owner_only_get_operation(
        self,
    ):
        account_id = uuid7()
        corr_id = uuid7()
        op1 = OperationEnvelope(
            operation_id=uuid7(),
            contract_version=1,
            action="UpdateAccountDetails",
            entity_key=account_id,
            expected_version=1,
            payload={},
        )
        op2 = op1.model_copy(update={"operation_id": uuid7()})
        batch = OperationBatch(operations=[op1, op2])

        with patch(
            "src.api.sync.application.operations_cases.accept_operation",
            AsyncMock(
                side_effect=[
                    Err(AccountRuleError("VERSION_CONFLICT", 4)),
                    Err(AccessDenied()),
                ]
            ),
        ):
            res = await submit_batch(None, "tok", account_id, batch, corr_id)
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.value.results[0].status, "conflict")
        assert res.value.results[0].error is not None
        self.assertEqual(res.value.results[0].error.code, "VERSION_CONFLICT")
        self.assertEqual(res.value.results[0].entity_version, 4)
        self.assertEqual(res.value.results[1].status, "rejected")
        assert res.value.results[1].error is not None
        self.assertEqual(res.value.results[1].error.code, "PERMISSION_DENIED")

        single = OperationBatch(operations=[op1])
        with patch(
            "src.api.sync.application.operations_cases.accept_operation",
            AsyncMock(return_value=Err(AccessDenied())),
        ):
            single_res = await submit_batch(None, "tok", account_id, single, corr_id)
        self.assertIsInstance(single_res, Err)
        assert isinstance(single_res, Err)
        self.assertIsInstance(single_res.error, AccessDenied)

        non_owner_ctx = SimpleNamespace(
            actor=SimpleNamespace(user_id=uuid7()),
            account=SimpleNamespace(status="active"),
            owner=False,
        )
        with (
            patch("src.api.sync.application.operations_cases.transaction", _fake_tx),
            patch(
                "src.api.sync.application.operations_cases.authorized_context",
                AsyncMock(return_value=Ok((non_owner_ctx, SimpleNamespace()))),
            ),
            patch(
                "src.api.sync.application.operations_cases.dao_receipts.get_scope",
                AsyncMock(return_value=("UpdateAccountPolicy", None)),
            ),
        ):
            op_res = await get_operation(None, "tok", account_id, uuid7())
        self.assertIsInstance(op_res, Err)
        assert isinstance(op_res, Err)
        self.assertIsInstance(op_res.error, AccessDenied)

    async def test_path_aware_body_limit_middleware_routes_evidence_uploads_to_upload_limit(
        self,
    ):
        captured: list[str] = []

        async def noop_app(scope, receive, send):
            return None

        middleware = PathAwareBodyLimitMiddleware(
            noop_app,
            default_max_bytes=1024,
            upload_max_bytes=6144,
            attachment_max_bytes=15360,
        )
        middleware._default = AsyncMock(
            side_effect=lambda s, r, se: captured.append("default")
        )
        middleware._upload = AsyncMock(
            side_effect=lambda s, r, se: captured.append("upload")
        )
        middleware._attachment = AsyncMock(
            side_effect=lambda s, r, se: captured.append("attachment")
        )

        account_id = uuid7()
        patient_id = uuid7()
        report_id = uuid7()
        await middleware(
            {"type": "http", "method": "POST", "path": "/v1/patient/billing/reports"},
            AsyncMock(),
            AsyncMock(),
        )
        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": f"/v1/accounts/{account_id}/subscription/reports/{report_id}/evidence",
            },
            AsyncMock(),
            AsyncMock(),
        )
        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": f"/v1/accounts/{account_id}/patients/{patient_id}/report-attachments",
            },
            AsyncMock(),
            AsyncMock(),
        )
        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": f"/v1/accounts/{account_id}/sync/operations",
            },
            AsyncMock(),
            AsyncMock(),
        )
        self.assertEqual(captured, ["upload", "upload", "attachment", "default"])

    async def test_snapshot_billing_paginates_over_500_charges_and_loads_all_payments(
        self,
    ):
        account_id = uuid7()
        now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        ctx = _billing_context(account_id)

        def make_charge(idx: int):
            return SimpleNamespace(
                id=uuid7(),
                patient_id=uuid7(),
                appointment_id=None,
                encounter_id=None,
                service_id=None,
                description=f"Cargo {idx}",
                amount=Decimal("25.00"),
                currency="USD",
                price_source="manual",
                status="issued",
                issued_at=now,
                cancelled_at=None,
                created_at=now,
                version=1,
            )

        page1 = [make_charge(i) for i in range(500)]
        page2 = [make_charge(500)]
        payment_row = SimpleNamespace(
            id=uuid7(),
            charge_id=page2[0].id,
            patient_id=page2[0].patient_id,
            origin="staff_entry",
            amount=Decimal("25.00"),
            currency="USD",
            status="active",
            paid_on=date(2026, 12, 15),
            registered_by=ctx.actor.user_id,
            updated_at=now,
            version=1,
        )
        page_list_mock = AsyncMock(side_effect=[(page1, 501), (page2, 501)])
        all_payments_mock = AsyncMock(return_value=[payment_row])

        with (
            patch(
                "src.api.billing.application.projection_cases.dao_charges.page_list",
                page_list_mock,
            ),
            patch(
                "src.api.billing.application.projection_cases.dao_payments.all_for_account",
                all_payments_mock,
            ),
        ):
            items = await snapshot_billing(None, ctx)

        self.assertEqual(page_list_mock.await_count, 2)
        all_payments_mock.assert_awaited_once_with(None, account_id)
        self.assertEqual(len(items), 502)
        last_charge = next(
            i
            for i in items
            if i.entity_type == "billing_charge" and i.entity_key == page2[0].id
        )
        from src.api.sync.domain.operations import ChargeResponse

        assert isinstance(last_charge.state, ChargeResponse)
        self.assertEqual(last_charge.state.balance.state, "paid")

    async def test_read_availability_and_second_audit_api_fixes(self):
        from contextlib import asynccontextmanager
        from datetime import UTC, datetime, timedelta

        from src.api.accounts.domain.accounts import ClinicalPermissions
        from src.api.appointments.application.appointments_cases import (
            read_availability,
        )
        from src.api.billing.repository.dao import dao_payments
        from src.api.diagnostic_results.application.report_cases import (
            apply_diagnostic_operation,
        )
        from src.api.diagnostic_results.domain.reports import (
            UpdateDiagnosticReportPayload,
        )
        from src.api.schedule.domain.schedule import AvailabilityQuery
        from src.api.specialties.domain.systemic_crosscheck import (
            parse_clinical_date_end,
        )
        from src.core import Err, Ok

        self.assertIsNone(parse_clinical_date_end("2026-13"))
        self.assertIsNone(parse_clinical_date_end("2026-02-30"))
        self.assertEqual(parse_clinical_date_end("2026-02"), date(2026, 2, 28))

        # PatientPaymentDAO.by_id_in_account uses populate_existing=True
        captured_stmt = {}

        class _FakeSession:
            async def scalar(self, stmt):
                captured_stmt["stmt"] = stmt

        await dao_payments.by_id_in_account(_FakeSession(), uuid7(), uuid7())
        self.assertTrue(
            captured_stmt["stmt"].get_execution_options().get("populate_existing")
        )

        # UpdateDiagnosticReport rejects missing dentistry module before get_by lookup
        get_by_mock = AsyncMock()
        ctx_no_dent = SimpleNamespace(
            account=SimpleNamespace(id=uuid7(), enabled_specialty_modules=[]),
            actor=SimpleNamespace(user_id=uuid7()),
            clinical_permissions=ClinicalPermissions(diagnostic_reports="read_write"),
        )
        with patch(
            "src.api.diagnostic_results.application.report_cases.dao_reports.get_by",
            get_by_mock,
        ):
            denied = await apply_diagnostic_operation(
                SimpleNamespace(),
                ctx_no_dent,
                "UpdateDiagnosticReport",
                uuid7(),
                1,
                UpdateDiagnosticReportPayload(
                    imaging_modality="periapical", teeth_fdi=[16]
                ),
                uuid7(),
            )
        self.assertIsInstance(denied, Err)
        get_by_mock.assert_not_called()

        # read_availability builds and returns Ok(response)
        @asynccontextmanager
        async def _noop_tx(_db):
            yield

        now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
        avail_ctx = SimpleNamespace(
            account=SimpleNamespace(id=uuid7(), status="active", time_zone="UTC")
        )
        account_id = avail_ctx.account.id
        prof_id = uuid7()
        svc_id = uuid7()
        with (
            patch(
                "src.api.appointments.application.appointments_cases.transaction",
                _noop_tx,
            ),
            patch(
                "src.api.appointments.application.appointments_cases.authenticate",
                AsyncMock(return_value=Ok(SimpleNamespace(user_id=uuid7()))),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.account_context",
                AsyncMock(return_value=Ok(avail_ctx)),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.booking_service",
                AsyncMock(
                    return_value=Ok(SimpleNamespace(effective_duration_minutes=30))
                ),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.occupancy",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.api.appointments.application.appointments_cases.available_schedule",
                AsyncMock(
                    return_value=Ok(
                        [
                            SimpleNamespace(
                                model_dump=lambda: {
                                    "startsAt": now.isoformat(),
                                    "endsAt": (now + timedelta(minutes=30)).isoformat(),
                                }
                            )
                        ]
                    )
                ),
            ),
        ):
            res = await read_availability(
                SimpleNamespace(),
                "tok",
                account_id,
                AvailabilityQuery.model_validate(
                    {
                        "professionalId": str(prof_id),
                        "serviceId": str(svc_id),
                        "from": now.isoformat(),
                        "until": (now + timedelta(hours=4)).isoformat(),
                    }
                ),
            )
        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.value["requested_duration_minutes"], 30)
        self.assertEqual(len(res.value["available_intervals"]), 1)

    def test_has_pediatrics_module_includes_standalone_pediatric_dentistry(self):
        from src.api.accounts.domain.accounts import has_pediatrics_module

        self.assertTrue(
            has_pediatrics_module(
                SimpleNamespace(
                    account=SimpleNamespace(
                        enabled_specialty_modules=["pediatric_dentistry"]
                    )
                )
            )
        )
        self.assertTrue(
            has_pediatrics_module(
                SimpleNamespace(
                    account=SimpleNamespace(enabled_specialty_modules=["pediatrics"])
                )
            )
        )
        self.assertFalse(
            has_pediatrics_module(
                SimpleNamespace(
                    account=SimpleNamespace(enabled_specialty_modules=["dentistry"])
                )
            )
        )
