from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class InvalidCredential:
    pass


@dataclass(frozen=True, slots=True)
class AccessDenied:
    pass


@dataclass(frozen=True, slots=True)
class IdentityProviderUnavailable:
    pass


@dataclass(frozen=True, slots=True)
class DeviceNotFound:
    device_id: UUID


@dataclass(frozen=True, slots=True)
class IdentityAlreadyExists:
    pass


@dataclass(frozen=True, slots=True)
class RegistrationInputInvalid:
    pass


@dataclass(frozen=True, slots=True)
class RegistrationRateLimited:
    retry_after_seconds: int = 60
