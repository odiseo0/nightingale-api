import calendar
import re
import unicodedata
from datetime import date
from typing import Literal

from pydantic import UUID7, AwareDatetime, ConfigDict, Field

from src.core.schema import BaseModel

SystemicAlertCode = Literal[
    "anticoagulant_bleeding_risk",
    "bisphosphonate_onj_risk",
    "penicillin_allergy",
    "latex_allergy",
    "anesthetic_allergy",
    "pregnancy_precaution",
    "hypertension_vasoconstrictor_precaution",
    "diabetes_healing_infection_precaution",
    "ketorolac_duration_ceiling",
]


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


class DentalSystemicAlert(BaseModel):
    code: SystemicAlertCode
    severity: Literal["info", "warning"] = "warning"
    source_section: Literal[
        "allergies",
        "declared_medications",
        "conditions",
        "antecedents",
        "prescription_plan",
    ]
    matched_terms: list[str] = Field(default_factory=list)
    message: str

    model_config = ConfigDict(extra="forbid", validate_default=True)


class DentalSystemicCrosscheckQuery(BaseModel):
    planned_procedure: str | None = Field(default=None, min_length=1)
    planned_analgesic: str | None = Field(default=None, min_length=1)
    planned_duration_days: int | None = Field(default=None, ge=1, le=60)

    model_config = ConfigDict(extra="forbid")


class DentalSystemicCrosscheckResponse(BaseModel):
    patient_id: UUID7
    evaluated_at: AwareDatetime
    missing_read_sections: list[str] = Field(default_factory=list)
    alerts: list[DentalSystemicAlert] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", validate_default=True)


_ANTICOAGULANT_TERMS = (
    "warfarina",
    "warfarin",
    "acenocumarol",
    "rivaroxaban",
    "apixaban",
    "dabigatran",
    "edoxaban",
    "heparina",
    "heparin",
    "enoxaparina",
    "enoxaparin",
    "clopidogrel",
    "aspirina",
    "aspirin",
    "acido acetilsalicilico",
    "acetylsalicylic acid",
    "anticoagulante",
    "anticoagulant",
)
_BISPHOSPHONATE_TERMS = (
    "alendronato",
    "alendronate",
    "risedronato",
    "risedronate",
    "ibandronato",
    "ibandronate",
    "zoledronato",
    "zoledronate",
    "acido zoledronico",
    "zoledronic acid",
    "pamidronato",
    "pamidronate",
    "bifosfonato",
    "bisphosphonate",
    "denosumab",
)
_PENICILLIN_TERMS = (
    "penicilina",
    "penicillin",
    "amoxicilina",
    "amoxicillin",
    "ampicilina",
    "ampicillin",
    "betalactamico",
    "beta-lactam",
    "betalactam",
)
_LATEX_TERMS = ("latex",)
_LATEX_NEGATIONS = (
    "sin latex",
    "libre de latex",
    "latex free",
    "latex-free",
    "no latex",
    "niega alergia al latex",
    "niega latex",
    "negativo a latex",
    "denies latex",
    "no latex allergy",
)
_ANESTHETIC_TERMS = (
    "lidocaina",
    "lidocaine",
    "articaina",
    "articaine",
    "mepivacaina",
    "mepivacaine",
    "bupivacaina",
    "bupivacaine",
    "prilocaina",
    "prilocaine",
    "anestesico",
    "anesthetic",
    "anaesthetic",
    "anestesia",
)
_PREGNANCY_TERMS = (
    "embarazo",
    "gestacion",
    "gestante",
    "prenatal",
    "pregnancy",
    "pregnant",
)
_HTN_TERMS = (
    "hipertension",
    "hypertension",
    "hta",
    "presion arterial alta",
    "high blood pressure",
)
_DIABETES_TERMS = ("diabetes", "dm1", "dm2", "hiperglucemia")
_INVASIVE_PROCEDURE_TERMS = (
    "exodoncia",
    "extraccion",
    "extraction",
    "cirugia",
    "surgery",
    "surgical",
    "implante",
    "implant",
    "curetaje",
    "periodontal",
    "biopsia",
    "biopsy",
)


def parse_clinical_date_end(value: str) -> date | None:
    parts = value.split("-")
    try:
        nums = [int(p) for p in parts]
        if len(nums) == 1:
            return date(nums[0], 12, 31)
        if len(nums) == 2:
            last_day = calendar.monthrange(nums[0], nums[1])[1]
            return date(nums[0], nums[1], last_day)
        if len(nums) == 3:
            return date(nums[0], nums[1], nums[2])
    except ValueError:
        return None
    return None


def _term_matches(norm: str, kw: str) -> bool:
    if len(kw) <= 4:
        return re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", norm) is not None
    return re.search(rf"(?<!\w){re.escape(kw)}", norm) is not None


def _matching_terms(
    texts: list[str],
    keywords: tuple[str, ...],
    *,
    exclude_phrases: tuple[str, ...] = (),
) -> list[str]:
    matches: list[str] = []
    for raw in texts:
        norm = _normalize(raw)
        if not norm:
            continue
        if exclude_phrases and any(neg in norm for neg in exclude_phrases):
            continue
        for kw in keywords:
            if _term_matches(norm, kw) and raw not in matches:
                matches.append(raw)
                break
    return matches


def evaluate_dental_systemic_crosscheck(
    *,
    patient_id: UUID7,
    evaluated_at: AwareDatetime,
    allergy_texts: list[str],
    medication_texts: list[str],
    condition_texts: list[str],
    antecedent_texts: list[str],
    missing_read_sections: list[str],
    historical_medication_texts: list[str] | None = None,
    planned_procedure: str | None = None,
    planned_analgesic: str | None = None,
    planned_duration_days: int | None = None,
) -> DentalSystemicCrosscheckResponse:
    """Pure, non-blocking dental systemic cross-check (SC-O03 / D40)."""
    alerts: list[DentalSystemicAlert] = []
    clinical_context = [*condition_texts, *antecedent_texts]
    proc_norm = _normalize(planned_procedure)
    invasive_note = ""
    if planned_procedure and any(
        _term_matches(proc_norm, kw) for kw in _INVASIVE_PROCEDURE_TERMS
    ):
        invasive_note = f" (procedimiento previsto: {planned_procedure.strip()})"

    if matched := _matching_terms(medication_texts, _ANTICOAGULANT_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="anticoagulant_bleeding_risk",
                source_section="declared_medications",
                matched_terms=matched,
                message=(
                    "Antecedente de anticoagulación/antiagregación: evaluar riesgo hemorrágico y hemostasia local"
                    f"{invasive_note}."
                ),
            )
        )

    bisphosphonate_texts = [*medication_texts, *(historical_medication_texts or [])]
    if matched := _matching_terms(bisphosphonate_texts, _BISPHOSPHONATE_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="bisphosphonate_onj_risk",
                source_section="declared_medications",
                matched_terms=matched,
                message=(
                    "Exposición a bifosfonatos/antirresortivos: riesgo de osteonecrosis maxilar en procedimientos invasivos"
                    f"{invasive_note}."
                ),
            )
        )

    if matched := _matching_terms(allergy_texts, _PENICILLIN_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="penicillin_allergy",
                source_section="allergies",
                matched_terms=matched,
                message="Alergia a penicilinas registrada: considerar alternativas (clindamicina o azitromicina) según criterio clínico.",
            )
        )

    if matched := _matching_terms(
        allergy_texts, _LATEX_TERMS, exclude_phrases=_LATEX_NEGATIONS
    ):
        alerts.append(
            DentalSystemicAlert(
                code="latex_allergy",
                source_section="allergies",
                matched_terms=matched,
                message="Alergia al látex registrada: usar guantes y dique de goma libres de látex.",
            )
        )

    if matched := _matching_terms(allergy_texts, _ANESTHETIC_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="anesthetic_allergy",
                source_section="allergies",
                matched_terms=matched,
                message="Alergia/intolerancia a anestésicos locales registrada: verificar fármaco y excipientes antes de infiltrar.",
            )
        )

    if matched := _matching_terms(clinical_context, _PREGNANCY_TERMS):
        section: Literal["conditions", "antecedents"] = (
            "conditions"
            if _matching_terms(condition_texts, _PREGNANCY_TERMS)
            else "antecedents"
        )
        alerts.append(
            DentalSystemicAlert(
                code="pregnancy_precaution",
                source_section=section,
                matched_terms=matched,
                message=(
                    "Embarazo registrado: ajustar fármacos, radioprotección y momento de procedimientos electivos"
                    f"{invasive_note}."
                ),
            )
        )

    if matched := _matching_terms(clinical_context, _HTN_TERMS):
        section_htn: Literal["conditions", "antecedents"] = (
            "conditions"
            if _matching_terms(condition_texts, _HTN_TERMS)
            else "antecedents"
        )
        alerts.append(
            DentalSystemicAlert(
                code="hypertension_vasoconstrictor_precaution",
                source_section=section_htn,
                matched_terms=matched,
                message="Hipertensión arterial registrada: controlar presión previa y dosificar vasoconstrictor según estado clínico.",
            )
        )

    if matched := _matching_terms(clinical_context, _DIABETES_TERMS):
        section_dm: Literal["conditions", "antecedents"] = (
            "conditions"
            if _matching_terms(condition_texts, _DIABETES_TERMS)
            else "antecedents"
        )
        alerts.append(
            DentalSystemicAlert(
                code="diabetes_healing_infection_precaution",
                source_section=section_dm,
                matched_terms=matched,
                message="Diabetes registrada: vigilar control glucémico, cicatrización y riesgo infeccioso.",
            )
        )

    analgesic_norm = _normalize(planned_analgesic)
    if ("ketorolaco" in analgesic_norm or "ketorolac" in analgesic_norm) and (
        planned_duration_days is None or planned_duration_days > 5
    ):
        alerts.append(
            DentalSystemicAlert(
                code="ketorolac_duration_ceiling",
                source_section="prescription_plan",
                matched_terms=[planned_analgesic or "ketorolaco"],
                message="Ketorolaco: respetar tope máximo de 3–5 días por riesgo gastrointestinal y renal.",
            )
        )

    return DentalSystemicCrosscheckResponse(
        patient_id=patient_id,
        evaluated_at=evaluated_at,
        missing_read_sections=missing_read_sections,
        alerts=alerts,
    )
