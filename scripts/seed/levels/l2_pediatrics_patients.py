from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from ..engine import caracas_utc, iso_utc

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_pediatrics_level_2(ctx: SeedContext) -> None:
    """Level 2 (Pediatrics): Parents/guardians and pediatric patients across all age brackets."""
    contacts: list[tuple[str, dict[str, Any]]] = [
        (
            "cnt:mama_quintero",
            {
                "fullName": "Gabriela Alejandra Quintero",
                "phoneCode": "+58",
                "phone": "4145550301",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-21456780",
            },
        ),
        (
            "cnt:papa_mendoza",
            {
                "fullName": "Ricardo José Mendoza",
                "phoneCode": "+58",
                "phone": "4125550302",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-18902341",
            },
        ),
        (
            "cnt:mama_sanchez",
            {
                "fullName": "Patricia Carolina Sánchez",
                "phoneCode": "+58",
                "phone": "4245550303",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-19345612",
            },
        ),
        (
            "cnt:tutora_castro",
            {
                "fullName": "Margarita Elena Castro",
                "phoneCode": "+58",
                "phone": "4165550304",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-14567890",
            },
        ),
        (
            "cnt:mama_rivas",
            {
                "fullName": "Yelitza del Valle Rivas",
                "phoneCode": "+58",
                "phone": "4145550305",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-17223311",
            },
        ),
    ]

    for key, payload in contacts:
        ctx.add_op(
            level=2,
            actor="owner",
            action="CreateContactPerson",
            entity_key=ctx.entity_id(key),
            payload=payload,
            expected_version=0,
            op_key=f"l2:ped:create_{key}",
        )

    rel_valid_from = iso_utc(
        caracas_utc(ctx.base_date - timedelta(days=60), 0, 0, ctx.tz_name)
    )

    def register_patient(
        key: str,
        *,
        actor: str = "owner",
        full_name: str,
        birth_date: str | None = None,
        phone_code: str | None = "+58",
        phone: str | None = None,
        basis: str | None = None,
        doc_number: str | None = None,
        doc_type: str = "national_id",
        extra_passport: str | None = None,
        contact: tuple[str, str, bool] | None = None,
        complete: bool = True,
        inactive: bool = False,
    ) -> None:
        pat_id = ctx.entity_id(key)
        identifiers = []
        if doc_number is not None:
            identifiers.append(
                {
                    "id": str(ctx.entity_id(f"id:{key}_primary")),
                    "issuingCountry": "VE",
                    "documentType": doc_type,
                    "documentNumber": doc_number,
                }
            )

        payload: dict[str, Any] = {
            "fullName": full_name,
            "identifiers": identifiers,
        }
        if birth_date is not None:
            payload["birthDate"] = birth_date
        if phone_code is not None and phone is not None:
            payload["phoneCode"] = phone_code
            payload["phone"] = phone
        if basis is not None:
            payload["identificationBasis"] = basis

        ctx.add_op(
            level=2,
            actor=actor,  # type: ignore[arg-type]
            action="RegisterPatient",
            entity_key=pat_id,
            payload=payload,
            expected_version=0,
            op_key=f"l2:ped:register_{key}",
        )

        if extra_passport is not None:
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="AddPatientIdentifier",
                entity_key=ctx.entity_id(f"id:{key}_passport"),
                payload={
                    "patientId": str(pat_id),
                    "issuingCountry": "VE",
                    "documentType": "passport",
                    "documentNumber": extra_passport,
                },
                expected_version=0,
                op_key=f"l2:ped:add_passport_{key}",
            )

        if contact is not None:
            cnt_key, rel_kind, is_responsible = contact
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="CreatePatientContactRelationship",
                entity_key={
                    "patientId": pat_id,
                    "contactPersonId": ctx.entity_id(cnt_key),
                },
                payload={
                    "relationshipKind": rel_kind,
                    "isResponsibleContact": is_responsible,
                    "validFrom": rel_valid_from,
                },
                expected_version=0,
                op_key=f"l2:ped:link_{key}_{cnt_key}",
            )

        if complete:
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="SetPatientCompletion",
                entity_key=pat_id,
                payload={"completionStatus": "complete"},
                expected_version=1,
                op_key=f"l2:ped:complete_{key}",
            )

        if inactive:
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="SetPatientProfileStatus",
                entity_key=pat_id,
                payload={"status": "inactive"},
                expected_version=2 if complete else 1,
                op_key=f"l2:ped:deactivate_{key}",
            )

    register_patient(
        "pat:neonate_mateo",
        full_name="Mateo Alejandro Quintero",
        birth_date=(ctx.base_date - timedelta(days=18)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mama_quintero", "mother", True),
    )
    register_patient(
        "pat:infant_lucia",
        full_name="Lucía Valentina Mendoza",
        birth_date=(ctx.base_date - timedelta(days=185)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:papa_mendoza", "father", True),
    )
    register_patient(
        "pat:toddler_valeria",
        full_name="Valeria Sofía Castro",
        birth_date=(ctx.base_date - timedelta(days=550)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:tutora_castro", "guardian", True),
    )
    register_patient(
        "pat:twin_emma",
        full_name="Emma Carolina Sánchez",
        birth_date=(ctx.base_date - timedelta(days=1100)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mama_sanchez", "mother", True),
    )
    register_patient(
        "pat:twin_lucas",
        full_name="Lucas Eduardo Sánchez",
        birth_date=(ctx.base_date - timedelta(days=1100)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mama_sanchez", "mother", True),
    )
    register_patient(
        "pat:school_santiago",
        full_name="Santiago Andrés Sánchez",
        birth_date=(ctx.base_date - timedelta(days=3300)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mama_sanchez", "mother", True),
    )
    register_patient(
        "pat:preschool_isabella",
        full_name="Isabella Sofía Núñez-Delgado de Córdoba",
        birth_date=(ctx.base_date - timedelta(days=1830)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:papa_mendoza", "father", True),
    )
    register_patient(
        "pat:teen_sebastian",
        full_name="Sebastián David Rivas",
        birth_date=(ctx.base_date - timedelta(days=5120)).isoformat(),
        phone="4125550311",
        basis="own_document",
        doc_number="V-33456789",
        extra_passport="P-88765432",
        contact=("cnt:mama_rivas", "mother", True),
    )
    register_patient(
        "pat:teen_camila_leap",
        full_name="Camila Victoria Rivas",
        birth_date="2012-02-29",
        phone="4245550312",
        basis="own_document",
        doc_number="V-32112233",
        contact=("cnt:mama_rivas", "mother", True),
    )
    register_patient(
        "pat:draft_samuel",
        full_name="Samuel Ignacio Paredes",
        birth_date=(ctx.base_date - timedelta(days=900)).isoformat(),
        phone_code=None,
        phone=None,
        basis=None,
        complete=False,
    )
    register_patient(
        "pat:draft_mia",
        full_name="Mía Antonella Briceño",
        birth_date=None,
        phone="4145550313",
        basis=None,
        complete=False,
    )
    register_patient(
        "pat:assistant_gabriel",
        actor="assistant",
        full_name="Gabriel Enrique Quintero",
        birth_date=(ctx.base_date - timedelta(days=1500)).isoformat(),
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mama_quintero", "mother", True),
    )
    register_patient(
        "pat:inactive_diego",
        full_name="Diego Fernando Morales",
        birth_date="2007-05-10",
        phone="4165550314",
        basis="own_document",
        doc_number="V-30998877",
        complete=True,
        inactive=True,
    )
