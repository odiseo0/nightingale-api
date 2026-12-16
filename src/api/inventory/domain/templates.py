from collections.abc import Sequence
from typing import Literal

from pydantic import ConfigDict, Field

from src.api.inventory.domain.items import CountingUnit, ItemCategory, ItemKind
from src.core.schema import BaseModel

type TemplateProfile = Literal["general", "pediatrics", "dentistry"]


class InventoryTemplateItem(BaseModel):
    template_item_code: str
    profile: TemplateProfile
    name: str
    item_kind: ItemKind
    category: ItemCategory
    counting_unit: CountingUnit
    pack_size_note: str | None = None
    default_min_stock: int = Field(ge=0)
    default_par_level: int = Field(ge=0)
    default_location_name: str


def _t(
    code: str,
    profile: TemplateProfile,
    name: str,
    kind: ItemKind,
    category: ItemCategory,
    unit: CountingUnit,
    min_stock: int,
    par_level: int,
    location: str,
    pack_note: str | None = None,
) -> InventoryTemplateItem:
    return InventoryTemplateItem(
        template_item_code=code,
        profile=profile,
        name=name,
        item_kind=kind,
        category=category,
        counting_unit=unit,
        pack_size_note=pack_note,
        default_min_stock=min_stock,
        default_par_level=par_level,
        default_location_name=location,
    )


STARTER_TEMPLATES: tuple[InventoryTemplateItem, ...] = (
    # --- Medicina General ---
    _t("gen_gloves_m", "general", "Guantes de nitrilo talla M", "consumable", "ppe_biosafety", "box", 2, 6, "Depósito", "Caja x 100 uds."),
    _t("gen_gloves_s", "general", "Guantes de nitrilo talla S", "consumable", "ppe_biosafety", "box", 1, 4, "Depósito", "Caja x 100 uds."),
    _t("gen_masks", "general", "Tapabocas quirúrgicos descartables", "consumable", "ppe_biosafety", "box", 2, 5, "Depósito", "Caja x 50 uds."),
    _t("gen_hand_gel", "general", "Gel antibacterial alcoholado", "expirable_consumable", "ppe_biosafety", "bottle", 1, 3, "Consultorio 1", "Frasco 500 ml"),
    _t("gen_surface_disinfectant", "general", "Desinfectante de superficies (amonio cuaternario)", "expirable_consumable", "ppe_biosafety", "bottle", 1, 3, "Depósito", "Litro"),
    _t("gen_swabs_non_sterile", "general", "Hisopos de algodón no estériles", "consumable", "wound_care_injection", "pack", 2, 6, "Consultorio 1", "Paquete x 100 uds."),
    _t("gen_tongue_depressors", "general", "Bajalenguas de madera descartables", "consumable", "wound_care_injection", "box", 2, 5, "Consultorio 1", "Caja x 100 uds."),
    _t("gen_sterile_gauze", "general", "Gasas estériles 7.5 x 7.5 cm", "expirable_consumable", "wound_care_injection", "box", 2, 6, "Depósito", "Caja x 100 sobres"),
    _t("gen_syringes_3ml", "general", "Jeringas descartables 3 ml con aguja", "expirable_consumable", "wound_care_injection", "box", 1, 3, "Depósito", "Caja x 100 uds."),
    _t("gen_syringes_5ml", "general", "Jeringas descartables 5 ml con aguja", "expirable_consumable", "wound_care_injection", "box", 1, 3, "Depósito", "Caja x 100 uds."),
    _t("gen_scalpel_blades_15", "general", "Hojas de bisturí estériles #15", "expirable_consumable", "wound_care_injection", "box", 1, 2, "Depósito", "Caja x 100 uds."),
    _t("gen_alcohol_70", "general", "Alcohol isopropílico al 70%", "expirable_consumable", "wound_care_injection", "bottle", 2, 5, "Consultorio 1", "Frasco 500 ml"),
    _t("gen_chlorhexidine", "general", "Clorhexidina acuosa / solución antiséptica", "expirable_consumable", "wound_care_injection", "bottle", 1, 3, "Consultorio 1"),
    _t("gen_nacl_09", "general", "Solución fisiológica NaCl 0.9% 500 ml", "expirable_consumable", "wound_care_injection", "bottle", 2, 6, "Depósito"),
    _t("gen_micropore", "general", "Cinta adhesiva hipoalergénica (Micropore)", "consumable", "wound_care_injection", "roll", 2, 6, "Consultorio 1"),
    _t("gen_scalpel_handle_3", "general", "Mango de bisturí #3 metálico", "reusable_instrument", "reusable_instruments", "unit", 2, 2, "Esterilización"),
    _t("gen_kelly_forceps", "general", "Pinza hemostática Kelly / Mosquito", "reusable_instrument", "reusable_instruments", "unit", 2, 2, "Esterilización"),
    _t("gen_dissection_forceps", "general", "Pinza de disección con/sin dientes", "reusable_instrument", "reusable_instruments", "unit", 2, 2, "Esterilización"),
    _t("gen_iris_scissors", "general", "Tijera quirúrgica / de retiro de puntos", "reusable_instrument", "reusable_instruments", "unit", 2, 2, "Esterilización"),
    _t("gen_stethoscope", "general", "Estetoscopio clínico adulto", "reusable_instrument", "diagnostic_equipment", "unit", 1, 1, "Consultorio 1"),
    _t("gen_bp_cuff_adult", "general", "Tensiómetro con brazalete adulto", "reusable_instrument", "diagnostic_equipment", "unit", 1, 1, "Consultorio 1"),
    _t("gen_pulse_oximeter", "general", "Oxímetro de pulso digital", "reusable_instrument", "diagnostic_equipment", "unit", 1, 1, "Consultorio 1"),
    _t("gen_epinephrine", "general", "Adrenalina (Epinefrina) 1 mg/ml ampolla", "expirable_consumable", "emergency_kit", "unit", 4, 8, "Botiquín"),
    _t("gen_exam_paper", "general", "Rollo de papel desechable para camilla", "consumable", "waste_and_office", "roll", 2, 6, "Depósito"),
    _t("gen_sharps_box", "general", "Contenedor rígido para punzocortantes", "consumable", "waste_and_office", "unit", 2, 4, "Consultorio 1"),
    _t("gen_bio_bags_red", "general", "Bolsas rojas de residuos biocontaminados", "consumable", "waste_and_office", "pack", 2, 5, "Depósito", "Paquete x 25 uds."),
    # --- Pediatría ---
    _t("ped_otoscope_tips_sm", "pediatrics", "Conos desechables pediátricos para otoscopio", "consumable", "specialty_supplies", "pack", 2, 5, "Consultorio 1", "Paquete x 100 uds."),
    _t("ped_tongue_depressors_sm", "pediatrics", "Bajalenguas pediátricos", "consumable", "specialty_supplies", "box", 1, 4, "Consultorio 1", "Caja x 100 uds."),
    _t("ped_spacer_chamber", "pediatrics", "Cámara espaciadora pediátrica con mascarilla", "reusable_instrument", "specialty_supplies", "unit", 1, 2, "Consultorio 1"),
    _t("ped_neb_mask", "pediatrics", "Kit de mascarilla de nebulización pediátrica", "expirable_consumable", "specialty_supplies", "kit", 2, 6, "Depósito"),
    _t("ped_bp_cuffs_ped", "pediatrics", "Brazaletes pediátrico y neonatal para tensiómetro", "reusable_instrument", "diagnostic_equipment", "set", 1, 1, "Consultorio 1"),
    _t("ped_infant_scale", "pediatrics", "Balanza pesa-bebés digital", "reusable_instrument", "diagnostic_equipment", "unit", 1, 1, "Consultorio 1"),
    _t("ped_anthro_tape", "pediatrics", "Cinta métrica antropométrica (perímetro cefálico)", "reusable_instrument", "diagnostic_equipment", "unit", 1, 2, "Consultorio 1"),
    _t("ped_syringes_1ml", "pediatrics", "Jeringas 1 ml tuberculina / vacunación", "expirable_consumable", "wound_care_injection", "box", 1, 3, "Depósito", "Caja x 100 uds."),
    _t("ped_ors_sachets", "pediatrics", "Sobres de sales de rehidratación oral", "expirable_consumable", "emergency_kit", "box", 1, 2, "Botiquín"),
    _t("ped_salbutamol_neb", "pediatrics", "Salbutamol solución para nebulizar", "expirable_consumable", "emergency_kit", "bottle", 1, 2, "Botiquín"),
    # --- Odontología ---
    _t("den_anesthetic_carpules", "dentistry", "Carpules de anestesia dental (Lidocaína / Articaína)", "expirable_consumable", "specialty_supplies", "box", 2, 5, "Depósito", "Caja x 50 carpules"),
    _t("den_needles_short", "dentistry", "Agujas dentales cortas descartables", "expirable_consumable", "specialty_supplies", "box", 1, 3, "Depósito", "Caja x 100 uds."),
    _t("den_cotton_rolls", "dentistry", "Rollos de algodón dental", "consumable", "specialty_supplies", "pack", 2, 6, "Consultorio 1", "Paquete x 500 uds."),
    _t("den_saliva_ejectors", "dentistry", "Eyectores de saliva descartables", "consumable", "specialty_supplies", "pack", 2, 6, "Consultorio 1", "Paquete x 100 uds."),
    _t("den_etch_gel", "dentistry", "Ácido grabador fosfórico 37% en jeringa", "expirable_consumable", "specialty_supplies", "unit", 2, 4, "Consultorio 1"),
    _t("den_adhesive", "dentistry", "Adhesivo dental universal", "expirable_consumable", "specialty_supplies", "bottle", 1, 2, "Consultorio 1"),
    _t("den_composite_a2", "dentistry", "Resina compuesta fotopolimerizable tono A2", "expirable_consumable", "specialty_supplies", "unit", 2, 4, "Consultorio 1"),
    _t("den_fluoride_varnish", "dentistry", "Barniz de flúor tópico (5% NaF)", "expirable_consumable", "specialty_supplies", "pack", 1, 3, "Depósito"),
    _t("den_pit_fissure_sealant", "dentistry", "Sellante de fosas y fisuras fotopolimerizable", "expirable_consumable", "specialty_supplies", "unit", 1, 3, "Consultorio 1"),
    _t("den_sterilization_pouches", "dentistry", "Bolsas autosellables para autoclave", "consumable", "ppe_biosafety", "box", 1, 3, "Esterilización", "Caja x 200 uds."),
    _t("den_exam_kit", "dentistry", "Set básico dental (espejo, explorador #23, pinza algodonera)", "reusable_instrument", "reusable_instruments", "set", 6, 8, "Esterilización"),
    _t("den_perio_probe", "dentistry", "Sonda periodontal milimetrada", "reusable_instrument", "reusable_instruments", "unit", 3, 4, "Esterilización"),
    _t("den_forceps_set", "dentistry", "Juego de fórceps y elevadores de exodoncia", "reusable_instrument", "reusable_instruments", "set", 1, 1, "Esterilización"),
)


def templates_for_profiles(
    profiles: Sequence[TemplateProfile],
) -> list[InventoryTemplateItem]:
    wanted = set(profiles)
    return [item for item in STARTER_TEMPLATES if item.profile in wanted]


class InventoryTemplateQuery(BaseModel):
    profile: TemplateProfile | None = None

    model_config = ConfigDict(extra="forbid")


class ApplyInventoryTemplatePayload(BaseModel):
    profiles: list[TemplateProfile] = Field(min_length=1, max_length=3)

    model_config = ConfigDict(extra="forbid")


class ApplyInventoryTemplateResult(BaseModel):
    created_items: int = Field(ge=0)
    skipped_existing_items: int = Field(ge=0)
    created_locations: int = Field(ge=0)
