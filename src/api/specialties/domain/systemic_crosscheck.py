import unicodedata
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
        "allergies", "declared_medications", "conditions", "antecedents", "prescription_plan"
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
    "enoxaparina",
    "clopidogrel",
    "aspirina",
    "acido acetilsalicilico",
    "anticoagulante",
)
_BISPHOSPHONATE_TERMS = (
    "alendronato",
    "risedronato",
    "ibandronato",
    "zoledronato",
    "acido zoledronico",
    "pamidronato",
    "bifosfonato",
    "denosumab",
)
_PENICILLIN_TERMS = (
    "penicilina",
    "amoxicilina",
    "ampicilina",
    "betalactamico",
)
_LATEX_TERMS = ("latex", "guante")
_ANESTHETIC_TERMS = (
    "lidocaina",
    "articaina",
    "mepivacaina",
    "bupivacaina",
    "prilocaina",
    "anestesico",
    "anestesia",
)
_PREGNANCY_TERMS = ("embarazo", "gestacion", "gestante", "prenatal")
_HTN_TERMS = ("hipertension", "hta", "presion arterial alta")
_DIABETES_TERMS = ("diabetes", "dm1", "dm2", "hiperglucemia")


def _matching_terms(texts: list[str], keywords: tuple[str, ...]) -> list[str]:
    matches: list[str] = []
    for raw in texts:
        norm = _normalize(raw)
        if not norm:
            continue
        for kw in keywords:
            if kw in norm and raw not in matches:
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
    planned_procedure: str | None = None,
    planned_analgesic: str | None = None,
    planned_duration_days: int | None = None,
) -> DentalSystemicCrosscheckResponse:
    """Pure, non-blocking dental systemic cross-check (SC-O03 / D40)."""
    alerts: list[DentalSystemicAlert] = []
    clinical_context = [*condition_texts, *antecedent_texts]

    if matched := _matching_terms(medication_texts, _ANTICOAGULANT_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="anticoagulant_bleeding_risk",
                source_section="declared_medications",
                matched_terms=matched,
                message="Antecedente de anticoagulación/antiagregación: evaluar riesgo hemorrágico y hemostasia local.",
            )
        )

    if matched := _matching_terms(medication_texts, _BISPHOSPHONATE_TERMS):
        alerts.append(
            DentalSystemicAlert(
                code="bisphosphonate_onj_risk",
                source_section="declared_medications",
                matched_terms=matched,
                message="Exposición a bifosfonatos/antirresortivos: riesgo de osteonecrosis maxilar en procedimientos invasivos.",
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

    if matched := _matching_terms(allergy_texts, _LATEX_TERMS):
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
                message="Embarazo registrado: ajustar fármacos, radioprotección y momento de procedimientos electivos.",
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
    if "ketorolaco" in analgesic_norm or "ketorolac" in analgesic_norm:
        if planned_duration_days is None or planned_duration_days > 5:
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
