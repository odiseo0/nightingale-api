import ast
import unittest
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid7

from pydantic import ValidationError

from src.api.communications.domain import (
    ALLOWED_JOB_TRANSITIONS,
    FORBIDDEN_PATIENT_DOCUMENT_GRANT_TYPES,
    REDACTED_VALUE,
    AccountCommunicationSettingsView,
    ClinicalContentForbiddenError,
    CommunicationJobSummary,
    ForbiddenDocumentTypeError,
    InvalidJobTransitionError,
    KapsoWebhookEnvelope,
    PatientCommunicationPreferencesView,
    assert_valid_job_transition,
    build_appointment_reminder_params,
    build_billing_grant_params,
    build_document_grant_params,
    build_neutral_follow_up_params,
    can_transition_job,
    derive_provider_event_key,
    scrub_ephemeral_params,
    validate_administrative_params,
)

DOMAIN_DIR = Path(__file__).resolve().parents[1] / "src/api/communications/domain"


class CommunicationsDomainTests(unittest.TestCase):
    def test_state_machine_enforces_cm_d06_and_out_of_order_webhooks(self) -> None:
        self.assertTrue(can_transition_job("scheduled", "queued"))
        self.assertTrue(can_transition_job("processing", "outcome_unknown"))
        self.assertTrue(can_transition_job("outcome_unknown", "sent"))
        self.assertTrue(can_transition_job("outcome_unknown", "retry_pending"))
        self.assertTrue(can_transition_job("outcome_unknown", "failed"))
        self.assertTrue(can_transition_job("sent", "read"))
        self.assertTrue(can_transition_job("retry_pending", "failed"))

        # Must NEVER retry directly from outcome_unknown without reconciliation.
        self.assertFalse(can_transition_job("outcome_unknown", "processing"))
        self.assertFalse(can_transition_job("outcome_unknown", "queued"))
        with self.assertRaises(InvalidJobTransitionError):
            assert_valid_job_transition("outcome_unknown", "processing")

        # Terminal states have no outgoing transitions.
        for terminal in ("responded", "failed", "cancelled"):
            self.assertEqual(ALLOWED_JOB_TRANSITIONS[terminal], frozenset())

    def test_schemas_use_camelcase_and_validate_settings_invariants(self) -> None:
        now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        account_id = uuid7()
        patient_id = uuid7()

        settings_view = AccountCommunicationSettingsView(
            account_id=account_id,
            reminder_offsets_minutes=[1440, 120],
            quiet_start_min=1260,
            quiet_end_min=420,
            template_language="es_VE",
            version=1,
        )
        dumped_settings = settings_view.model_dump(by_alias=True)
        self.assertIn("accountId", dumped_settings)
        self.assertIn("reminderOffsetsMinutes", dumped_settings)

        # Invalid offsets, quiet hours, language, and extra fields
        for bad_kwargs in (
            {"reminder_offsets_minutes": [0]},
            {"reminder_offsets_minutes": [120, 120]},
            {"reminder_offsets_minutes": [True]},
            {"quiet_start_min": 1260, "quiet_end_min": None},
            {"quiet_start_min": 600, "quiet_end_min": 600},
            {"template_language": "ESP"},
            {"unexpectedField": "boom"},
        ):
            with self.assertRaises(ValidationError):
                AccountCommunicationSettingsView(
                    account_id=account_id,
                    version=1,
                    **bad_kwargs,
                )

        prefs_view = PatientCommunicationPreferencesView(
            account_id=account_id,
            patient_id=patient_id,
            updated_at=now,
            version=1,
        )
        self.assertIn("whatsappOptOut", prefs_view.model_dump(by_alias=True))

        summary = CommunicationJobSummary(
            id=uuid7(),
            account_id=account_id,
            job_kind="appointment_reminder",
            channel="whatsapp",
            status="scheduled",
            scheduled_at=now,
            attempts_count=0,
        )
        self.assertIn("attemptsCount", summary.model_dump(by_alias=True))

    def test_template_builders_block_clinical_data_unsafe_urls_and_scrub(self) -> None:
        reminder = build_appointment_reminder_params(
            practice_display_name="Consulta Norte",
            starts_at_local="2026-12-31 09:00",
            professional_name="Dra. Ana Pérez",
            service_name="Consulta general",
            location_name="Sede Principal",
            location_address="Av. Libertador 123",
            appointment_url="https://hub.example.com/a/123",
        )
        self.assertEqual(reminder["practice_display_name"], "Consulta Norte")
        self.assertEqual(reminder["location_address"], "Av. Libertador 123")

        with self.assertRaises(ValueError):
            build_appointment_reminder_params(
                practice_display_name="Consulta Norte",
                starts_at_local="2026-12-31 09:00",
                professional_name="Dra. Ana Pérez",
                service_name="Consulta general",
                location_name="Sede Principal",
                appointment_url="javascript:alert(1)",
            )

        billing = build_billing_grant_params(
            practice_display_name="Consulta Norte",
            grant_url="https://hub.example.com/b/secret-token",
            expires_at_local="2027-01-07",
        )
        scrubbed_billing = scrub_ephemeral_params(
            {
                **billing,
                "custom_access_token": "tok-123",
                "partner_secret_val": "sec-456",
            }
        )
        self.assertEqual(scrubbed_billing["grant_url"], REDACTED_VALUE)
        self.assertEqual(scrubbed_billing["custom_access_token"], REDACTED_VALUE)
        self.assertEqual(scrubbed_billing["partner_secret_val"], REDACTED_VALUE)
        self.assertEqual(scrubbed_billing["practice_display_name"], "Consulta Norte")

        with self.assertRaises(ValueError):
            build_billing_grant_params(
                practice_display_name="Consulta Norte",
                grant_url="data:text/html,<script>",
                expires_at_local="2027-01-07",
            )

        follow_up = build_neutral_follow_up_params(
            practice_display_name="Consulta Norte",
            neutral_booking_label="Control de seguimiento programado",
            suggested_date_label="2027-01-15",
            contact_hint="Responder para agendar",
        )
        self.assertEqual(
            follow_up["neutral_booking_label"], "Control de seguimiento programado"
        )

        # Allowed document grant types
        for allowed in ("prescription", "diagnostic_order"):
            doc_params = build_document_grant_params(
                document_type=allowed,
                practice_display_name="Consulta Norte",
                grant_url="https://hub.example.com/d/secret",
                expires_at_local="2027-01-07",
            )
            self.assertEqual(doc_params["document_type"], allowed)
            self.assertEqual(
                scrub_ephemeral_params(doc_params)["grant_url"], REDACTED_VALUE
            )

        # Forbidden document grant types (CON, parent_guidance, etc.)
        for forbidden in (*FORBIDDEN_PATIENT_DOCUMENT_GRANT_TYPES, "unknown_type"):
            with self.assertRaises(ForbiddenDocumentTypeError):
                build_document_grant_params(
                    document_type=forbidden,
                    practice_display_name="Consulta Norte",
                    grant_url="https://hub.example.com/d/secret",
                    expires_at_local="2027-01-07",
                )

        # Exact and composite clinical keys rejected
        for clinical_key in (
            "diagnosis",
            "primary_diagnosis",
            "cie10",
            "icd10_code",
            "medication_name",
            "clinical_reason",
            "patient_allergy",
            "vacuna",
            "z_score",
        ):
            with self.assertRaises(ClinicalContentForbiddenError):
                validate_administrative_params({clinical_key: "value"})

    def test_kapso_webhook_envelope_snake_case_list_reply_and_dedup_key(self) -> None:
        raw = b'{"event":"whatsapp.message.received","message":{"id":"wamid.1"}}'
        envelope = KapsoWebhookEnvelope.model_validate(
            {
                "event": "whatsapp.message.received",
                "phone_number_id": "5551234",
                "extra_meta": {"source": "kapso"},
                "message": {
                    "id": "wamid.1",
                    "from": "+584121234567",
                    "type": "interactive",
                    "interactive": {
                        "type": "button_reply",
                        "button_reply": {
                            "id": "confirm:appt-1",
                            "title": "Confirmar",
                            "extra_field": "ignored",
                        },
                    },
                },
            }
        )
        assert envelope.message is not None
        assert envelope.message.interactive is not None
        assert envelope.message.interactive.button_reply is not None
        self.assertEqual(
            envelope.message.interactive.button_reply.id, "confirm:appt-1"
        )
        self.assertEqual(
            derive_provider_event_key(envelope, raw),
            "whatsapp.message.received:wamid.1",
        )

        # Non-button interactive replies (e.g., list_reply) must ingest cleanly.
        list_reply = KapsoWebhookEnvelope.model_validate(
            {
                "event": "whatsapp.message.received",
                "event_id": "evt-list-1",
                "message": {
                    "id": "wamid.2",
                    "type": "interactive",
                    "interactive": {
                        "type": "list_reply",
                        "list_reply": {"id": "opt-1", "title": "Opción 1"},
                    },
                },
            }
        )
        assert list_reply.message is not None
        assert list_reply.message.interactive is not None
        self.assertEqual(list_reply.message.interactive.type, "list_reply")
        self.assertIsNone(list_reply.message.interactive.button_reply)
        self.assertEqual(
            derive_provider_event_key(list_reply, raw), "evt:evt-list-1"
        )

    def test_domain_has_no_forbidden_imports(self) -> None:
        forbidden = ("httpx", "smtplib", "fastapi", "sqlalchemy", "src.core.services")
        for path in DOMAIN_DIR.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                elif isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                for module in modules:
                    self.assertFalse(
                        any(
                            module == prefix or module.startswith(prefix + ".")
                            for prefix in forbidden
                        ),
                        f"Forbidden import {module} in {path}",
                    )


if __name__ == "__main__":
    unittest.main()
