from functools import lru_cache

from src.api.sync.domain.capabilities import CapabilitiesResponse
from src.api.sync.domain.operations import EMPTY_PAYLOAD_ACTIONS, OPERATION_SCHEMAS
from src.core import Ok
from src.core.constants import ONLINE_ONLY_INVENTORY_ACTIONS


@lru_cache(maxsize=1)
def _cached_capabilities() -> CapabilitiesResponse:
    return CapabilitiesResponse(
        operation_catalog=sorted(
            (set(OPERATION_SCHEMAS) | EMPTY_PAYLOAD_ACTIONS) - {"AcceptInvitation"}
        ),
        online_only_actions=sorted(
            {
                "AcceptInvitation",
                "CancelPatientCharge",
                "CreateAndEmitClinicalDocument",
                "CreateAndIssuePatientCharge",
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
                "SetMemberPermissions",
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


def get_capabilities() -> Ok[CapabilitiesResponse]:
    return Ok(_cached_capabilities())
