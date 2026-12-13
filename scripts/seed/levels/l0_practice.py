from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..engine import SeedContext


def build_level_0(ctx: SeedContext) -> None:
    """Level 0: Register seeder devices, invite assistant, and configure permissions."""
    ctx.add_op(
        level=0,
        actor="owner",
        action="RegisterAccountDevice",
        entity_key=ctx.owner_device_id,
        payload={},
        expected_version=0,
        op_key="l0:owner_register_device",
    )

    invitation_id = ctx.entity_id("inv:assistant")
    ctx.add_op(
        level=0,
        actor="owner",
        action="CreateInvitation",
        entity_key=invitation_id,
        payload={"inviteeUserId": str(ctx.assistant_user_id)},
        expected_version=0,
        op_key="l0:invite_assistant",
    )

    ctx.add_accept_invitation(
        level=0,
        invitation_id=invitation_id,
        op_key="l0:accept_assistant_invitation",
    )

    ctx.add_op(
        level=0,
        actor="assistant",
        action="RegisterAccountDevice",
        entity_key=ctx.assistant_device_id,
        payload={},
        expected_version=0,
        op_key="l0:assistant_register_device",
    )

    ctx.add_op(
        level=0,
        actor="owner",
        action="SetMemberClinicalPermissions",
        entity_key=ctx.assistant_user_id,
        payload={
            "clinicalPermissions": {
                "clinicalProfile": "read",
                "conditions": "read",
                "allergies": "read",
                "encounters": "read",
                "notes": "none",
                "measurements": "read_write",
                "immunizations": "read_write",
                "antecedents": "none",
                "declaredMedications": "none",
                "carePlans": "none",
                "diagnosticReports": "none",
                "specialtyTemplates": "none",
            }
        },
        expected_version=1,
        op_key="l0:assistant_clinical_permissions",
    )

    if ctx.config.practice.specialty_modules:
        ctx.add_op(
            level=0,
            actor="owner",
            action="UpdateAccountSpecialtyModules",
            entity_key=ctx.account_id,
            payload={
                "enabledSpecialtyModules": list(ctx.config.practice.specialty_modules)
            },
            expected_version=1,
            op_key="l0:enable_specialty_modules",
        )
