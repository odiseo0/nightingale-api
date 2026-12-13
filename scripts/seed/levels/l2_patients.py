from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from ..engine import caracas_utc, iso_utc

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_level_2(ctx: SeedContext) -> None:
    """Level 2: Synthetic patients, shared contacts, relationships, and edge cases."""
    contacts: list[tuple[str, dict[str, Any]]] = [
        (
            "cnt:mother_perez",
            {
                "fullName": "María Elena Rojas de Pérez",
                "phoneCode": "+58",
                "phone": "4145550201",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-16234890",
            },
        ),
        (
            "cnt:emergency_salazar",
            {
                "fullName": "José Gregorio Salazar",
                "phoneCode": "+58",
                "phone": "4125550202",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-14908123",
            },
        ),
        (
            "cnt:guardian_torres",
            {
                "fullName": "Carmen Lucía Herrera",
                "phoneCode": "+58",
                "phone": "4245550203",
                "issuingCountry": "VE",
                "documentType": "national_id",
                "documentNumber": "V-17654321",
            },
        ),
        (
            "cnt:secondary_briceno",
            {
                "fullName": "Luis Alfredo Morales",
                "phoneCode": "+58",
                "phone": "4165550204",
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
            op_key=f"l2:create_{key}",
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
            op_key=f"l2:register_{key}",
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
                op_key=f"l2:add_passport_{key}",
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
                op_key=f"l2:link_{key}_{cnt_key}",
            )

        if complete:
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="SetPatientCompletion",
                entity_key=pat_id,
                payload={"completionStatus": "complete"},
                expected_version=1,
                op_key=f"l2:complete_{key}",
            )

        if inactive:
            ctx.add_op(
                level=2,
                actor=actor,  # type: ignore[arg-type]
                action="SetPatientProfileStatus",
                entity_key=pat_id,
                payload={"status": "inactive"},
                expected_version=2 if complete else 1,
                op_key=f"l2:deactivate_{key}",
            )

    register_patient(
        "pat:maria",
        full_name="María Fernanda Rodríguez Silva",
        birth_date="1989-05-14",
        phone="4145550101",
        basis="own_document",
        doc_number="V-18452310",
    )
    register_patient(
        "pat:jose",
        full_name="José Antonio Méndez",
        birth_date="1978-11-03",
        phone="4125550102",
        basis="own_document",
        doc_number="V-13987412",
        extra_passport="P-90451234",
    )
    register_patient(
        "pat:ana_minor",
        full_name="Ana Sofía Pérez Rojas",
        birth_date="2018-07-22",
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mother_perez", "mother", True),
    )
    register_patient(
        "pat:diego_minor",
        full_name="Diego Alejandro Pérez Rojas",
        birth_date="2021-02-10",
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:mother_perez", "mother", True),
    )
    register_patient(
        "pat:rosaura",
        full_name="Rosaura del Carmen Salazar",
        birth_date="1948-09-25",
        phone="4245550103",
        basis="own_document",
        doc_number="V-4120987",
        contact=("cnt:emergency_salazar", "other", True),
    )
    register_patient(
        "pat:andres_leap",
        full_name="Andrés Eduardo Castillo",
        birth_date="1996-02-29",
        phone="4165550104",
        basis="own_document",
        doc_number="V-24881002",
    )
    register_patient(
        "pat:valentina_long",
        full_name="Valentina Isabel Montoya-Quintero de Álvarez",
        birth_date="1992-08-19",
        phone="4145550105",
        basis="own_document",
        doc_number="V-21345678",
    )
    register_patient(
        "pat:carlos",
        full_name="Carlos Enrique Briceño",
        birth_date="1984-03-11",
        phone="4125550106",
        basis="own_document",
        doc_number="V-16772340",
        contact=("cnt:secondary_briceno", "other", False),
    )
    register_patient(
        "pat:sofia_minor",
        full_name="Sofía Victoria Torres Herrera",
        birth_date="2015-11-30",
        phone_code=None,
        phone=None,
        basis="minor_without_document",
        contact=("cnt:guardian_torres", "guardian", True),
    )
    register_patient(
        "pat:pedro_draft",
        full_name="Pedro Luis Navarro",
        birth_date="1986-04-02",
        phone="4245550107",
        basis=None,
        complete=False,
    )
    register_patient(
        "pat:lucia_draft",
        full_name="Lucía Beatriz Peña",
        birth_date=None,
        phone="4145550108",
        basis=None,
        complete=False,
    )
    register_patient(
        "pat:miguel_asst",
        actor="assistant",
        full_name="Miguel Ángel Domínguez",
        birth_date="1990-01-17",
        phone="4125550109",
        basis="own_document",
        doc_number="V-19554321",
    )
    register_patient(
        "pat:eugenio_inactive",
        full_name="Eugenio Rafael Paredes",
        birth_date="1972-06-08",
        phone="4165550110",
        basis="own_document",
        doc_number="V-11223344",
        complete=True,
        inactive=True,
    )
