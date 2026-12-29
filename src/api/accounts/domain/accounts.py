from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

import pycountry
from pydantic import (
    UUID7,
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

from src.api.authorization.domain.authorization import AuthenticatedActor
from src.core.constants import SPECIALTY_SUBMODULE_PARENTS
from src.core.schema import (
    AdministrativeResponse,
    BaseModel,
    PageQuery,
    PaginatedResponse,
)
from src.core.schema.http import SerializedInstant


class AccountDetails(BaseModel):
    display_name: str = Field(min_length=1)
    time_zone: str = Field(min_length=1)
    location_name: str = Field(min_length=1)
    location_address: str = Field(min_length=1)
    location_country: str = Field(default="VE", pattern=r"^[A-Z]{2}$")
    location_state: str = Field(min_length=1)
    location_city: str = Field(min_length=1)

    model_config = ConfigDict(extra="forbid", validate_default=True)

    @field_validator("location_country")
    @classmethod
    def assigned_country(cls, value: str) -> str:
        if pycountry.countries.get(alpha_2=value) is None:
            raise ValueError("El país no pertenece al catálogo ISO admitido")

        return value


def _validate_specialty_modules(
    modules: list[SpecialtyModule],
) -> list[SpecialtyModule]:
    if len(set(modules)) != len(modules):
        raise ValueError("Los módulos de especialidad no admiten duplicados")

    enabled = set(modules)

    for module in enabled:
        parent = SPECIALTY_SUBMODULE_PARENTS.get(module)

        if parent is not None and parent not in enabled:
            raise ValueError(
                f"La sub-especialidad '{module}' requiere activar '{parent}'"
            )

    return modules


class BootstrapPracticeInput(AccountDetails):
    owner_issuer: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1)
    ]
    owner_subject: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1)
    ]
    owner_name: str = Field(min_length=1)
    professional_name: str = Field(min_length=1)

    @field_validator("owner_issuer", "owner_subject")
    @classmethod
    def nonblank_identity(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La identidad externa no puede estar vacía")

        return value


class CreatePracticeRequest(AccountDetails):
    professional_name: str = Field(min_length=1)
    enabled_specialty_modules: list[SpecialtyModule] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_modules(self) -> CreatePracticeRequest:
        _validate_specialty_modules(self.enabled_specialty_modules)
        return self


class PracticeCreated(BaseModel):
    user_id: UUID7
    account_id: UUID7
    professional_id: UUID7


class AccountSummary(BaseModel):
    id: UUID7
    display_name: str
    status: Literal["active", "inactive"]
    role: Literal["owner", "assistant"]


type SpecialtyModule = Literal[
    "pediatrics",
    "dentistry",
    "neonatology",
    "adolescent_medicine",
    "orthodontics",
    "endodontics",
    "pediatric_dentistry",
]


class MeResponse(BaseModel):
    user_id: UUID7
    display_name: str
    status: Literal["active", "inactive"]
    oidc_issuer: Annotated[str, StringConstraints(strip_whitespace=False)]
    oidc_subject: Annotated[str, StringConstraints(strip_whitespace=False)]
    accounts: PaginatedResponse[AccountSummary]


class AccountResponse(AdministrativeResponse):
    id: UUID7
    kind: Literal["independent"]
    owner_user_id: UUID7
    display_name: str
    time_zone: str
    location_name: str
    location_address: str
    location_country: str
    location_state: str
    location_city: str
    status: Literal["active", "inactive"]
    no_show_grace_minutes: int
    reminders_enabled: bool = True
    reminder_include_appointment_link: bool = True
    enabled_specialty_modules: list[SpecialtyModule] = Field(default_factory=list)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


type ClinicalSection = Literal[
    "profile",
    "conditions",
    "allergies",
    "encounters",
    "notes",
    "measurements",
    "immunizations",
    "antecedents",
    "declared_medications",
    "care_plans",
    "diagnostic_reports",
    "specialty_templates",
]
type ClinicalLevel = Literal["none", "read", "read_write"]


class ClinicalPermissions(BaseModel):
    clinical_profile: ClinicalLevel = "read_write"
    conditions: ClinicalLevel = "read_write"
    allergies: ClinicalLevel = "read_write"
    encounters: ClinicalLevel = "read_write"
    notes: ClinicalLevel = "read_write"
    measurements: ClinicalLevel = "read_write"
    immunizations: ClinicalLevel = "read_write"
    antecedents: ClinicalLevel = "read_write"
    declared_medications: ClinicalLevel = "read_write"
    care_plans: ClinicalLevel = "read_write"
    diagnostic_reports: ClinicalLevel = "read_write"
    specialty_templates: ClinicalLevel = "read_write"

    def level(self, section: ClinicalSection) -> ClinicalLevel:
        return {
            "profile": self.clinical_profile,
            "conditions": self.conditions,
            "allergies": self.allergies,
            "encounters": self.encounters,
            "notes": self.notes,
            "measurements": self.measurements,
            "immunizations": self.immunizations,
            "antecedents": self.antecedents,
            "declared_medications": self.declared_medications,
            "care_plans": self.care_plans,
            "diagnostic_reports": self.diagnostic_reports,
            "specialty_templates": self.specialty_templates,
        }[section]


class ClinicalPermissionsPayload(BaseModel):
    clinical_permissions: ClinicalPermissions

    model_config = ConfigDict(extra="forbid")


type BillingAccess = Literal["none", "granted"]
type BillingAction = Literal["billing_read", "billing_charges", "billing_review"]


class BillingPermissions(BaseModel):
    """Financial actions of D27; assistants get nothing until granted explicitly."""

    billing_read: BillingAccess = "none"
    billing_charges: BillingAccess = "none"
    billing_review: BillingAccess = "none"

    def granted(self, action: BillingAction) -> bool:
        return {
            "billing_read": self.billing_read,
            "billing_charges": self.billing_charges,
            "billing_review": self.billing_review,
        }[action] == "granted"


type ClinicalDocumentAccess = Literal["none", "granted"]
type ClinicalDocumentAction = Literal[
    "clinical_documents_read", "clinical_documents_draft"
]


class ClinicalDocumentPermissions(BaseModel):
    """Printable clinical document permissions of D29; assistants may only read or draft."""

    clinical_documents_read: ClinicalDocumentAccess = "none"
    clinical_documents_draft: ClinicalDocumentAccess = "none"

    def granted(self, action: ClinicalDocumentAction) -> bool:
        return {
            "clinical_documents_read": self.clinical_documents_read,
            "clinical_documents_draft": self.clinical_documents_draft,
        }[action] == "granted"


class ClinicalDocumentPermissionsPayload(BaseModel):
    clinical_document_permissions: ClinicalDocumentPermissions

    model_config = ConfigDict(extra="forbid")


class MemberClinicalDocumentPermissionsResponse(BaseModel):
    user_id: UUID7
    clinical_document_permissions: ClinicalDocumentPermissions
    membership_version: int


type InventoryAccess = Literal["none", "granted"]
type InventoryAction = Literal["inventory_read", "inventory_use", "inventory_manage"]


class InventoryPermissions(BaseModel):
    """Independent practice inventory permissions (D44); assistants start with none."""

    inventory_read: InventoryAccess = "none"
    inventory_use: InventoryAccess = "none"
    inventory_manage: InventoryAccess = "none"

    def granted(self, action: InventoryAction) -> bool:
        if action == "inventory_manage":
            return self.inventory_manage == "granted"
        if action == "inventory_use":
            return self.inventory_use == "granted" or self.inventory_manage == "granted"
        return (
            self.inventory_read == "granted"
            or self.inventory_use == "granted"
            or self.inventory_manage == "granted"
        )


def normalize_inventory_permissions(
    permissions: InventoryPermissions,
) -> InventoryPermissions:
    """Enforce hierarchical inventory grants (manage -> use -> read)."""
    if permissions.inventory_manage == "granted":
        return InventoryPermissions(
            inventory_read="granted",
            inventory_use="granted",
            inventory_manage="granted",
        )
    if permissions.inventory_use == "granted":
        return InventoryPermissions(
            inventory_read="granted",
            inventory_use="granted",
            inventory_manage="none",
        )
    return InventoryPermissions(
        inventory_read=permissions.inventory_read,
        inventory_use="none",
        inventory_manage="none",
    )


class InventoryPermissionsPayload(BaseModel):
    inventory_permissions: InventoryPermissions

    model_config = ConfigDict(extra="forbid")


class MemberInventoryPermissionsResponse(BaseModel):
    user_id: UUID7
    inventory_permissions: InventoryPermissions
    membership_version: int


class BillingPermissionsPayload(BaseModel):
    billing_permissions: BillingPermissions

    model_config = ConfigDict(extra="forbid")


class MemberBillingPermissionsResponse(BaseModel):
    user_id: UUID7
    billing_permissions: BillingPermissions
    membership_version: int


class MemberClinicalPermissionsResponse(BaseModel):
    user_id: UUID7
    clinical_permissions: ClinicalPermissions
    membership_version: int


class ClinicalPermissionsPatch(BaseModel):
    clinical_profile: ClinicalLevel | None = None
    conditions: ClinicalLevel | None = None
    allergies: ClinicalLevel | None = None
    encounters: ClinicalLevel | None = None
    notes: ClinicalLevel | None = None
    measurements: ClinicalLevel | None = None
    immunizations: ClinicalLevel | None = None
    antecedents: ClinicalLevel | None = None
    declared_medications: ClinicalLevel | None = None
    care_plans: ClinicalLevel | None = None
    diagnostic_reports: ClinicalLevel | None = None
    specialty_templates: ClinicalLevel | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def present_value(cls, value: ClinicalLevel | None) -> ClinicalLevel:
        if value is None:
            raise ValueError("El permiso presente no puede ser nulo")
        return value

    @model_validator(mode="after")
    def require_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El bloque de permisos requiere al menos un campo")
        return self


class ClinicalDocumentPermissionsPatch(BaseModel):
    clinical_documents_read: ClinicalDocumentAccess | None = None
    clinical_documents_draft: ClinicalDocumentAccess | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def present_value(
        cls, value: ClinicalDocumentAccess | None
    ) -> ClinicalDocumentAccess:
        if value is None:
            raise ValueError("El permiso presente no puede ser nulo")
        return value

    @model_validator(mode="after")
    def require_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El bloque de permisos requiere al menos un campo")
        return self


class InventoryPermissionsPatch(BaseModel):
    inventory_read: InventoryAccess | None = None
    inventory_use: InventoryAccess | None = None
    inventory_manage: InventoryAccess | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def present_value(cls, value: InventoryAccess | None) -> InventoryAccess:
        if value is None:
            raise ValueError("El permiso presente no puede ser nulo")
        return value

    @model_validator(mode="after")
    def require_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El bloque de permisos requiere al menos un campo")
        return self


class BillingPermissionsPatch(BaseModel):
    billing_read: BillingAccess | None = None
    billing_charges: BillingAccess | None = None
    billing_review: BillingAccess | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("*")
    @classmethod
    def present_value(cls, value: BillingAccess | None) -> BillingAccess:
        if value is None:
            raise ValueError("El permiso presente no puede ser nulo")
        return value

    @model_validator(mode="after")
    def require_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El bloque de permisos requiere al menos un campo")
        return self


class MemberPermissionsPayload(BaseModel):
    clinical_permissions: ClinicalPermissionsPatch | None = None
    clinical_document_permissions: ClinicalDocumentPermissionsPatch | None = None
    inventory_permissions: InventoryPermissionsPatch | None = None
    billing_permissions: BillingPermissionsPatch | None = None

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def require_at_least_one_block(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Se requiere al menos un bloque de permisos")

        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError("El bloque de permisos presente no puede ser nulo")

        return self


class MemberPermissionsResponse(BaseModel):
    user_id: UUID7
    clinical_permissions: ClinicalPermissions
    clinical_document_permissions: ClinicalDocumentPermissions
    inventory_permissions: InventoryPermissions
    billing_permissions: BillingPermissions
    membership_version: int

    model_config = ConfigDict(extra="forbid")


def member_permissions_from_row(row) -> MemberPermissionsResponse:
    return MemberPermissionsResponse(
        user_id=row.user_id,
        clinical_permissions=ClinicalPermissions(
            clinical_profile=row.clinical_profile_access,
            conditions=row.conditions_access,
            allergies=row.allergies_access,
            encounters=row.encounters_access,
            notes=row.notes_access,
            measurements=row.measurements_access,
            immunizations=row.immunizations_access,
            antecedents=row.antecedents_access,
            declared_medications=row.declared_medications_access,
            care_plans=row.care_plans_access,
            diagnostic_reports=row.diagnostic_reports_access,
            specialty_templates=row.specialty_templates_access,
        ),
        clinical_document_permissions=ClinicalDocumentPermissions(
            clinical_documents_read=row.clinical_documents_read_access,
            clinical_documents_draft=row.clinical_documents_draft_access,
        ),
        inventory_permissions=InventoryPermissions(
            inventory_read=row.inventory_read_access,
            inventory_use=row.inventory_use_access,
            inventory_manage=row.inventory_manage_access,
        ),
        billing_permissions=BillingPermissions(
            billing_read=row.billing_read_access,
            billing_charges=row.billing_charges_access,
            billing_review=row.billing_review_access,
        ),
        membership_version=row.version,
    )


class AccessResponse(BaseModel):
    account_id: UUID7
    user_id: UUID7
    device_id: UUID7
    role: Literal["owner", "assistant"]
    status: Literal["active", "registration_required", "revoked", "inactive"]
    permission_epoch: int
    allowed_actions: list[str]
    clinical_permissions: ClinicalPermissions
    billing_permissions: BillingPermissions = BillingPermissions()
    clinical_document_permissions: ClinicalDocumentPermissions = (
        ClinicalDocumentPermissions()
    )
    inventory_permissions: InventoryPermissions = InventoryPermissions()


class ProfessionalResponse(AdministrativeResponse):
    id: UUID7
    user_id: UUID7
    public_name: str
    license_mpps: str | None = None
    medical_board_number: str | None = None
    specialty_title: str | None = None
    professional_subtitle: str | None = None
    status: Literal["active", "inactive"]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class AccountDeviceResponse(AdministrativeResponse):
    device_id: UUID7
    display_name: str
    status: Literal["active", "revoked"]
    client_version: str
    local_schema_version: int
    last_seen_at: AwareDatetime | None
    version: int


class InvitationResponse(AdministrativeResponse):
    id: UUID7
    account_id: UUID7
    account_display_name: str | None = None
    invitee_user_id: UUID7 | None = None
    has_redeem_code: bool = False
    created_by_user_id: UUID7
    status: Literal["pending", "accepted", "revoked", "expired"]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    expires_at: AwareDatetime
    accepted_at: AwareDatetime | None
    version: int

    @field_serializer("expires_at", "accepted_at", when_used="unless-none")
    def serialize_invitation_instants(self, value: datetime) -> SerializedInstant:
        return self.serialize_instant(value)


class InvitationQuery(PageQuery):
    status: Literal["pending", "accepted", "revoked", "expired"] | None = None


class InvitationAcceptRequest(BaseModel):
    operation_id: UUID7

    model_config = ConfigDict(extra="forbid")


class InvitationCodeCreateRequest(BaseModel):
    invitation_id: UUID7

    model_config = ConfigDict(extra="forbid")


class InvitationCodeIssuedResponse(BaseModel):
    invitation: InvitationResponse
    redeem_code: str | None = None
    duplicate: bool = False

    model_config = ConfigDict(extra="forbid")


class InvitationRedeemRequest(BaseModel):
    operation_id: UUID7
    code: str = Field(min_length=1, max_length=128)

    model_config = ConfigDict(extra="forbid")


class InvitationAcceptanceResult(BaseModel):
    operation_id: UUID7
    status: Literal["accepted", "duplicate"]
    invitation_id: UUID7
    account_id: UUID7
    membership_version: int


class MemberResponse(AdministrativeResponse):
    user_id: UUID7
    display_name: str
    role: Literal["owner", "assistant"]
    status: Literal["active", "inactive"]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    version: int


class CreateInvitationPayload(BaseModel):
    invitee_user_id: UUID7

    model_config = ConfigDict(extra="forbid")


class MembershipStatusPayload(BaseModel):
    status: Literal["active", "inactive"]

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True, slots=True)
class AccountChange:
    entity_type: str
    entity_key: str | dict[str, str]
    state: BaseModel | Mapping[str, object] | None
    version: int
    audience: Literal[
        "members",
        "owner",
        "clinical_profile",
        "clinical_conditions",
        "clinical_allergies",
        "clinical_encounters",
        "clinical_notes",
        "clinical_measurements",
        "clinical_immunizations",
        "clinical_antecedents",
        "clinical_declared_medications",
        "clinical_care_plans",
        "clinical_diagnostic_reports",
        "clinical_specialty_templates",
        "billing",
        "clinical_documents",
        "inventory",
    ] = "owner"
    account_id: UUID | None = None
    previous_starts_at: datetime | None = None
    previous_ends_at: datetime | None = None
    change_kind: Literal["upsert", "remove"] = "upsert"


@dataclass(frozen=True, slots=True)
class AccountEffect:
    state: BaseModel | Mapping[str, object]
    version: int
    changes: list[AccountChange]
    permission_changed: bool


class AccountDetailsPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1)
    time_zone: str | None = Field(default=None, min_length=1)
    location_name: str | None = Field(default=None, min_length=1)
    location_address: str | None = Field(default=None, min_length=1)
    location_country: str | None = None
    location_state: str | None = Field(default=None, min_length=1)
    location_city: str | None = Field(default=None, min_length=1)

    model_config = ConfigDict(extra="forbid")

    @field_validator("location_country")
    @classmethod
    def assigned_country(cls, value: str | None) -> str | None:
        return value if value is None else AccountDetails.assigned_country(value)

    @field_validator("*")
    @classmethod
    def present_value(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("El campo presente no puede ser nulo")

        return value


class AccountPolicyPayload(BaseModel):
    no_show_grace_minutes: int | None = Field(default=None, strict=True, ge=0, le=1440)
    reminders_enabled: bool | None = Field(default=None, strict=True)
    reminder_include_appointment_link: bool | None = Field(default=None, strict=True)

    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "no_show_grace_minutes",
        "reminders_enabled",
        "reminder_include_appointment_link",
    )
    @classmethod
    def present_value(cls, value: int | bool | None) -> int | bool:
        if value is None:
            raise ValueError("El campo presente no puede ser nulo")

        return value

    @model_validator(mode="after")
    def validate_policy_combination(self) -> AccountPolicyPayload:
        if not self.model_fields_set:
            raise ValueError("La política requiere al menos un campo")
        if (
            self.reminders_enabled is False
            and self.reminder_include_appointment_link is True
        ):
            raise ValueError("El enlace automático requiere recordatorios activos")

        return self


class AccountSpecialtyModulesPayload(BaseModel):
    enabled_specialty_modules: list[SpecialtyModule]

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_modules(self) -> AccountSpecialtyModulesPayload:
        _validate_specialty_modules(self.enabled_specialty_modules)
        return self


class ProfessionalPayload(BaseModel):
    public_name: str | None = Field(default=None, min_length=1, max_length=200)
    license_mpps: str | None = Field(default=None, min_length=1, max_length=80)
    medical_board_number: str | None = Field(default=None, min_length=1, max_length=80)
    specialty_title: str | None = Field(default=None, min_length=1, max_length=160)
    professional_subtitle: str | None = Field(
        default=None, min_length=1, max_length=200
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def present_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("El cambio requiere al menos un campo")

        if "public_name" in self.model_fields_set and self.public_name is None:
            raise ValueError("El nombre público presente no puede ser nulo")

        return self


class ProfessionalQuery(PageQuery):
    status: Literal["active", "inactive"] | None = None


@dataclass(frozen=True, slots=True)
class AccountContext:
    actor: AuthenticatedActor
    account: AccountResponse
    device_status: str | None
    owner: bool
    clinical_permissions: ClinicalPermissions = dataclass_field(
        default_factory=ClinicalPermissions
    )
    billing_permissions: BillingPermissions = dataclass_field(
        default_factory=BillingPermissions
    )
    clinical_document_permissions: ClinicalDocumentPermissions = dataclass_field(
        default_factory=ClinicalDocumentPermissions
    )
    inventory_permissions: InventoryPermissions = dataclass_field(
        default_factory=InventoryPermissions
    )


def enabled_specialty_modules(context: AccountContext) -> set[str]:
    """Return the normalized set of enabled specialty modules on the account context."""
    account = getattr(context, "account", None)
    return set(getattr(account, "enabled_specialty_modules", ()) or ())


def is_general_medicine_mode(context: AccountContext) -> bool:
    """Return whether the account operates in General Medicine mode (no specialty modules enabled)."""
    return len(enabled_specialty_modules(context)) == 0


def has_dentistry_module(context: AccountContext) -> bool:
    """Return whether dentistry or standalone pediatric dentistry is active."""
    return bool(
        enabled_specialty_modules(context) & {"dentistry", "pediatric_dentistry"}
    )


def has_pediatrics_module(context: AccountContext) -> bool:
    """Return whether pediatrics or standalone pediatric dentistry is active."""
    return bool(
        enabled_specialty_modules(context) & {"pediatrics", "pediatric_dentistry"}
    )


def has_pediatric_dentistry_module(context: AccountContext) -> bool:
    """Return whether pediatric dentistry is active standalone or via pediatrics + dentistry (D42)."""
    modules = enabled_specialty_modules(context)
    return "pediatric_dentistry" in modules or {"pediatrics", "dentistry"}.issubset(
        modules
    )


def has_adolescent_medicine_module(context: AccountContext) -> bool:
    """Return whether adolescent medicine submodule is active (D31/D52)."""
    return "adolescent_medicine" in enabled_specialty_modules(context)


def has_neonatology_module(context: AccountContext) -> bool:
    """Return whether neonatology submodule is active (D31/D55)."""
    return "neonatology" in enabled_specialty_modules(context)
