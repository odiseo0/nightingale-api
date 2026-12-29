"""Automated quality gate for the Vademecum dataset."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI", "postgresql+asyncpg://local:local@localhost:5432/local"
)

from src.api.vademecum.application.import_cases import validate_vademecum
from src.api.vademecum.domain.monographs import Monograph

DATASET_PATH = ROOT / "vademecum" / "vademecum_venezuela_2026-11-03.json"
MONOGRAPHS_DIR = ROOT / "vademecum" / "monographs"


TRAILING_PREP_WORDS = {
    "de",
    "la",
    "el",
    "los",
    "las",
    "del",
    "al",
    "con",
    "por",
    "para",
    "en",
    "a",
    "y",
    "o",
    "u",
    "un",
    "una",
    "se",
    "sobre",
    "su",
    "sus",
    "ser",
    "dar",
    "que",
    "como",
    "más",
    "sin",
    "entre",
    "no",
    "si",
    "ni",
    "este",
    "esta",
    "es",
    "son",
    "puede",
    "pueden",
    "debe",
    "deben",
    "ha",
    "han",
    "cuando",
    "durante",
    "hacia",
    "hasta",
    "desde",
    "cuyo",
    "cuya",
    "tras",
    "bajo",
}

NARRATIVE_AGENT_STARTS = (
    "no se ",
    "se han ",
    "se ha ",
    "los pacientes ",
    "el ",
    "la ",
    "los ",
    "las ",
    "cuando ",
    "si ",
    "en ",
    "este ",
    "esta ",
    "debido ",
    "durante ",
    "aunque ",
    "para ",
    "al ",
    "como ",
    "por ",
    "tras ",
    "después ",
    "antes ",
)

CORRUPT_Q_RE = re.compile(r"\?")
BRAND_RESIDUAL_RE = re.compile(
    r"\b(Seacross|Reig Jofre|Tevagen|Normogen|Ganfort|Combigan|Dr\.?\s*Reddys|Vivanta|"
    r"B\.?\s*Braun|Braun|Viatris|Abamed|Pfizer|Baxter|Krka|Iso-Lacer|Resincolestiramina)\b"
)
EXPLICIT_CI_RE = re.compile(
    r"\b(?:est[aá]n?\s+contraindicad[oa]s?|contraindicad[oa]s?\s+(?:en|durante|si)|"
    r"no\s+debe(?:n)?\s+(?:ser\s+)?(?:administrarse|utilizarse|usarse|emplearse|tomarse|recibir)"
    r"(?!\s+(?:más\s+de|a\s+menos\s+que|a\s+no\s+ser\s+que|salvo\s+que|excepto\s+si|repetirse))|"
    r"no\s+se\s+debe(?:n)?\s+(?:administrar|utilizar|usar|emplear)"
    r"(?!\s+(?:más\s+de|a\s+menos\s+que|a\s+no\s+ser\s+que|salvo\s+que|excepto\s+si))|"
    r"no\s+(?:lo|la|los|las)\s+deben\s+(?:tomar|usar|utilizar)|"
    r"prohibid[oa]|categor[ií]a\s+X\b)\b",
    re.IGNORECASE,
)
NEGATED_CI_RE = re.compile(
    r"\bno\s+est[aá]n?\s+contraindicad|\bsalvo\s+que\s+est[eé]\s+contraindicad|"
    r"\ba\s+menos\s+que\s+est[eé]\s+contraindicad|\bexcepto\s+cuando\s+est[eé]\s+contraindicad|"
    r"\ba\s+menos\s+que\s+sea\s+claramente\s+necesari[oa]|\ba\s+no\s+ser\s+que\s+(?:la\s+situaci[oó]n|el\s+estado|el\s+beneficio)",
    re.IGNORECASE,
)
EXCIPIENT_RESIDUAL_RE = re.compile(
    r"(?:^(?:Este medicamento contiene|Cada\s+(?:comprimido|cápsula|ampolla|ml|sobre|vial)\b)|"
    r"\bcontiene\s+(?:lactosa|sacarosa|sorbitol|fructosa|glucosa|manitol|propilenglicol|"
    r"etanol|alcohol\s+benc[ií]lico|aspartamo|aceite\s+de\s+ricino|rojo\s+cochinilla|"
    r"amarillo\s+anaranjado|menos\s+de\s+1\s+mmol\s+de\s+sodio)\b)",
    re.IGNORECASE,
)


def run_audit() -> list[str]:
    raw = DATASET_PATH.read_bytes()
    validate_vademecum(raw)
    data = json.loads(raw)
    monographs = data["monographs"]
    errors: list[str] = []

    def check_str(val: str, context: str, check_brand_and_q: bool = True) -> None:
        if re.search(r"\bPublicidad\b", val, re.IGNORECASE):
            errors.append(f"Publicidad found at {context}")
        if re.search(
            r"notificaram\.es|Sistema Español de Farmacovigilancia", val, re.IGNORECASE
        ):
            errors.append(f"Pharmacovigilance notice found at {context}")
        if check_brand_and_q:
            if "¿" not in val and CORRUPT_Q_RE.search(val):
                errors.append(f"Corrupted '?' symbol at {context}: {val[:80]!r}")
            if BRAND_RESIDUAL_RE.search(val):
                errors.append(f"Residual brand/manufacturer at {context}")
            if "este medicamento" in val.lower():
                errors.append(f"Residual 'este medicamento' at {context}")
            if re.search(r"(?<!\.)\.\.(?!\.)|\.{4,}|,,|;;", val):
                errors.append(
                    f"Broken punctuation ('..' / '....' / ',,' / ';;') at {context}"
                )
            if re.search(r"\(\s*\)", val):
                errors.append(f"Empty parentheses '()' at {context}")

    supp_file_path = ROOT / "vademecum" / "supplementary_ingredient_data.json"
    supp_ext = json.loads(supp_file_path.read_text(encoding="utf-8"))
    main_ids = {m["id"] for m in monographs}
    for entry in data.get("supplementaryIngredients", []):
        if entry.get("monographGenerated") and entry["ingredientId"] not in main_ids:
            errors.append(
                f"supplementaryIngredients marks deleted/merged {entry['ingredientId']} as generated"
            )
    for entry in supp_ext.get("ingredients", []):
        if entry.get("monographGenerated") and entry["ingredientId"] not in main_ids:
            errors.append(
                f"supplementary_ingredient_data.json marks deleted/merged {entry['ingredientId']} as generated"
            )

    for m in monographs:
        mid = m["id"]
        Monograph.model_validate(m)

        # Base ID must not be overwritten with a salt name
        if any(
            w in m["name"].lower() for w in ("clorhidrato", "hidrocloruro", "sódic")
        ) and not any(
            w in mid for w in ("clorhidrato", "hidrocloruro", "sodic", "sodio")
        ):
            errors.append(f"Salt name mismatch on base ID {mid}: {m['name']!r}")
        if mid == "esomeprazol-magnesico-trihidrato" and "sódico" in m["name"].lower():
            errors.append(f"Wrong salt name on {mid}: {m['name']!r}")

        ov = m["therapeuticOverview"]
        check_str(ov, f"{mid}.therapeuticOverview")
        if (
            ":;" in ov
            or ";:" in ov
            or ov.rstrip().endswith(":")
            or re.search(r"\b(?:para|en|de|como|con);\s", ov, re.IGNORECASE)
            or ov.lower().strip(".") in ("adultos", "niños", "población pediátrica")
            or ("indicado en:" in ov.lower() and ov.lower().count("indicado") >= 2)
        ):
            errors.append(f"Malformed therapeuticOverview at {mid}: {ov[:90]!r}")

        moa = m["mechanismOfAction"]
        check_str(moa, f"{mid}.mechanismOfAction")
        if re.search(
            r"^(?:Grupo\s+(?:farmaco)?terap[eé]utico|C[oó]digo\s+ATC)",
            moa[:120],
            re.IGNORECASE,
        ) or re.search(r"\bC[oó]digo\s+ATC\s*:", moa[:280], re.IGNORECASE):
            errors.append(f"SmPC header boilerplate in mechanismOfAction at {mid}")

        for i, ind in enumerate(m["indications"]):
            check_str(ind["name"], f"{mid}.indications[{i}]")
            if (
                len(ind["name"]) < 5
                or ind["name"].startswith(("-", "•", "·"))
                or ind["name"].lower() in ("adultos", "niños", "población pediátrica")
            ):
                errors.append(f"Garbage indication at {mid}[{i}]: {ind['name']!r}")
        for i, al in enumerate(m["alerts"]):
            check_str(al["description"], f"{mid}.alerts[{i}]")
            if al["name"].strip().lower() == "requiere visado":
                errors.append(f"Spanish SNS alert 'Requiere Visado' at {mid}")
        for r in m["referenceSpecialties"]:
            if r["name"].strip().lower() == "medicamentos":
                errors.append(f"Garbage referenceSpecialty 'Medicamentos' at {mid}")
            if "()" in r["name"]:
                errors.append(
                    f"Empty '()' in referenceSpecialty at {mid}: {r['name']!r}"
                )

        for i, p in enumerate(m["posology"]):
            d = p["usualDose"].strip()
            check_str(d, f"{mid}.posology[{i}]")
            if p["commonAdjustments"]:
                check_str(
                    p["commonAdjustments"], f"{mid}.posology[{i}].commonAdjustments"
                )
            if "buccal use" in p["route"].lower():
                errors.append(f"English route text at {mid}[{i}]: {p['route']!r}")
            if (
                not d
                or d.endswith(":")
                or re.match(r"^(?:vía\s+\w+\.?\s*)?posolog[íi]a\.?$", d, re.IGNORECASE)
            ):
                errors.append(f"Empty/heading-only posology at {mid}[{i}]")
            has_signal = bool(
                re.search(
                    r"\d+\s*(?:mg|g|mcg|µg|ml|l|ui|mEq|%|kg|gotas?|comprimidos?|cápsulas?|ampollas?|inhalaciones?|puff|veces|horas?|h\b|días?|semanas?)"
                    r"|no requiere ajuste|misma que para|contraindicad|no se recomienda|no debe|individualiz|aplicar|dosis única|según (?:criterio|respuesta|niveles|peso)",
                    d,
                    re.IGNORECASE,
                )
            )
            if not has_signal and len(d) < 120:
                errors.append(f"Header-only posology without dose at {mid}[{i}]: {d!r}")
            if (
                p["population"] == "Insuficiencia renal"
                and len(d) < 80
                and "función renal normal" in d.lower()
            ):
                errors.append(f"Inverted renal posology at {mid}[{i}]")

        for k, v in m["specialPopulations"].items():
            dt = v["detail"].strip()
            check_str(dt, f"{mid}.specialPopulations.{k}")
            if (
                v["status"] == "dose_adjustment_required"
                and "sin ajuste" in v["label"].lower()
            ):
                errors.append(
                    f"Contradiction dose_adjustment_required + Sin ajuste at {mid}.{k}"
                )
            if v["status"] == "no_data" and dt:
                errors.append(
                    f"no_data with non-empty detail at {mid}.{k}: {dt[:60]!r}"
                )
            if v["status"] in (
                "review_required",
                "caution",
                "safe",
                "assess_risk_benefit",
                "no_adjustment",
            ):
                for sent in re.split(r"(?<=[.!?])\s+|\n+", dt):
                    if (
                        sent
                        and EXPLICIT_CI_RE.search(sent)
                        and not NEGATED_CI_RE.search(sent)
                    ):
                        errors.append(
                            f"Unflagged contraindication in {mid}.{k} (status={v['status']})"
                        )
                        break
            if v["status"] == "contraindicated" and not (
                any(
                    EXPLICIT_CI_RE.search(s) and not NEGATED_CI_RE.search(s)
                    for s in re.split(r"(?<=[.!?])\s+|\n+", dt)
                )
                or "contraindicad" in v["label"].lower()
                or "ci" in v["label"].lower()
            ):
                errors.append(
                    f"Contradiction status=contraindicated with non-CI label/detail at {mid}.{k}: {v['label']!r}"
                )
            if (
                k == "pregnancy"
                and v["status"] not in ("contraindicated", "not_recommended")
                and v.get("trimesters")
            ):
                errors.append(
                    f"Non-contraindicated pregnancy has trimesters at {mid}: status={v['status']} tr={v['trimesters']}"
                )

        for i, c in enumerate(m["safety"]["contraindications"]):
            check_str(c["description"], f"{mid}.contraindications[{i}]")
            check_str(c["title"], f"{mid}.contraindications[{i}].title")
            if re.match(r"^Contraindicaci[oó]n\s+\d+$", c["title"]):
                errors.append(f"Generic CI title at {mid}[{i}]")
            if (
                c["title"].startswith(("-", "•", "·", "*"))
                or c["description"].startswith(("-", "•", "·", "*"))
                or (c["description"] and c["description"][0].islower())
            ):
                errors.append(f"Malformed CI formatting at {mid}[{i}]")

        for i, prec in enumerate(m["safety"]["precautions"]):
            check_str(prec, f"{mid}.precautions[{i}]")
            if EXCIPIENT_RESIDUAL_RE.search(prec):
                errors.append(
                    f"Residual excipient precaution at {mid}[{i}]: {prec[:60]!r}"
                )

        for i, it in enumerate(m["safety"]["interactions"]):
            ag = it["agent"].strip()
            ds = it["description"].strip()
            check_str(ag, f"{mid}.interactions[{i}].agent")
            check_str(ds, f"{mid}.interactions[{i}].description")
            if ag.lower() == "información no disponible":
                errors.append(f"'Información no disponible' interaction at {mid}[{i}]")
            if not ds or (ds.startswith("[") and ds.endswith("]")):
                errors.append(
                    f"Empty/bracket-only interaction description at {mid}[{i}]"
                )
            if ag and (
                ag[0].islower() or ag.startswith(("-", "•", "·", "*", "(", "["))
            ):
                errors.append(f"Malformed interaction agent at {mid}[{i}]: {ag!r}")
            words = ag.lower().split()
            if words and words[-1].rstrip(",;.:") in TRAILING_PREP_WORDS:
                errors.append(f"Truncated interaction agent at {mid}[{i}]: {ag!r}")
            if ag.lower().startswith(NARRATIVE_AGENT_STARTS) and (
                len(ag) > 38 or len(words) >= 6
            ):
                errors.append(
                    f"Narrative sentence as interaction agent at {mid}[{i}]: {ag!r}"
                )

        for i, ae in enumerate(m["safety"]["adverseEffects"]):
            check_str(ae["name"], f"{mid}.adverseEffects[{i}]")
            if re.search(r"[†‡§¶#]", ae["name"]):
                errors.append(
                    f"Footnote symbol in AE name at {mid}[{i}]: {ae['name']!r}"
                )
            if re.match(
                r"^(?:no\s+conocida[s]?|muy\s+frecuente[s]?|frecuente[s]?|poco\s+frecuente[s]?|rara[s]?|muy\s+rara[s]?|desconocida[s]?)\**$",
                ae["name"].strip(),
                re.IGNORECASE,
            ):
                errors.append(
                    f"Frequency label as AE name at {mid}[{i}]: {ae['name']!r}"
                )
            if re.match(
                r"^(?:Tabla de reacciones adversas|Es de prever que la frecuencia|En general .* buena tolerancia|Descripción de (?:las |algunas )?reacciones adversas|Población pediátrica$)\b",
                ae["name"],
                re.IGNORECASE,
            ):
                errors.append(f"Introductory prose in adverseEffects at {mid}[{i}]")
            if ae["system"].endswith(":") or re.search(
                r"\b(?:del|de|la|y)$", ae["system"]
            ):
                errors.append(f"Truncated AE system '{ae['system']}' at {mid}[{i}]")

        for pk_name, pk_val in m["pharmacologicalProfile"].items():
            check_str(
                pk_val["summary"], f"{mid}.pharmacologicalProfile.{pk_name}.summary"
            )
            check_str(
                pk_val["detail"], f"{mid}.pharmacologicalProfile.{pk_name}.detail"
            )

        sid_set = {s["id"] for s in m["sources"]}
        for pr in m["provenance"]:
            if pr["sourceId"] not in sid_set:
                errors.append(
                    f"Orphan provenance sourceId {pr['sourceId']!r} at {mid}.{pr['path']}"
                )

        for s in m["sources"]:
            url = s["url"]
            if "vademecum.es/principios-activos-" in url:
                tail = url.split("-")[-1]
                if (
                    ".html" in url
                    or "+++" in url
                    or not tail.isalnum()
                    or len(tail) < 5
                ):
                    errors.append(f"Non-canonical vademecum.es URL at {mid}: {url}")

        if (
            not m["posology"]
            and not m["safety"]["contraindications"]
            and not m["safety"]["adverseEffects"]
        ):
            errors.append(f"Empty stub monograph remains at {mid}")

        if not (m.get("therapeuticOverview") or "").strip():
            errors.append(f"Empty therapeuticOverview at {mid}")
        if not m["indications"]:
            errors.append(f"Empty indications at {mid}")

        for fld in ("therapeuticOverview", "mechanismOfAction"):
            fv = (m.get(fld) or "").strip()
            if fv and (
                fv[0] in ",.;:)]"
                or (
                    fv[0].islower()
                    and not re.match(
                        r"^(?:pH|mRNA|rDNA|i\.v\.|i\.m\.|v\.o\.|s\.c\.|d-|l-|cis-|trans-|α-|β-|γ-)",
                        fv,
                    )
                )
            ):
                errors.append(
                    f"Truncated/lowercase start in {fld} at {mid}: {fv[:60]!r}"
                )

        for ci_idx, ci in enumerate(m["safety"]["contraindications"]):
            if len(re.sub(r"[\W_]+", "", ci["description"])) < 3:
                errors.append(
                    f"Punctuation-only contraindication at {mid}[{ci_idx}]: {ci['description']!r}"
                )

        for pos_idx, pos in enumerate(m["posology"]):
            if re.match(r"^[.,;:]", pos["usualDose"].strip()):
                errors.append(
                    f"Leading punctuation in posology.usualDose at {mid}[{pos_idx}]: {pos['usualDose'][:40]!r}"
                )

    preg_ci = sum(
        1
        for m in monographs
        if m["specialPopulations"]["pregnancy"]["status"] == "contraindicated"
    )
    if preg_ci < 15:
        errors.append(
            f"Expected >= 15 pregnancy contraindicated monographs, got {preg_ci}"
        )

    # Check mojibake in products
    moji_re = re.compile(r"Ã[¡©­³º±¼\x80-\xbf]|â€[œ ™“”–—]|\ufffd")
    for p in data["products"]:
        if moji_re.search(p["nombre"] + " " + p["principioActivo"]):
            errors.append(f"Mojibake in product {p['ef']}")

    # Check 1:1 sync with monographs/*.json
    dir_ids = {f.stem for f in MONOGRAPHS_DIR.glob("*.json")}
    main_ids = {m["id"] for m in monographs}
    if dir_ids != main_ids:
        errors.append(f"monographs/ dir out of sync: diff={dir_ids ^ main_ids}")

    return errors


def main() -> int:
    errors = run_audit()
    if errors:
        print(f"AUDIT FAILED ({len(errors)} errors):")
        for err in errors[:30]:
            print(" -", err)
        return 1
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    preg_ci = sum(
        1
        for m in data["monographs"]
        if m["specialPopulations"]["pregnancy"]["status"] == "contraindicated"
    )
    print(
        f"AUDIT PASSED: {len(data['monographs'])} monographs, "
        f"{len(data['products'])} products, "
        f"{preg_ci} pregnancy-contraindicated monographs, 0 errors."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
