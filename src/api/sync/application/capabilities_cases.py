from typing import Never

from src.api.sync.domain.capabilities import CapabilitiesResponse
from src.api.sync.domain.operations import EMPTY_PAYLOAD_ACTIONS, OPERATION_SCHEMAS
from src.core import Ok, Result
from src.core.constants import ONLINE_ONLY_INVENTORY_ACTIONS


def get_capabilities() -> Result[CapabilitiesResponse, Never]:
    return Ok(
        CapabilitiesResponse(
            operation_catalog=sorted(
                (set(OPERATION_SCHEMAS) | EMPTY_PAYLOAD_ACTIONS) - {"AcceptInvitation"}
            ),
            online_only_actions=sorted(
                {
                    "AcceptInvitation",
                    "CancelPatientCharge",
                    "CreateInvitation",
                    "EmitClinicalDocument",
                    "IssuePatientCharge",
                    "RegisterAccountDevice",
                    "RestoreAccountDevice",
                    "RevokeAccountDevice",
                    "RevokeInvitation",
                    "SetAccountStatus",
                    "SetMemberBillingPermissions",
                    "SetMembershipStatus",
                    "SetMemberClinicalDocumentPermissions",
                    "SetMemberClinicalPermissions",
                    "SupersedeClinicalDocument",
                    "UpdateAccountDetails",
                    "UpdateAccountPolicy",
                    "UpdateAccountSpecialtyModules",
                    "VoidClinicalDocument",
                    *ONLINE_ONLY_INVENTORY_ACTIONS,
                }
            ),
            recovery_required_codes=[
                "CURSOR_EXPIRED",
                "SNAPSHOT_EXPIRED",
                "SNAPSHOT_SCOPE_CHANGED",
                "RESULT_EXPIRED",
            ],
        )
    )
