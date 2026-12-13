from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .l0_practice import build_level_0
from .l1_pediatrics_scheduling import build_pediatrics_level_1
from .l1_scheduling import build_level_1
from .l2_patients import build_level_2
from .l2_pediatrics_patients import build_pediatrics_level_2
from .l3_appointments import build_level_3
from .l3_pediatrics_appointments import build_pediatrics_level_3

if TYPE_CHECKING:
    from ..engine import SeedContext

LevelBuilder = Callable[["SeedContext"], None]

PROFILE_LEVEL_BUILDERS: dict[str, dict[int, LevelBuilder]] = {
    "general_medicine": {
        0: build_level_0,
        1: build_level_1,
        2: build_level_2,
        3: build_level_3,
    },
    "pediatrics": {
        0: build_level_0,
        1: build_pediatrics_level_1,
        2: build_pediatrics_level_2,
        3: build_pediatrics_level_3,
    },
}

LEVEL_BUILDERS = PROFILE_LEVEL_BUILDERS["general_medicine"]

LEVEL_DESCRIPTIONS = {
    0: "Consulta independiente, dispositivos, invitación del asistente y permisos clínicos",
    1: "Catálogo de servicios, ofertas, horarios habituales, excepción y bloqueos",
    2: "Pacientes, contactos, relaciones compartidas y casos borde",
    3: "Agenda y ciclo de vida completo de citas (pasado, día denso, reprogramación y futuro)",
}


def builders_for_profile(profile: str) -> dict[int, LevelBuilder]:
    if profile not in PROFILE_LEVEL_BUILDERS:
        raise ValueError(f"Perfil desconocido: {profile}")
    return PROFILE_LEVEL_BUILDERS[profile]
