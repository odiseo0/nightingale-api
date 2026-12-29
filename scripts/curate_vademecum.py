"""Deterministic curation, deduplication, and cleanup pipeline for Vademecum."""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from unicodedata import combining, normalize

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault(
    "SQLALCHEMY_DATABASE_URI", "postgresql+asyncpg://local:local@localhost:5432/local"
)

from src.api.vademecum.application.import_cases import validate_vademecum
from src.api.vademecum.domain.monographs import Monograph
from src.core.utils.utils import to_slug

DATASET_PATH = ROOT / "vademecum" / "vademecum_venezuela_2026-11-03.json"
MONOGRAPHS_DIR = ROOT / "vademecum" / "monographs"
SUPP_PATH = ROOT / "vademecum" / "supplementary_ingredient_data.json"
OVERRIDES_PATH = ROOT / "scripts" / "vademecum_curated_overrides.json"

SALT_WORDS = {
    "clorhidrato",
    "hidrocloruro",
    "sodico",
    "sodica",
    "sodio",
    "potasico",
    "potasica",
    "potasio",
    "calcico",
    "calcica",
    "calcio",
    "sulfato",
    "fosfato",
    "acetato",
    "citrato",
    "maleato",
    "mesilato",
    "tartrato",
    "fumarato",
    "besilato",
    "bromuro",
    "cloruro",
    "nitrato",
    "succinato",
    "valerato",
    "propionato",
    "dipropionato",
    "furoato",
    "monohidrato",
    "dihidrato",
    "trihidrato",
    "trihidratada",
    "anhidro",
    "anhidra",
    "de",
    "di",
    "disodico",
    "disodica",
    "trisodico",
    "hemihidrato",
    "cilexetilo",
    "medoxomilo",
    "axetilo",
    "etilo",
    "metilo",
    "trometamol",
    "lisina",
    "meglumina",
    "xinafoato",
    "dietilamina",
    "purificado",
    "refinado",
    "magnesio",
    "magnesico",
}

ROUTE_SUFFIXES = (
    "-topico",
    "-oftalmico",
    "-otico",
    "-rectal",
    "-sistemico",
    "-analgesico",
    "-antitrombotico",
)

DELETE_MONOGRAPH_IDS = {
    "dihidrogenofosfato-sodio-sistemico",
    "fluocinolona-otico",
    "fluocinolona-rectal",
    "prednisolona-rectal",
    "acido-citrico",
}

EXPLICIT_MERGES = {
    "enoxaparina-sodio": "enoxaparina-sodica",
    "bemiparina-sodio": "bemiparina-sodica",
    "levotiroxina": "levotiroxina-sodica",
    "betametasona-dipropionato": "betametasona-topico",
    "valerato-de-betametasona": "betametasona-topico",
    "furoato-de-mometasona": "mometasona-furoato",
    "furoato-de-mometasona-monohidrato": "mometasona-furoato",
    "acetato-de-prednisolona": "prednisolona",
    # Salt / spelling duplicates confirmed in Phase 2 audit
    "diclofenac-potasico": "diclofenaco",
    "diclofenaco-sistemico": "diclofenaco",
    "quetiapina-fumarato-usp": "quetiapina",
    "formoterol-fumarato-dihidratado": "formoterol",
    "tenofovir-disoproxil-fumarato": "tenofovir",
    "dabigatran-etexilato-mesilato": "dabigatran",
    "eltrombopag-olamina": "eltrombopag",
    "aceite-de-soya-refinado": "aceite-de-soja-purificado",
    "metilprednisolona-succinato-sodico": "metilprednisolona-sistemico",
    "fosfato-sodico-de-prednisolona": "prednisolona-sistemico",
    "hiclato-de-doxiciclina": "doxiciclina",
    "bencilpenicilina-sodica": "penicilina-g",
    "ceftazidima-pentahidratada": "ceftazidima",
    "metronidazol-benzoato": "metronidazol",
    "clorhidrato-irinotecan-trihidratado": "irinotecan",
    "acetato-de-glatiramer": "glatiramero-acetato",
    "alendronato-sodico": "acido-alendronico",
    "ibandronato-sodico": "acido-ibandronico",
    "sal-monosodica-monohidrato-del-acido-ibandronico": "acido-ibandronico",
    "valproato-de-sodio": "acido-valproico",
    "diclorhidrato-de-pramipexol": "pramipexol",
    "bacitracina-zinc": "bacitracina",
    "undecanoato-de-testosterona": "testosterona",
    "carbonato-de-sevelamer": "sevelamero",
    # Systemic/route shells with 0 linked products duplicating base monograph of same ATC7
    "acido-acetilsalicilico-antitrombotico": "acido-acetilsalicilico",
    "betametasona-sistemico": "betametasona",
    "dexametasona-sistemico": "dexametasona",
    "ciprofloxacino-sistemico": "ciprofloxacino",
    "tobramicina-sistemico-e-inhalado": "tobramicina",
    # Phase 4 stub duplicates (8 rich-twin merges + 6 salt/hydrate merges)
    "citrato-de-sodio-dihidrato": "citrato-de-sodio",
    "sultamicilina-tosilato-dihidratada": "sultamicilina",
    "nitrofurantoina-macrocristales": "nitrofurantoina",
    "amlodipino-valsartan-hidroclorotiazida": "valsartan-amlodipino-hidroclorotiazida",
    "bromuro-de-butilescopolamina": "hioscina",
    "divalproato-de-sodio": "acido-valproico",
    "acetonida-de-fluocinolona": "fluocinolona-cutaneo",
    "digluconato-de-clorhexidina": "clorhexidina",
    "clavulanato-de-potasio": "acido-clavulanico",
    "citrato-de-potasio-monohidrato": "citrato-de-potasio",
    "metilsulfato-de-neostigmina": "neostigmina",
    "pamoato-de-pirantel": "pirantel",
    "sulfato-de-magnesio-heptahidratado": "sulfato-de-magnesio",
    "carbidopa-hidratada": "carbidopa",
}

NO_MERGE_IDS = {
    "betametasona",
    "mometasona",
    "fumarato-ferroso",
    "sulfato-ferroso",
    "nafazolina",
    "clorhidrato-de-nafazolina",
}

CANONICAL_NAMES_BY_ID = {
    "venlafaxina": "Venlafaxina",
    "naproxeno": "Naproxeno",
    "clorimipramina": "Clomipramina",
    "esomeprazol-magnesico-trihidrato": "Esomeprazol magnésico trihidrato",
    "clorhidrato-de-procaina": "Clorhidrato de procaína",
    "irinotecan": "Irinotecán",
    "hidroxocobalamina": "Hidroxocobalamina",
    "penicilina-g": "Penicilina G (bencilpenicilina)",
}

NAME_ACCENTS = {
    "acido": "ácido",
    "acetico": "acético",
    "acetilsalicilico": "acetilsalicílico",
    "alendronico": "alendrónico",
    "ascorbico": "ascórbico",
    "azelaico": "azelaico",
    "clavulanico": "clavulánico",
    "folico": "fólico",
    "fusidico": "fusídico",
    "gadoterico": "gadotérico",
    "gadoxetico": "gadoxético",
    "hialuronico": "hialurónico",
    "ibandronico": "ibandrónico",
    "lactico": "láctico",
    "mefenamico": "mefenámico",
    "salicilico": "salicílico",
    "tranexamico": "tranexámico",
    "ursodeoxicolico": "ursodesoxicólico",
    "valproico": "valproico",
    "zoledronico": "zoledrónico",
    "calcico": "cálcico",
    "calcica": "cálcica",
    "sodico": "sódico",
    "sodica": "sódica",
    "potasico": "potásico",
    "potasica": "potásica",
    "magnesico": "magnésico",
    "acetonido": "acetónido",
    "acetonida": "acetónido",
    "alprazolam": "alprazolam",
    "amiodarona": "amiodarona",
    "bromhexina": "bromhexina",
    "codeina": "codeína",
    "dexametasona": "dexametasona",
    "difenhidramina": "difenhidramina",
    "dobutamina": "dobutamina",
    "efedrina": "efedrina",
    "enoxaparina": "enoxaparina",
    "fenitoina": "fenitoína",
    "fluconazol": "fluconazol",
    "furosemida": "furosemida",
    "gentamicina": "gentamicina",
    "hidrocortisona": "hidrocortisona",
    "lidocaina": "lidocaína",
    "morfina": "morfina",
    "nicotina": "nicotina",
    "nitrofurantoina": "nitrofurantoína",
    "oxacilina": "oxacilina",
    "penicilina": "penicilina",
    "piridoxina": "piridoxina",
    "prednisona": "prednisona",
    "progesterona": "progesterona",
    "quinidina": "quinidina",
    "ranitidina": "ranitidina",
    "riboflavina": "riboflavina",
    "teofilina": "teofilina",
    "tiamina": "tiamina",
    "vancomicina": "vancomicina",
    "warfarina": "warfarina",
    "alcanfor": "alcanfor",
    "azitromicina": "azitromicina",
    "bupivacaina": "bupivacaína",
    "candesartan": "candesartán",
    "ciprofloxacino": "ciprofloxacino",
    "claritromicina": "claritromicina",
    "clindamicina": "clindamicina",
    "clonixinato": "clonixinato",
    "clorfeniramina": "clorfeniramina",
    "diazepam": "diazepam",
    "diclofenaco": "diclofenaco",
    "digoxina": "digoxina",
    "escitalopram": "escitalopram",
    "fentanilo": "fentanilo",
    "hidroclorotiazida": "hidroclorotiazida",
    "ibuprofeno": "ibuprofeno",
    "irbesartan": "irbesartán",
    "isotretinoina": "isotretinoína",
    "ketorolaco": "ketorolaco",
    "levotiroxina": "levotiroxina",
    "losartan": "losartán",
    "metamizol": "metamizol",
    "metformina": "metformina",
    "metotrexato": "metotrexato",
    "metronidazol": "metronidazol",
    "olmesartan": "olmesartán",
    "omeprazol": "omeprazol",
    "ondansetron": "ondansetrón",
    "pantoprazol": "pantoprazol",
    "paracetamol": "paracetamol",
    "prednisolona": "prednisolona",
    "rosuvastatina": "rosuvastatina",
    "sacubitrilo": "sacubitrilo",
    "sildenafil": "sildenafilo",
    "sildenafilo": "sildenafilo",
    "telmisartan": "telmisartán",
    "tramadol": "tramadol",
    "valsartan": "valsartán",
    "acetaminofen": "acetaminofén",
    "cafeina": "cafeína",
    "cetirizina": "cetirizina",
    "cimetidina": "cimetidina",
    "eritromicina": "eritromicina",
    "estreptomicina": "estreptomicina",
    "famotidina": "famotidina",
    "fenobarbital": "fenobarbital",
    "fluoxetina": "fluoxetina",
    "gabapentina": "gabapentina",
    "haloperidol": "haloperidol",
    "indometacina": "indometacina",
    "lamotrigina": "lamotrigina",
    "loratadina": "loratadina",
    "mepivacaina": "mepivacaína",
    "meropenem": "meropenem",
    "naproxeno": "naproxeno",
    "neomicina": "neomicina",
    "nicotinamida": "nicotinamida",
    "nifedipino": "nifedipino",
    "noretisterona": "noretisterona",
    "piperacilina": "piperacilina",
    "piroxicam": "piroxicam",
    "povidona": "povidona",
    "propranolol": "propranolol",
    "quetiapina": "quetiapina",
    "rifampicina": "rifampicina",
    "sertralina": "sertralina",
    "simvastatina": "simvastatina",
    "tetraciclina": "tetraciclina",
    "tamsulosina": "tamsulosina",
    "topiramato": "topiramato",
    "venlafaxina": "venlafaxina",
    "verapamilo": "verapamilo",
    "acido-": "ácido-",
    "de": "de",
    "del": "del",
    "con": "con",
    "y": "y",
    "en": "en",
    "para": "para",
}

INVERTED_NAMES = {
    "Acético ácido": "Ácido acético",
    "Cítrico ácido": "Ácido cítrico",
    "Láctico ácido": "Ácido láctico",
    "Salicílico ácido": "Ácido salicílico",
}

BRAND_SUFFIXES_RE = re.compile(
    r"\b(Tarbis|Sandoz|Cinfa|Normon|Normogen|Teva(?:-ratiopharm)?|Tevagen|Ratiopharm|Accord|"
    r"Kern Pharma|Combix|Aurobindo|Stada|Mylan|Pensa(?: Pharma)?|"
    r"(?:Semanal\s+)?Alter\s+Genéricos|Alter\b|Seacross|Reig Jofre|Vivanta|Dr\.?\s*Reddys|"
    r"Apotex|Qualigen|Mabo|Aristo|Aurovitas|Altan|Davurgama|Hikma|Kalceks|Qilu|Sala|"
    r"Cipla|Physan|Grifols|Zentiva(?:\s+ks)?|Pharmakern|Dompe|Noridem|Kabi|"
    r"B\.?\s*Braun|Braun|Viatris|Abamed|Pfizer|Baxter|Krka|Fresenius|Faes Farma|EFG)\b",
    re.IGNORECASE,
)

STANDALONE_BRANDS_RE = re.compile(
    r"\b(Ganfort|Combigan|Januvia|Ozempic|Keytruda|Humalog|Pradaxa|Trileptal|Anafranil|Madopar|Tasigna|Resincolestiramina)\b"
)

SECTION_REF_RE = re.compile(
    r"\s*\(?\b(?:ver|véase|consultar|consulte|descrit[oa]s?\s+en|"
    r"incluid[oa]s?\s+en|en\s+la\s+sección|véanse)\s+"
    r"(?:también\s+)?(?:las?\s+|los?\s+|el\s+)?(?:secci[oó]n(?:es)?|"
    r"apartados?|ep[ií]grafes?|tabla)\s+\d+(?:\.\d+)?(?:\s*(?:y|,|a)\s*\d+(?:\.\d+)?)*\.?\)?",
    re.IGNORECASE,
)

EXCIPIENT_PRECAUTION_RE = re.compile(
    r"(?:"
    r"^(?:Este medicamento contiene|Cada\s+(?:comprimido|cápsula|ampolla|ml|sobre|vial)\b|"
    r"Advertencias sobre excipientes|Este medicamento puede producir reacciones alérgicas porque contiene)\b|"
    r"\bcontiene\s+(?:lactosa|sacarosa|sorbitol|fructosa|glucosa|manitol|propilenglicol|"
    r"etanol|alcohol\s+benc[ií]lico|aspartamo|aceite\s+de\s+ricino|rojo\s+cochinilla|"
    r"amarillo\s+anaranjado|menos\s+de\s+1\s+mmol\s+de\s+sodio|\d+\s*mg\s+de\s+sodio\s+por\s+comprimido)\b|"
    r"\besencialmente\s+[“\"]?exento\s+de\s+sodio[”\"]?"
    r")",
    re.IGNORECASE,
)

CRITICAL_AE_RE = re.compile(
    r"\b(anafilax|shock anafil|stevens[- ]johnson|necr[oó]lisis epid[eé]rmica|"
    r"agranulocitosis|paro card|parada card|muerte|fallecimiento|suicidi|"
    r"fallo hep[aá]tico|insuficiencia hep[aá]tica aguda|rabdomiolisis|"
    r"hemorragia cerebral|hemorragia intracraneal|hemorragia digestiva|"
    r"angioedema|aplasia medular|pancitopenia|torsade[s]? de pointes|"
    r"s[ií]ndrome neurol[eé]ptico maligno|s[ií]ndrome serotonin[eé]rgico|"
    r"acidosis l[aá]ctica|edema lar[ií]ngeo|depresi[oó]n respiratoria|"
    r"s[ií]ndrome dress|necr[oó]lisis)\b",
    re.IGNORECASE,
)

SYSTEM_DIRECT_MAP = {
    "cardiovascular": "Cardiovascular",
    "trastornos cardiacos": "Cardiovascular",
    "trastornos cardíacos": "Cardiovascular",
    "trastornos vasculares": "Cardiovascular",
    "trastornos cardiacos y": "Cardiovascular",
    "trastornos cardíacos y": "Cardiovascular",
    "gastrointestinal": "Gastrointestinal",
    "trastornos gastrointestinales": "Gastrointestinal",
    "neurológico/sistema nervioso": "Sistema nervioso",
    "trastornos del sistema nervioso": "Sistema nervioso",
    "psiquiatría": "Psiquiátrico",
    "trastornos psiquiátricos": "Psiquiátrico",
    "cutáneo/dermatológico": "Piel y tejido subcutáneo",
    "trastornos de la piel y del tejido subcutáneo": "Piel y tejido subcutáneo",
    "trastornos de la piel y el tejido subcutáneo": "Piel y tejido subcutáneo",
    "trastornos de la piel y": "Piel y tejido subcutáneo",
    "trastornos de la piel y del": "Piel y tejido subcutáneo",
    "hematológico": "Hematológico",
    "trastornos de la sangre y del sistema linfático": "Hematológico",
    "trastornos de la sangre y del": "Hematológico",
    "trastornos de la sangre y": "Hematológico",
    "trastornos sanguíneos y del": "Hematológico",
    "hepático/biliar": "Hepático y biliar",
    "trastornos hepatobiliares": "Hepático y biliar",
    "renal/urinario": "Renal y urinario",
    "trastornos renales y urinarios": "Renal y urinario",
    "trastornos renales y": "Renal y urinario",
    "trastornos renales": "Renal y urinario",
    "respiratorio": "Respiratorio",
    "trastornos respiratorios, torácicos y mediastínicos": "Respiratorio",
    "trastornos respiratorios, torácicos y": "Respiratorio",
    "nutrición/metabolismo": "Metabolismo y nutrición",
    "metabolismo y nutrición": "Metabolismo y nutrición",
    "trastornos del metabolismo y de la nutrición": "Metabolismo y nutrición",
    "trastornos del metabolismo y la nutrición": "Metabolismo y nutrición",
    "trastornos del metabolismo y de": "Metabolismo y nutrición",
    "trastornos del metabolismo y": "Metabolismo y nutrición",
    "endocrinología": "Endocrinología",
    "trastornos endocrinos": "Endocrinología",
    "inmunológico": "Inmunológico",
    "trastornos del sistema inmunológico": "Inmunológico",
    "infecciones e infestaciones": "Infecciones e infestaciones",
    "musculoesquelético": "Musculoesquelético",
    "trastornos musculoesqueléticos y del tejido conjuntivo": "Musculoesquelético",
    "trastornos musculo-esqueléticos y del tejido conjuntivo": "Musculoesquelético",
    "trastornos musculoesqueléticos y": "Musculoesquelético",
    "trastornos musculoesqueléticos del tejido conectivo y": "Musculoesquelético",
    "trastornos musculoesqueléticos, óseos y del tejido conjuntivo": "Musculoesquelético",
    "oftalmología": "Ocular",
    "ocular": "Ocular",
    "trastornos oculares": "Ocular",
    "orl/estomatología": "Oído y laberinto",
    "oído y laberinto": "Oído y laberinto",
    "trastornos del oído y del laberinto": "Oído y laberinto",
    "trastornos del oído y del": "Oído y laberinto",
    "trastornos de oído y del": "Oído y laberinto",
    "reproductor y mama": "Reproductor y mama",
    "trastornos del aparato reproductor y de la mama": "Reproductor y mama",
    "trastornos del aparato reproductor y de la": "Reproductor y mama",
    "trastornos del sistema reproductivo y mamario": "Reproductor y mama",
    "varios/general": "General",
    "general": "General",
    "trastornos generales": "General",
    "trastornos generales y alteraciones en el lugar de administración": "General",
    "trastornos generales y alteraciones en el lugar de la administración": "General",
    "trastornos generales y en el lugar de administración": "General",
    "trastornos generales y condiciones de administración": "General",
    "trastornos generales y alteraciones en el lugar de": "General",
    "trastornos generales y": "General",
    "toxicología": "General",
    "pediatría": "General",
}


def norm_search(text: str) -> str:
    decomposed = normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not combining(c))
    return " ".join(stripped.lower().split())


def clean_publicidad(text: str) -> str:
    if not text:
        return ""
    lines = [ln for ln in text.splitlines() if ln.strip().lower() != "publicidad"]
    out = "\n".join(lines)
    out = re.sub(r"\bPublicidad\b\.?", "", out, flags=re.IGNORECASE)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def repair_corrupted_symbols(text: str) -> str:
    """Repair '?' characters left by PDF/charset loss of <=, >=, micro, Greek, and arrow symbols."""
    if not text or "?" not in text:
        return text
    out = text
    # Strip leftover bullet question marks at start/middle
    out = re.sub(
        r"(?:^|\n)\s*\?\?+\s*",
        lambda m: "\n" if m.group(0).startswith("\n") else "",
        out,
    )
    out = re.sub(r"\s*\?\?o\?\?\s*", " o ", out)
    out = re.sub(r",\s*\?\?(?=ya que)", ", ", out)
    out = re.sub(r"\bmg/día\?\?en\b", "mg/día en", out)
    out = re.sub(r"^\?\s+", "", out, flags=re.MULTILINE)
    out = re.sub(r"(?<=[:;|.])\s*\?\s+(?=[A-ZÁÉÍÓÚÑa-záéíóúñ])", " - ", out)

    # Units (micro-)
    out = re.sub(r"(\d)\s*\?g\b", r"\1 µg", out)
    out = re.sub(
        r"\b(\d+(?:[.,]\d+)?)\s*\?g/(ml|kg|dl|l)\b",
        r"\1 µg/\2",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"/\?l\b", "/µl", out)
    out = re.sub(r"(?<=\d|\s)\?l\b", "µl", out)
    out = re.sub(r"(\d)\s*\?M\b", r"\1 µM", out)
    out = re.sub(r"(\d)\s*\?m\b", r"\1 µm", out)

    # Greek letters (alpha, beta, gamma, tau, infinity) & exponents
    out = re.sub(r"mmol\?¹·L·s\?¹", "mmol⁻¹·L·s⁻¹", out)
    out = re.sub(
        r"6-\?-hidroxipaclitaxel", "6-α-hidroxipaclitaxel", out, flags=re.IGNORECASE
    )
    out = re.sub(r"\bINF\?", "IFNα", out)
    out = re.sub(
        r"\b11\?-hidroxiesteroide", "11β-hidroxiesteroide", out, flags=re.IGNORECASE
    )
    out = re.sub(r"\b11\?-HSD2\b", "11β-HSD2", out)
    out = re.sub(
        r"prostaglandina\s+F2\?", "prostaglandina F2α", out, flags=re.IGNORECASE
    )
    out = re.sub(
        r"(estimulantes?(?:\s+selectivo)?|agonistas|los)\s+\?2(-|\b)",
        r"\1 β2\2",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\b(agonistas)\s+\?(?=\s|$)", r"\1 β", out, flags=re.IGNORECASE)
    out = re.sub(
        r"\b(estimulantes|fármacos)\s+\?(2?-?adrenérgicos)",
        r"\1 β\2",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\bbloqueantes\s+\?-adrenérgicos",
        "bloqueantes β-adrenérgicos",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\bbloqueantes\s+\?\?adrenérgicos",
        "bloqueantes α-adrenérgicos",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\?-bloqueantes\b", "β-bloqueantes", out, flags=re.IGNORECASE)
    out = re.sub(
        r"(sobre los receptores)\s+\?-adrenérgicos",
        r"\1 α-adrenérgicos",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"(receptores(?:\s+adrenérgicos)?)\s+\?1A\b",
        r"\1 α1A",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"(receptores(?:\s+adrenérgicos)?)\s+\?1\b", r"\1 α1", out, flags=re.IGNORECASE
    )
    out = re.sub(
        r"\by\s+\?2-adrenérgicos", "y α2-adrenérgicos", out, flags=re.IGNORECASE
    )
    out = re.sub(r"\bPDGFR-\?\?", "PDGFR-α/β", out)
    out = re.sub(
        r"\bcélulas\s+\?\s+pancreáticas",
        "células α pancreáticas",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\bPPAR\?", "PPARγ", out, flags=re.IGNORECASE)
    out = re.sub(
        r"\btransaminasas\s+\?-GT\b", "transaminasas γ-GT", out, flags=re.IGNORECASE
    )
    out = re.sub(
        r"\bla\s+\?\s+ADN\s+polimerasa", "la α ADN polimerasa", out, flags=re.IGNORECASE
    )
    out = re.sub(r"\b([np])\s*\?\s*(0,\d+|\d+)", r"\1 = \2", out)
    out = re.sub(
        r"Imipenem\?cilastatina", "Imipenem-cilastatina", out, flags=re.IGNORECASE
    )
    out = re.sub(r"meropenem\.\?Si\b", "meropenem. Si", out, flags=re.IGNORECASE)
    out = re.sub(r"\?p\s*<\s*0,05", "*p < 0,05", out)
    out = out.replace("↔?", "↔")
    out = out.replace("AUC 0-??", "AUC 0-∞")
    out = re.sub(r"AUC0-\?(?!\d)", "AUC0-∞", out)
    out = re.sub(r"AUC\?(?!\d)", "AUCτ", out)
    out = out.replace("48% ? 34%", "48% ± 34%")

    # Ampicillin renal fractions (verified against AEMPS/CIMA SmPC)
    out = re.sub(
        r"(aclaramiento de creatinina de 20 a 30 ml/min,\s*la dosis normal debe reducirse a)\s*\?",
        r"\1 ⅔",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"(aclaramiento de creatinina inferior a 20 ml/min,\s*la dosis normal debe reducirse a)\s*\?",
        r"\1 ⅓",
        out,
        flags=re.IGNORECASE,
    )

    # Formulas, ranges, fractions & footnotes
    out = out.replace(
        "dosis total (mg) ? (AUC* diana) ?", "dosis total (mg) = (AUC* diana) ×"
    )
    out = out.replace("20 ? 20 cm", "20 × 20 cm")
    out = re.sub(r"(1,0x|1,5x)\?(\d+(?:,\d+)?x)", r"\1–\2", out)
    out = re.sub(r"\(0,5\s*\?\s*14,0\)", "(0,5–14,0)", out)
    out = out.replace(
        "¼ de tubo de 30 g o ? de tubo de 60 g", "¼ de tubo de 30 g o ⅛ de tubo de 60 g"
    )
    out = re.sub(
        r"(\d+,\d+)\?(?=\s|\||$)", r"\1", out
    )  # tofacitinib 70,48? footnote mark
    out = re.sub(
        r"(?<=\S)\?(?=\s*\n\(N=|\s*:)", "", out
    )  # sitagliptina table footnote mark
    out = re.sub(r"\n\?\s*(?=HbA1c \(%\))", "\n* ", out)
    out = re.sub(r"\?\s*\(N=305\)", "(N=305)", out)
    out = re.sub(r"\b(días de diálisis|AUC de rosuvastatina)\?", r"\1", out)

    # Rosuvastatina & Voriconazol PK arrows
    out = out.replace(
        "El aumento se indica como “?”, disminución como “?”.",
        "El aumento se indica como “↑”, disminución como “↓”.",
    )
    out = re.sub(r"(?<!\d)\?\s*(\d+(?:[.,]\d+)?\s*-?veces)", r"↑ \1", out)
    out = re.sub(r"(\d+(?:[.,]\d+)?\s*-?veces(?:\*\*)?)\s*\?", r"\1 ↑", out)
    # Voriconazol specific verified decreases vs increases
    out = out.replace("AUC0-∞ voriconazol ? 59%", "AUC0-∞ voriconazol ↓ 59%")
    out = out.replace(
        "Cmax voriconazol ? 23% AUCτ voriconazol ↓ 7%",
        "Cmax voriconazol ↑ 23% AUCτ voriconazol ↓ 7%",
    )
    out = re.sub(
        r"((?:Cmax|AUC[τt]?|AUC0-∞)\s+[A-Za-zÁÉÍÓÚÑáéíóúñ0-9\-() ]+?)\s+\?\s+(\d+(?:[.,]\d+)?\s*(?:%|veces))",
        r"\1 ↑ \2",
        out,
    )

    # Clear <= and >= contextual operators
    out = re.sub(r"≥\?\s*", "≥ ", out)
    out = re.sub(r"\?\?\s*(?=\d)", "≥ ", out)

    # Explicit '<=' patterns
    le_patterns = [
        (r"\b(zona|tamaño)\s*\?14\s*mm\b", r"\1 ≤ 14 mm"),
        (r"\b(bilirrubina total)\s*\?\s*3\s*x\s*LNS", r"\1 ≥ 3 x LNS"),
        (r"(FEVI\)?)\s*\?\s*40\s*%", r"\1 ≤ 40 %"),
        (r"\|\s*\?1,26\s*\|", "| ≤ 1,26 |"),
        (r"\|\s*\?2,19\s*\|", "| ≥ 2,19 |"),
        (r"\?\s*(60|150|40|100)\s*\|", r"≤ \1 |"),
        (r"(Dosis total)\s*\?\s*400\s*mg/24\s*h", r"\1 ≤ 400 mg/24 h"),
        (r"(CrCl\s*)\?\s*([13]0\s*ml/min)", r"\1≤ \2"),
        (r"\?\s*(0,25|0,5|1|2|4)\s*(mg/l)?\s*\|\s*>", r"≤ \1 \2 | >"),
        (r"\|\s*\?\s*(6\.7|1\.0)\s*\|", r"| ≤ \1 |"),
        (r"(>\s*2,5%\s*y)\s*\?\s*5%", r"\1 ≤ 5%"),
        (r"(Grado)\s*\?\s*1\b", r"\1 ≤ 1"),
        (r"(p)\s*\?\s*(0,0001)", r"\1 ≤ \2"),
        (r"\bOMS\s*\?\s*2\b", "OMS ≤ 2"),
        (r"(Recuperación)\s*\?\s*(21\s*días)\s*(\|\s*Repetir)", r"\1 ≤ \2 \3"),
        (
            r"(neutrófilos)\s*\?1,5\s*(x109/l)\s*(o plaquetas)\s*\?50(x109/l)",
            r"\1 < 1,5 \2 \3 < 50 \4",
        ),
        (r"(ciclofosfamida)\s*\?\s*(1500\s*mg/m2)", r"\1 ≤ \2"),
        (r"(membrana microporosa)\s*\?\s*(0,22\s*(?:[µμ]m|micras))", r"\1 ≤ \2"),
        (r"(?<=\n|\|)\s*\?(?=\s*2\s*cm)", "≤ "),
        (r"\ba\s*\?\s*(\d+(?:\.\d+)?)\s*(?=(?:microlitros|000))", r"a ≤ \1 "),
        (r"\?\s*(50\s*000/microlitros\s*a)", r"≥ \1"),
    ]
    for pat, repl in le_patterns:
        out = re.sub(pat, repl, out)

    # Specific leftover '>=' patterns
    ge_patterns = [
        (r"\b(aclaramiento de creatinina)\s*\?\s*(50\s*ml/min)", r"\1 ≥ \2"),
        (r"\b(zona)\s*\?17\s*mm\b", r"\1 ≥ 17 mm"),
        (r"\b(pacientes)\s*\?\s*(75|65)\s*años\b", r"\1 ≥ \2 años"),
        (r"\bAdultos\s*\?\s*(60\s*años)", r"Adultos ≥ \1"),
        (r"\|\s*\?80\s*\|", "| ≥ 80 |"),
        (r"(neutrófilos)\s*\?\s*(400\s*células/mm3)", r"\1 ≥ \2"),
        (r"(peso corporal|pacientes de)\s*\?\s*(40\s*kg|50\s*kg|70\s*kg)", r"\1 ≥ \2"),
        (r"\b(o)\s*\?\s*(40kg|75%)", r"\1 ≥ \2"),
        (r"\b(ácido acetilsalicílico)\s*\?\s*(3\s*g/día)", r"\1 ≥ \2"),
        (
            r"\b(imatinib previa fue|imatinib)\s*\?\s*(600|800)\s*mg/día",
            r"\1 ≥ \2 mg/día",
        ),
        (r"\b(Grado)\s*\?\s*([23])\b", r"\1 ≥ \2"),
        (r"\b(pH intragástrico)\s*\?\s*3\b", r"\1 ≥ 3"),
        (
            r"\b(sea|plaquetas|recuperar|de neutrófilos)\s*\?\s*(?:a\s*)?(1\.000|1\.500|75\.000|100\.000)",
            r"\1 ≥ \2",
        ),
        (r"\(\?\s*(?:a\s*)?(1\.000|75\.000)", r"(≥ \1"),
        (r"(durante)\s*\?\s*(7\s*días)", r"\1 ≥ \2"),
        (r"(doxorrubicina)\s*\?\s*(25\s*mg/m2)", r"\1 ≥ \2"),
        (r"(YMRS)\s*\?\s*(50%)", r"\1 ≥ \2"),
        (r"(hemoglobina)\s*\?\s*(2\s*g/dl)", r"\1 ≥ \2"),
        (r"\(?\?\s*(65\s*años)", r"(≥ \1"),
        (r"(\(\s*)\?\s*(2,0\))", r"\1≥ \2"),
        (r"\b(TFG\]?)\s*\?\s*(60|45|30)\s*a\b", r"\1 ≥ \2 a"),
        (r"\b(presentaron en)\s*\?\s*(5%)", r"\1 ≥ \2"),
        (r"\b(terapia radiada)\s*\?\s*(4\.500\s*rad)", r"\1 ≥ \2"),
        (r"\b(Pacientes de|de edad avanzada)\s*\(\?\s*(65\s*años)", r"\1 (≥ \2"),
        (r"\b(pacientes de)\s*\?\s*(40\s*kg)", r"\1 ≥ \2"),
    ]
    for pat, repl in ge_patterns:
        out = re.sub(pat, repl, out)

    return out


def clean_prose(text: str, drug_name: str, replace_this_med: bool = True) -> str:
    if not text:
        return ""
    out = repair_corrupted_symbols(clean_publicidad(text))
    out = SECTION_REF_RE.sub("", out)
    out = re.sub(r"\(ver\s+(?:también\s+)?sección[^)]*\)", "", out, flags=re.IGNORECASE)
    out = re.sub(
        r"\(ver\s+(?:más\s+(?:abajo|adelante)|tabla\s+\d+|apartado[^)]*)\)",
        "",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\bVer\s+más\s+(?:abajo|adelante)(?:\s+y\s+la\s+sección\s+\d+(?:\.\d+)?)?\.?",
        "",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\b(?:en la|de la)\s+sección\s+\d+(?:\.\d+)?\b", "", out, flags=re.IGNORECASE
    )
    out = re.sub(
        r",?\s*Para instrucciones sobre la reconstitución o dilución[^.]*,$",
        "",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(r"\s+y\s+5\.1\)(?=:|\s|$)", "", out)
    # Remove specific manufacturer/brand qualifiers after drug mentions
    out = re.sub(
        r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+hidrocloruro|\s+sódic[oa]|\s+cálcic[oa])?)\s+"
        + BRAND_SUFFIXES_RE.pattern[2:],
        r"\1",
        out,
    )
    out = BRAND_SUFFIXES_RE.sub("", out)
    out = out.replace("Bupivacaína ,5 mg/ml", "Bupivacaína 5 mg/ml")
    out = out.replace("Bupivacaína,5 mg/ml", "Bupivacaína 5 mg/ml")
    out = re.sub(r"\bEnalapril\s+BD-\s*", "Enalapril ", out)
    out = re.sub(
        r"\bLa ficha de Iso-Lacer incluye\s+", "Indicado en ", out, flags=re.IGNORECASE
    )
    if drug_name:
        out = STANDALONE_BRANDS_RE.sub(drug_name, out)
        if replace_this_med:
            lower_drug = (
                drug_name[0].lower() + drug_name[1:]
                if len(drug_name) > 1 and not drug_name[:2].isupper()
                else drug_name
            )
            out = re.sub(
                r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))Este medicamento(?=[a-z])",
                f"{drug_name} ",
                out,
            )
            out = re.sub(
                r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))Este medicamento\b", drug_name, out
            )
            out = re.sub(
                r"\beste medicamento(?=[a-z])",
                f"{lower_drug} ",
                out,
                flags=re.IGNORECASE,
            )
            out = re.sub(r"\beste medicamento\b", lower_drug, out, flags=re.IGNORECASE)

    # Typo & broken punctuation normalization
    typo_repls = [
        ("para su suo", "para su uso"),
        ("síndrome de Gilbert's", "síndrome de Gilbert"),
        ("meningoencefelitis", "meningoencefalitis"),
        ("méduca espinal", "médula espinal"),
        ("se pueden ser tratar", "se pueden tratar"),
        ("quimioterapina", "quimioterapia"),
        ("enuresis noctura", "enuresis nocturna"),
        ("postmenopaúsicas", "posmenopáusicas"),
        ("antagonsitas", "antagonistas"),
        ("Tranéxamico", "Tranexámico"),
        ("esta indicado", "está indicado"),
    ]
    for bad, good in typo_repls:
        out = out.replace(bad, good)
    out = re.sub(r"\bosis de bupivacaína\b", "Dosis de bupivacaína", out)
    out = out.replace(",.", ".").replace(",,", ",").replace(";;", ";")
    out = re.sub(r"(?<!p\. ej)(?<!\bej)(?<!mín)(?<!máx)\.,", ".", out)
    out = re.sub(r"(?<!\.)\.\.(?!\.)", ".", out)
    out = re.sub(r"\(\s*\)", "", out)
    out = re.sub(r",\s*\|", " |", out)
    out = re.sub(r",\s*\.", ".", out)
    out = re.sub(r"\.([A-ZÁÉÍÓÚÑ])", r". \1", out)
    out = re.sub(r"([a-záéíóúñ])([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{3,})", r"\1. \2", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = re.sub(r"([,;:])(?=[A-Za-zÁÉÍÓÚÑáéíóúñ])", r"\1 ", out)
    return out.strip()


def normalize_monograph_name(name: str, mid: str = "") -> str:
    if mid in CANONICAL_NAMES_BY_ID:
        return CANONICAL_NAMES_BY_ID[mid]
    nm = " ".join(name.strip().split())
    if nm in INVERTED_NAMES:
        return INVERTED_NAMES[nm]
    if nm.isupper() or " De " in nm or (nm.isascii() and nm.istitle()):
        words = nm.lower().split()
        fixed = []
        for idx, w in enumerate(words):
            repl = NAME_ACCENTS.get(w, w)
            if idx == 0:
                repl = repl[:1].upper() + repl[1:]
            fixed.append(repl)
        return " ".join(fixed)
    return nm


def infer_ae_system(ae_name: str, raw_system: str) -> str:
    nm = ae_name.lower()
    # Multi-symptom iVademecum prose mixing organs belongs in General even if Phase 1 tagged it Gastrointestinal
    if (
        len(nm) > 160
        and (nm.count(",") >= 4 or nm.count(".") >= 3)
        and (
            not raw_system.strip()
            or raw_system.strip().lower()
            in ("varios/general", "general", "gastrointestinal")
        )
    ):
        return "General"

    s = raw_system.strip().rstrip(":").lstrip("- ").strip()
    low = s.lower()
    if low in SYSTEM_DIRECT_MAP:
        return SYSTEM_DIRECT_MAP[low]
    if "piel" in low or "subcut" in low:
        return "Piel y tejido subcutáneo"
    if "sangre" in low or "linf" in low or "hemat" in low:
        return "Hematológico"
    if "nervios" in low:
        return "Sistema nervioso"
    if "gastro" in low:
        return "Gastrointestinal"
    if "card" in low or "vasc" in low:
        return "Cardiovascular"
    if "respir" in low:
        return "Respiratorio"
    if "renal" in low or "urinar" in low:
        return "Renal y urinario"
    if "hepat" in low:
        return "Hepático y biliar"
    if "metabol" in low or "nutric" in low:
        return "Metabolismo y nutrición"
    if "inmun" in low:
        return "Inmunológico"
    if "ocul" in low or "oftalm" in low:
        return "Ocular"
    if "oído" in low or "oido" in low or "laberinto" in low:
        return "Oído y laberinto"
    if "musculo" in low or "músculo" in low:
        return "Musculoesquelético"
    if "psiqui" in low:
        return "Psiquiátrico"
    if "reprod" in low or "mama" in low:
        return "Reproductor y mama"
    if "infecc" in low:
        return "Infecciones e infestaciones"

    patterns = [
        (
            "Cardiovascular",
            r"taquicard|bradicard|hipotens|hipertens|arritmia|palpitac|infarto|angina|trombo|prolongación del segmento pr",
        ),
        (
            "Sistema nervioso",
            r"cefalea|mareo|vértigo|somnolencia|temblor|convuls|neuropat|ataxia|parestes",
        ),
        (
            "Gastrointestinal",
            r"náusea|vómit|diarrea|estreñ|dispepsia|abdominal|úlcera|pancreat|boca seca|estomatit",
        ),
        (
            "Hematológico",
            r"anemia|leucopen|neutropen|trombocit|agranulocit|pancitopen|hemorrag|sangrado",
        ),
        (
            "Piel y tejido subcutáneo",
            r"erupci|prurito|urticaria|exantema|alopecia|stevens|dermatit|fotosensib|rash",
        ),
        ("Hepático y biliar", r"hepat|transaminas|ictericia|bilirrubin|colest"),
        (
            "Renal y urinario",
            r"renal|creatinin|hematuria|oliguria|anuria|disuria|poliuria|nefropat",
        ),
        ("Respiratorio", r"disnea|broncoespasmo|tos|neumon|respirat|apnea|asma"),
        (
            "Metabolismo y nutrición",
            r"hipoglucem|hiperglucem|hipopotas|hiperpotas|hiponatr|anorexia|peso|apetito|triglic",
        ),
        ("Ocular", r"visión|ocular|conjuntiv|catarata|glaucoma|diplop"),
        ("Psiquiátrico", r"depresi|ansiedad|insomnio|alucinac|confusi|suicid|psicosis"),
        ("Musculoesquelético", r"mialgia|artralgia|osteopor|miopat|rabdomiol|calambre"),
        ("Inmunológico", r"anafil|hipersensib|angioedema|alérgic"),
    ]
    earliest: tuple[int, str] | None = None
    for sys_label, pat in patterns:
        m_hit = re.search(pat, nm)
        if m_hit and (earliest is None or m_hit.start() < earliest[0]):
            earliest = (m_hit.start(), sys_label)
    return earliest[1] if earliest else "General"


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
    "unos",
    "unas",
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
    "estos",
    "estas",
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
    "se recomienda ",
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
    "aumento de ",
    "es posible ",
    "puede ",
    "pueden ",
    "existe ",
    "dado que ",
    "en la ",
    "en los ",
    "en el ",
    "en las ",
    "con ",
    "sin ",
)

ORPHAN_INTERACTION_RE = re.compile(
    r"^(?:"
    r"medicamento|interacci[oó]n|recomendaciones(?:\s+relativas)?|posolog[ií]a\s+d|"
    r"variaci[oó]n\s+del|cambios\s+en\s+la|administraci[oó]n\s+concomitante|"
    r"tabla\s+de\s+interacciones|efecto[s]?\s+de\s+.*\s+sobre|"
    r"no\s+precisa\s+ajuste|no\s+se\s+recomienda\s+ajustar|"
    r"comparado\s+con\b|\*?los\s+datos\s+que\s+se\s+presentan|auc\s*=|"
    r"aumento\s+o\s+disminuci[oó]n|el\s+aumento\s+se\s+indica|"
    r"\(ver\s+a\s+continuaci[oó]n|\d+\s*mg\b.*(?:dosis|vez|veces)|"
    r"[↑↓↔\d.,%*\s\-xveces]+|"
    r"(?:cmax|auc[τt0-∞\-]*)\s+[a-z0-9\- ]+[↑↓↔\s\d.,%veces*]+"
    r")$",
    re.IGNORECASE,
)

META_INTERACTION_RE = re.compile(
    r"^(?:"
    r"\(?\s*(?:para\s+m[aá]s\s+informaci[oó]n\s+ver|ver\s+arriba|ver\s+secci[oó]n)|"
    r"los\s+estudios\s+de\s+interacciones\s+se\s+han\s+realizado|"
    r"no\s+se\s+han\s+realizado\s+estudios\s+de\s+interacciones|"
    r"el\s+(?:paracetamol|fármaco)\s+se\s+metaboliza\s+a\s+nivel|"
    r"en\s+la\s+siguiente\s+tabla\s+se\s+enumeran|"
    r"los\s+medicamentos\s+recogidos\s+en\s+la\s+tabla|"
    r"antes\s+de\s+prescribir\s+cualquier|"
    r"se\s+desconoce\s+la\s+relevancia\s+fisiol[oó]gica\s+de\s+la\s+fuerte\s+inhibici[oó]n"
    r")\b",
    re.IGNORECASE,
)


def is_broken_interaction_agent(agent: str) -> bool:
    ag = agent.strip()
    if not ag:
        return True
    low = ag.lower()
    if ag in (
        "Interacción descrita en la ficha técnica",
        "Interacciones descritas en la fuente",
    ):
        return True
    words = low.split()
    if words and words[-1].rstrip(",;.:") in TRAILING_PREP_WORDS:
        return True
    if low.startswith(NARRATIVE_AGENT_STARTS) and (len(ag) > 38 or len(words) >= 6):
        return True
    return len(ag) > 78


def extract_clean_interaction_agent(ds: str, existing_agent: str) -> str:
    """Return a clean, non-truncated interaction agent heading or clinical category."""
    if not is_broken_interaction_agent(existing_agent):
        return existing_agent.lstrip("-•· ").strip()

    # 1. Explicit delimiter in description ("Fármaco: explicación" or "Fármaco - explicación")
    for sep in (":", " - "):
        if sep in ds:
            idx = ds.index(sep)
            cand = ds[:idx].lstrip("-•· ").strip()
            words = cand.lower().split()
            if (
                3 <= len(cand) <= 68
                and not cand.lower().startswith(NARRATIVE_AGENT_STARTS)
                and (not words or words[-1].rstrip(",;.") not in TRAILING_PREP_WORDS)
                and not re.search(
                    r"\b(?:puede|pueden|debe|deben|aumenta|reduce|inhibe|produce)\b",
                    cand.lower(),
                )
            ):
                return cand

    # 2. Try extracting explicit co-administered class/substance after common prepositions
    m_prep = re.search(
        r"\b(?:administraci[oó]n\s+concomitante\s+con|en\s+combinaci[oó]n\s+con|con\s+otros|"
        r"asociaci[oó]n\s+con|concomitante\s+con|junto\s+con|interacci[oó]n\s+con)\s+"
        r"([A-Za-zÁÉÍÓÚÑáéíóúñ0-9\-/,\s]{4,48}?)(?=[.,;:(]|$|\s+(?:puede|pueden|produce|aumenta|reduce|inhibe|debido|durante))",
        ds,
        re.IGNORECASE,
    )
    if m_prep:
        cand = m_prep.group(1).strip(" ,.-")
        words = cand.lower().split()
        if (
            4 <= len(cand) <= 52
            and words
            and words[-1] not in TRAILING_PREP_WORDS
            and not cand.lower().startswith(
                ("este ", "esta ", "los ", "las ", "otros ", "otras ")
            )
        ):
            return cand[:1].upper() + cand[1:]

    # 3. Clean clinical category fallback (never truncate mid-sentence!)
    low = ds.lower()
    if re.search(
        r"\bcyp(?:1a2|2c8|2c9|2c19|2d6|3a4|450)\b|glucoprote[ií]na[- ]p|\bp-gp\b", low
    ):
        return "Fármacos metabolizados o inhibidores/inductores CYP450 / P-gp"
    if re.search(r"\banticoagulant|warfarina|acenocumarol|inr\b", low):
        return "Anticoagulantes orales y hemostasia"
    if re.search(r"\bqt\b|prolongaci[oó]n del intervalo qt|torsade", low):
        return "Fármacos que prolongan el intervalo QT"
    if re.search(r"\balcohol\b|etanol", low):
        return "Alcohol etílico"
    if re.search(r"\balimento|comida|zumo de pomelo|hierba de san juan", low):
        return "Alimentos o fitoterapia"
    if re.search(
        r"\babsorci[oó]n|biodisponibilidad|aclaramiento|semivida|auc|cmax\b", low
    ):
        return "Interacción farmacocinética (ver detalle)"
    return "Interacción farmacodinámica o medicamentosa (ver detalle)"


ROUTE_MAP = {
    "cutáneo": "Cutánea",
    "cutánea": "Cutánea",
    "uso cutáneo": "Cutánea",
    "vía bucal (buccal use)": "Bucal",
    "uso bucofaríngeo": "Bucofaríngea",
    "uso extracorporal": "Extracorporal",
    "uso retrobulbar": "Retrobulbar",
    "uso perióseo": "Perióseo",
    "infiltración": "Infiltración",
    "ototópica": "Ótica",
}


def normalize_route(route: str) -> str:
    r = " ".join(route.strip().split())
    if not r:
        return ""
    if " / " in r and r.lower() == r.lower():
        parts = [p.strip() for p in re.split(r"\s*[/,]\s*", r) if p.strip()]
    else:
        parts = [p.strip() for p in re.split(r"\s*[,/]\s*", r) if p.strip()]
    cleaned = []
    for part in parts:
        low = part.lower()
        if low in ROUTE_MAP:
            norm = ROUTE_MAP[low]
        else:
            norm = re.sub(r"^(?:vía|uso)\s+", "", part, flags=re.IGNORECASE).strip()
            norm = norm[:1].upper() + norm[1:].lower() if norm else ""
        if norm and norm not in cleaned:
            cleaned.append(norm)
    return " / ".join(cleaned)


def clean_monograph_fields(m: dict) -> dict:
    m["name"] = normalize_monograph_name(m["name"], m["id"])
    drug = m["name"]

    # ATC normalization
    atc_code = (m["atc"]["code"] or "").strip()
    atc_code = re.sub(r"-P\d+$", "", atc_code)
    m["atc"]["code"] = atc_code
    if len(atc_code) == 7:
        m["therapeuticGroup"]["atcCode"] = atc_code[:5]
    elif atc_code:
        m["therapeuticGroup"]["atcCode"] = atc_code

    # Strip SmPC regulatory ATC/group header boilerplate from mechanismOfAction
    moa = clean_prose(m["mechanismOfAction"], drug)
    if re.search(
        r"c[oó]digo\s+atc|grupo\s+(?:farmaco)?terap[eé]utico", moa[:420], re.IGNORECASE
    ):
        m_sec = re.search(
            r"^.{0,520}?(?:^|\n)\s*(?:Mecanismo\s+de\s+acci[oó]n(?:\s+y\s+efectos\s+farmacodin[aá]micos)?|"
            r"Efectos\s+farmacodin[aá]micos)\s*(?::\s*|\n+)",
            moa,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if m_sec and len(moa) - m_sec.end() >= 40:
            moa = moa[m_sec.end() :].strip()
        else:
            m_atc = re.search(
                r"^.{0,420}?(?:(?i:(?:c[oó]digo\s+atc\)?|ATC))\s*:?\s*[\n| ]*|"
                r"(?i:Grupo\s+(?:farmaco)?terap[eé]utico)\s+)"
                r"[A-Z] ?[O0-9]\d(?: ?[A-Z](?![a-záéíóúñ])(?: ?[A-Z](?![a-záéíóúñ])(?: ?\d{2})?)?)?"
                r"(?:[ ]*[-–][ ]*[A-Z0-9]+(?![a-záéíóúñ]))?[\n|.:; ]*",
                moa,
                flags=re.DOTALL,
            )
            if m_atc:
                rest = moa[m_atc.end() :].strip()
                if rest.startswith((":", ",", ";", "-", "–")):
                    m_sent = re.search(
                        r"^[^.\n]{1,140}[.\n]\s*(?=[A-ZÁÉÍÓÚÑ])", rest.lstrip(":,; -–")
                    )
                    if m_sent and len(rest) - m_sent.end() >= 40:
                        rest = rest.lstrip(":,; -–")[m_sent.end() :].strip()
                cand = rest.lstrip(":. ").strip()
                if len(cand) >= 40:
                    moa = cand
                elif not cand or re.match(r"^[^.]{0,90}\.?$", cand):
                    moa = ""
    if not moa:
        if m["id"] == "cabazitaxel":
            moa = "Agente antineoplásico del grupo de los taxanos que se une a la tubulina, promoviendo su ensamblaje e inhibiendo su despolimerización para bloquear la mitosis celular."
        elif m["id"] == "furosemida":
            moa = "Diurético de asa que inhibe el cotransportador Na+/K+/2Cl- en la rama ascendente gruesa del asa de Henle, aumentando la excreción renal de sodio, cloruro, potasio y agua."
    moa = re.sub(
        r"^(?:Propiedades\s+farmacodin[aá]micas|Mecanismo\s+de\s+acci[oó]n(?:\s+y\s+efectos\s+farmacodin[aá]micos)?|Efectos\s+farmacodin[aá]micos|Propiedades\s+generales|Eficacia\s+cl[ií]nica\s+y\s+seguridad)\s*(?::\s*|\n+)",
        "",
        moa,
        flags=re.IGNORECASE,
    ).strip()
    moa = re.sub(r"\bClinical\s+Trials\b", "Ensayos clínicos", moa)
    m["mechanismOfAction"] = moa

    # Indications cleanup before overview rebuild
    cleaned_inds = []
    seen_inds = set()
    bare_ind_skip_re = re.compile(
        r"^(?:publicidad|indicaciones?\s+terap[eé]uticas?|adultos|niños|adolescentes|"
        r"poblaci[oó]n\s+pedi[aá]trica|pacientes\s+adultos|ancianos)\.?$|"
        r"^.*?\best[aá]n?\s+indicad[oa]s?\s+(?:en|para)(?:\s+el\s+tratamiento\s+de)?(?:\s+las\s+siguientes\s+infecciones)?\s*[:.]?$",
        re.IGNORECASE,
    )
    for ind in m["indications"]:
        nm = clean_prose(ind["name"], drug).lstrip("-•· ").strip()
        nm = re.sub(r"\s*[:;]+$", "", nm).strip()
        if not nm or len(nm) < 5 or bare_ind_skip_re.match(nm):
            continue
        nm = nm[:1].upper() + nm[1:]
        key = nm.lower()
        if key not in seen_inds:
            seen_inds.add(key)
            cleaned_inds.append({"name": nm, "type": ind["type"]})
    m["indications"] = cleaned_inds

    # Clean & rebuild truncated/malformed therapeuticOverview cleanly
    ov_raw = clean_prose(m["therapeuticOverview"], drug)
    ov_raw = ov_raw.replace(":;", ":").replace(";:", ":")
    ov_stripped = re.sub(
        r"^[^:\n]{2,65}?\s+(?:indicado\s+en:|\:)\s*", "", ov_raw, flags=re.IGNORECASE
    ).strip()
    has_dangling_prep = bool(
        re.search(r"\b(?:para|en|de|con|a|como|sobre);\s", ov_raw, re.IGNORECASE)
    )
    needs_ov_rebuild = (
        not ov_raw
        or len(ov_raw) < 16
        or ov_raw.endswith(":")
        or ":;" in ov_raw
        or has_dangling_prep
        or ov_raw.lower().strip(".") in ("adultos", "niños", "población pediátrica")
        or ("indicado en:" in ov_raw.lower() and "indicad" in ov_stripped.lower())
        or bool(
            re.search(r"^(?:está\s+)?indicad[oa]\s+en\b.*:$", ov_raw, re.IGNORECASE)
        )
    )
    if needs_ov_rebuild and m["indications"]:
        good_parts: list[str] = []
        for ind in m["indications"]:
            txt = ind["name"].strip().rstrip(".;:")
            if not txt:
                continue
            if re.search(
                r"\b(?:las siguientes infecciones|tratamiento de las siguientes|en casos de|para|en|de|como|con)\s*$",
                txt,
                re.IGNORECASE,
            ):
                continue
            txt = re.sub(
                r"^(?:para\s+(?:el\s+)?|en\s+(?:el\s+)?|-\s*)",
                "",
                txt,
                flags=re.IGNORECASE,
            ).strip()
            txt = re.sub(
                rf"^(?:{re.escape(drug)}\s+)?(?:est[aá]\s+)?indicad[oa]\s+(?:en|para)\s+(?:el\s+)?",
                "",
                txt,
                flags=re.IGNORECASE,
            ).strip()
            if (
                txt
                and len(txt) >= 6
                and txt.lower() not in {g.lower() for g in good_parts}
            ):
                good_parts.append(txt[:1].upper() + txt[1:])
            if len(good_parts) == 3:
                break
        if not good_parts:
            good_parts = [
                re.sub(r"[:;]+$", "", m["indications"][0]["name"]).strip().rstrip(".")
            ]
        joined = "; ".join(good_parts)
        if len(joined) > 270:
            trunc = joined[:267].rsplit(" ", 1)[0].rstrip(".,;: ")
            words_t = trunc.split()
            while words_t and words_t[-1].lower() in {
                "de",
                "a",
                "en",
                "con",
                "por",
                "para",
                "y",
                "o",
                "u",
                "la",
                "el",
                "los",
                "las",
                "un",
                "una",
                "del",
                "al",
                "como",
                "sobre",
                "su",
            }:
                words_t.pop()
            joined = " ".join(words_t).rstrip(".,;: ") + "..."
        ov_final = f"{drug}: {joined}"
        m["therapeuticOverview"] = (
            ov_final if ov_final.endswith((".", "...", "!")) else ov_final + "."
        )
    else:
        m["therapeuticOverview"] = re.sub(r"\.{4,}", "...", ov_raw)

    # Alerts: drop "Requiere Visado" (Spain SNS) and clean Publicidad
    cleaned_alerts = []
    for a in m["alerts"]:
        if a["name"].strip().lower() == "requiere visado":
            continue
        desc = clean_prose(a["description"], drug)
        if not desc:
            continue
        cleaned_alerts.append(
            {"name": a["name"].strip(), "description": desc, "severity": a["severity"]}
        )
    m["alerts"] = cleaned_alerts

    # Forms & referenceSpecialties: strip agency/source prefixes & drop "Medicamentos" & empty ()
    prefix_re = re.compile(
        r"^(?:DailyMed|AEMPS|Eurostaga|Roemmers|OMS|CIMA|HPRA|EMC),\s*", re.IGNORECASE
    )
    for f in m["forms"]:
        f["substance"] = prefix_re.sub("", f["substance"]).strip()
    cleaned_specs = []
    for r in m["referenceSpecialties"]:
        nm_spec = re.sub(r"\(\s*\)", "", prefix_re.sub("", r["name"])).strip()
        if nm_spec.lower() not in ("medicamentos", "publicidad", ""):
            cleaned_specs.append({**r, "name": nm_spec})
    m["referenceSpecialties"] = cleaned_specs

    # Posology cleanup
    cleaned_pos = []
    seen_pos = set()
    for p in m["posology"]:
        dose = clean_prose(p["usualDose"], drug)
        # Drop dangling colon-only lines at the start or end
        raw_lines = [ln.strip() for ln in dose.splitlines() if ln.strip()]
        while raw_lines and raw_lines[-1].endswith(":") and len(raw_lines) > 1:
            raw_lines.pop()
        if len(raw_lines) > 1 and raw_lines[0].lower() in (
            "posología",
            "posología:",
            "vía oral.",
            "vía oral",
            "vía intravenosa.",
        ):
            raw_lines.pop(0)
        dose = "\n".join(raw_lines).strip()
        dose = re.sub(r"^[.,;:\-•·*]+\s*", "", dose).strip()
        # Restore readable line breaks on giant '|' blocks
        if len(dose) > 400 and " | " in dose:
            dose = re.sub(
                r"\s*\|\s*(?=(?:Población pediátrica|Insuficiencia renal|Insuficiencia hepática|"
                r"Pacientes de edad avanzada|Forma de administración|Monoterapia|Terapia combinada|"
                r"Tabla \d+|Posología|Duración del tratamiento)\b)",
                "\n",
                dose,
            )
        if not dose or dose.endswith(":"):
            continue
        if re.match(r"^(?:vía\s+\w+\.?\s*)?posolog[íi]a\.?$", dose, re.IGNORECASE):
            continue
        if dose.lower() in (
            "dosis",
            "dosificación",
            "forma de administración",
            "adultos",
            "niños",
            "población pediátrica",
        ):
            continue
        # Filter header-only rows that have neither numbers/units nor a clinical rule
        has_dose_signal = bool(
            re.search(
                r"\d+\s*(?:mg|g|mcg|µg|ml|l|ui|mEq|%|kg|gotas?|comprimidos?|cápsulas?|ampollas?|inhalaciones?|puff|veces|horas?|h\b|días?|semanas?)"
                r"|no requiere ajuste|misma que para|contraindicad|no se recomienda|no debe|individualiz|aplicar|dosis única|según (?:criterio|respuesta|niveles|peso)",
                dose,
                re.IGNORECASE,
            )
        )
        if not has_dose_signal and len(dose) < 120:
            continue
        lines = [ln.strip() for ln in dose.splitlines() if ln.strip()]
        if (
            len(lines) >= 8
            and len(dose) <= 500
            and sum(1 for ln in lines if len(ln) < 25) >= 6
        ):
            dose = " | ".join(lines)
        pop_label = p["population"].strip()
        if pop_label in (
            "Población general de la ficha técnica",
            "Población general de la fuente",
        ):
            pop_label = "Adultos / Población general"
        adj = clean_prose(p["commonAdjustments"] or "", drug) or None
        if (
            adj
            and len(adj) > 220
            and (
                "comprimidos se pueden" in adj.lower()
                or "tiempo de absorción" in adj.lower()
            )
        ):
            adj = None
        ind_clean = clean_prose(p["indication"], drug)
        if not ind_clean and cleaned_inds:
            ind_clean = cleaned_inds[0]["name"]
        route_clean = normalize_route(p["route"])
        pos_key = (pop_label.lower(), route_clean.lower(), dose.lower())
        if pos_key in seen_pos:
            continue
        seen_pos.add(pos_key)
        cleaned_pos.append(
            {
                "indication": ind_clean,
                "route": route_clean,
                "pharmaceuticalForm": p["pharmaceuticalForm"].strip(),
                "specificIndication": p["specificIndication"],
                "population": pop_label,
                "usualDose": dose,
                "commonAdjustments": adj,
                "maximumFrequency": p["maximumFrequency"],
                "monitoring": p["monitoring"],
            }
        )
    m["posology"] = cleaned_pos

    # Special populations normalization across ALL 6 keys
    sp = m["specialPopulations"]
    explicit_ci_re = re.compile(
        r"\b(?:est[aá]n?\s+contraindicad[oa]s?|contraindicad[oa]s?\s+(?:en|durante|si)|"
        r"no\s+debe(?:n)?\s+(?:ser\s+)?(?:administrarse|utilizarse|usarse|emplearse|tomarse|recibir)"
        r"(?!\s+(?:más\s+de|a\s+menos\s+que|a\s+no\s+ser\s+que|salvo\s+que|excepto\s+si|repetirse))|"
        r"no\s+se\s+debe(?:n)?\s+(?:administrar|utilizar|usar|emplear)"
        r"(?!\s+(?:más\s+de|a\s+menos\s+que|a\s+no\s+ser\s+que|salvo\s+que|excepto\s+si))|"
        r"no\s+(?:lo|la|los|las)\s+deben\s+(?:tomar|usar|utilizar)|"
        r"prohibid[oa]|categor[ií]a\s+X\b)\b",
        re.IGNORECASE,
    )
    negated_ci_re = re.compile(
        r"\bno\s+est[aá]n?\s+contraindicad|\bsalvo\s+que\s+est[eé]\s+contraindicad|"
        r"\ba\s+menos\s+que\s+est[eé]\s+contraindicad|\bexcepto\s+cuando\s+est[eé]\s+contraindicad|"
        r"\ba\s+menos\s+que\s+sea\s+claramente\s+necesari[oa]|\ba\s+no\s+ser\s+que\s+(?:la\s+situaci[oó]n|el\s+estado|el\s+beneficio)",
        re.IGNORECASE,
    )
    redundant_sp_header_re = re.compile(
        r"^(?:Embarazo|Lactancia|Población\s+pediátrica|Pacientes\s+de\s+edad\s+avanzada|"
        r"Edad\s+avanzada|Pacientes\s+con\s+insuficiencia\s+renal(?:\s+y\s+hepática)?|"
        r"Pacientes\s+con\s+insuficiencia\s+hepática|Insuficiencia\s+renal|Insuficiencia\s+hepática)\s*[:.]?\s*\n+",
        re.IGNORECASE,
    )
    for key, val in sp.items():
        dt = clean_prose(val["detail"], drug)
        dt = redundant_sp_header_re.sub("", dt).strip()
        if key == "pregnancy":
            m_tail = re.search(
                r"\n(?:Lactancia|Fertilidad)\s*(?:\n|:|\s+[A-ZÁÉÍÓÚÑ])", dt
            )
            if m_tail and m_tail.start() >= 45:
                dt = dt[: m_tail.start()].strip()
        lb = val["label"].strip()
        st = val["status"]

        if re.search(
            r"consultar la ficha técnica para esta población|revisar la ficha técnica|^precautions\.?$",
            dt,
            re.IGNORECASE,
        ) or dt.endswith("Precautions."):
            dt = ""
            st = "no_data"
            lb = "Sin datos"
        elif st == "review_required" and not dt:
            st = "no_data"
            lb = "Sin datos"
        elif st == "dose_adjustment_required" and "sin ajuste" in lb.lower():
            st = "no_adjustment"
            lb = "Sin ajuste"
        elif st == "no_data" and dt:
            if re.match(
                r"^(?:sin datos en esta poblaci[oó]n|sin datos identificados;\s*esto no implica[^.]*)\.?$",
                dt,
                re.IGNORECASE,
            ):
                dt = ""
                lb = "Sin datos"
            else:
                st = "assess_risk_benefit"
                lb = "Eval. R/B"

        # Check sentence-by-sentence so a conditional sentence never masks or mimics CI
        ci_hit = False
        if dt:
            for sent in re.split(r"(?<=[.!?])\s+|\n+", dt):
                if explicit_ci_re.search(sent) and not negated_ci_re.search(sent):
                    ci_hit = True
                    break

        if ci_hit and st in (
            "review_required",
            "caution",
            "safe",
            "assess_risk_benefit",
            "no_adjustment",
        ):
            st = "contraindicated"
            if key in ("renalImpairment", "hepaticImpairment") and re.search(
                r"\b(?:grave|sever[oa]|clcr\s*<|estadio\s+final|di[aá]lisis)\b",
                dt,
                re.IGNORECASE,
            ):
                lb = "Contraindicado en grado grave"
            elif key == "pediatrics":
                m_age = re.search(
                    r"menores?\s+de\s+(\d+\s+(?:años|meses|semanas|días))",
                    dt,
                    re.IGNORECASE,
                )
                lb = (
                    f"Contraindicado en < {m_age.group(1)}"
                    if m_age
                    else "Contraindicado en pediatría"
                )
            else:
                lb = "Contraindicado"
        elif (
            st == "contraindicated"
            and not ci_hit
            and "contraindicad" not in lb.lower()
            and "ci" not in lb.lower()
        ):
            st = "assess_risk_benefit"
            if lb == "Revisión requerida":
                lb = "Eval. R/B"
        elif st == "contraindicated" and lb == "Revisión requerida":
            lb = "Contraindicado"

        if key == "pregnancy":
            trims = list(val.get("trimesters", []))
            if "CI" in lb or ci_hit:
                if "1T, 2T: Eval" in lb and "3T: CI" in lb:
                    st = "contraindicated"
                    trims = ["3T"] if not trims else trims
                elif "1T: NR" in lb and "2T, 3T: CI" in lb:
                    st = "contraindicated"
                    trims = ["2T", "3T"] if not trims else trims
                else:
                    st = "contraindicated"
                    if not trims:
                        if re.search(
                            r"tercer trimestre|3\.?er trimestre", dt, re.IGNORECASE
                        ) and not re.search(
                            r"primer trimestre|todo el embarazo", dt, re.IGNORECASE
                        ):
                            trims = ["3T"]
                        else:
                            trims = ["1T", "2T", "3T"]
            if st != "contraindicated" and not (
                st == "not_recommended" and re.search(r"\b[123]T\b", lb)
            ):
                trims = []
            val["trimesters"] = list(dict.fromkeys(trims))

        val["status"] = st
        val["label"] = lb
        val["detail"] = dt

    # Safety: contraindications
    cleaned_ci = []
    seen_ci = set()
    for idx, c in enumerate(m["safety"]["contraindications"]):
        desc = clean_prose(c["description"], drug).lstrip("-•·* ").strip()
        if (
            not desc
            or len(re.sub(r"[\W_]+", "", desc)) < 3
            or desc.lower() == "publicidad"
            or desc.endswith(":")
        ):
            continue
        if re.match(r"^(?:ver|véase|consultar)\s+", desc, re.IGNORECASE):
            continue
        if desc and desc[0].islower():
            if re.match(r"^(?:con|durante|en|tratados)\b", desc):
                desc = (
                    f"Contraindicado en pacientes {desc}"
                    if not desc.startswith(("durante ", "en "))
                    else f"Contraindicado {desc}"
                )
            else:
                desc = desc[:1].upper() + desc[1:]
        cat = c["category"].strip()
        if cat in ("Ficha técnica", "Fuente iVademecum Venezuela", ""):
            if re.search(r"hipersensibilidad|alerg", desc, re.IGNORECASE):
                cat = "Hipersensibilidad y alergias"
            elif re.search(r"embarazo|lactancia", desc, re.IGNORECASE):
                cat = "Embarazo y lactancia"
            elif re.search(r"renal|hepát|hepat", desc, re.IGNORECASE):
                cat = "Función renal y hepática"
            else:
                cat = "Patologías y condiciones clínicas"
        title = clean_prose(c["title"].strip(), drug).lstrip("-•·* ").strip()
        if (
            re.match(r"^Contraindicaci[oó]n\s+\d+$", title)
            or not title
            or title[0].islower()
            or len(title) > 85
        ):
            short = re.split(r"[.;:(]", desc)[0].strip()
            title = (
                short[:72].rstrip(" ,")
                if short
                else f"Contraindicación clínica {idx + 1}"
            )
        if title:
            title = title[:1].upper() + title[1:]
        if desc.lower() not in seen_ci:
            seen_ci.add(desc.lower())
            cleaned_ci.append({"category": cat, "title": title, "description": desc})
    m["safety"]["contraindications"] = cleaned_ci

    # Safety: precautions (unique, drop bare headings & single-brand excipients)
    cleaned_prec = []
    seen_prec = set()
    for p in m["safety"]["precautions"]:
        ps = clean_prose(p, drug)
        if not ps:
            continue
        if EXCIPIENT_PRECAUTION_RE.search(ps):
            continue
        if len(ps) < 40 and (ps.endswith(":") or not re.search(r"[.!?]$", ps)):
            continue
        if ps.lower() not in seen_prec:
            seen_prec.add(ps.lower())
            cleaned_prec.append(ps)
    m["safety"]["precautions"] = cleaned_prec

    # Safety: interactions (pair split CIMA header+description rows, annex lowercase continuations)
    raw_ints = []
    for it in m["safety"]["interactions"]:
        ag = clean_prose(it["agent"], drug).lstrip("-•·* ").strip()
        ds = clean_prose(it["description"], drug).lstrip("-•·* ").strip()
        if not ds or ag.lower() == "información no disponible":
            continue
        if (
            re.match(r"^\[.*\]$", ds)
            or ORPHAN_INTERACTION_RE.match(ds)
            or META_INTERACTION_RE.match(ds)
        ):
            continue
        if ag.lower() in (
            "combinaciones a tener en cuenta",
            "interacciones con otros medicamentos",
            "interacción entre los medicamentos y los alimentos",
            "efectos de otros medicamentos sobre",
            "y régimen posológico",
            "dosis única",
            "celecoxib.c",
            "noretindrona 1 mg",
            "etinil estradiol 35 µg",
        ):
            continue
        # Drop standalone PK dosage cells (agent == description with mg/day regimen and no interaction verb)
        if (
            ag.lower() == ds.lower()
            and not re.search(
                r"\b(?:puede|pueden|debe|deben|aumenta|reduce|inhibe|induce|potencia|contraindicad|evitar|precauci[oó]n|riesgo|disminuye|altera|eleva)\b",
                ds,
                re.IGNORECASE,
            )
            and re.search(
                r"\b\d+\s*(?:mg|µg|mcg|ml|g)\b.*(?:d[ií]a|vez|veces|dosis|seman)",
                ds,
                re.IGNORECASE,
            )
        ):
            continue
        raw_ints.append((it["type"], ag, ds))

    paired_ints = []
    i_idx = 0
    while i_idx < len(raw_ints):
        itype, ag, ds = raw_ints[i_idx]
        # Pair standalone short header row (agent == description, without doses) with the following narrative row
        if (
            i_idx + 1 < len(raw_ints)
            and ag == ds
            and 3 <= len(ag) <= 68
            and not re.search(r"\d+\s*(?:mg|µg|mcg|ml|g)\b", ag, re.IGNORECASE)
            and not re.search(
                r"\b(?:puede|pueden|debe|deben|aumenta|reduce|inhibe|produce|riesgo de|administraci[oó]n)\b",
                ag,
                re.IGNORECASE,
            )
        ):
            nt, nag, nds = raw_ints[i_idx + 1]
            if (
                nag != nds
                and not (nag == ag and nds != ag)
                and (is_broken_interaction_agent(nag) or len(nds) > len(ag))
            ):
                paired_ints.append((nt, ag, nds))
                i_idx += 2
                continue
        # Annex orphaned lowercase line-continuation fragments to previous interaction
        if ds and ds[0].islower() and paired_ints:
            pt, pag, pds = paired_ints[-1]
            paired_ints[-1] = (pt, pag, f"{pds.rstrip()} {ds}".strip())
            i_idx += 1
            continue
        # Drop remaining bare single-heading / risk-group subheaders with no clinical description
        if ag == ds and (
            len(ag) < 85
            and (
                re.match(
                    r"^(?:riesgo de|agentes que|medicamentos que|combinaci[oó]n|combinaciones|asociaciones|usar con precauci)",
                    ds,
                    re.IGNORECASE,
                )
                or not re.search(
                    r"\b(?:puede|pueden|debe|deben|aumenta|reduce|inhibe|induce|potencia|produce|contraindicad|evitar|precauci[oó]n|riesgo|disminuye|altera|eleva|\[)\b",
                    ds,
                    re.IGNORECASE,
                )
            )
        ):
            i_idx += 1
            continue
        paired_ints.append((itype, ag, ds))
        i_idx += 1

    cleaned_int = []
    seen_int = set()
    for itype, ag, ds in paired_ints:
        ag_clean = extract_clean_interaction_agent(ds, ag).lstrip("-•·*( ").strip()
        if not ag_clean or ag_clean.startswith("["):
            ag_clean = extract_clean_interaction_agent(ds, "")
        if len(ag_clean) > 80 or is_broken_interaction_agent(ag_clean):
            ag_clean = extract_clean_interaction_agent(ds, "")
        if ag_clean and ag_clean[0].islower():
            ag_clean = ag_clean[:1].upper() + ag_clean[1:]
        int_key = (ag_clean.lower(), ds.lower())
        if int_key in seen_int:
            continue
        seen_int.add(int_key)
        cleaned_int.append({"type": itype, "agent": ag_clean, "description": ds})
    m["safety"]["interactions"] = cleaned_int

    # Safety: adverseEffects
    cleaned_ae = []
    seen_ae = set()
    intro_ae_re = re.compile(
        r"^(?:"
        r"tabla\s+de\s+reacciones\s+adversas|es\s+de\s+prever\s+que\s+la\s+frecuencia|"
        r"en\s+general(?:\s+el|\s+la|\s+los|\s+este)?\s+.*\s+buena\s+tolerancia|"
        r"el\s+perfil\s+de\s+seguridad|durante\s+los\s+ensayos\s+cl[ií]nicos|"
        r"la\s+seguridad\s+de\b|las\s+reacciones\s+adversas|los\s+efectos\s+adversos|"
        r"se\s+han\s+(?:notificado|observado)|descripci[oó]n\s+de\s+(?:las\s+|algunas\s+)?reacciones|"
        r"poblaci[oó]n\s+pedi[aá]trica$|notificaci[oó]n\s+de\s+sospechas|"
        r"resumen\s+del\s+perfil\s+de\s+seguridad|adem[aá]s\s+de\s+los\s+efectos\s+adversos"
        r")\b",
        re.IGNORECASE,
    )
    freq_only_ae_re = re.compile(
        r"^(?:no\s+conocida[s]?|muy\s+frecuente[s]?|frecuente[s]?|poco\s+frecuente[s]?|"
        r"rara[s]?|muy\s+rara[s]?|frecuencia\s+(?:no\s+conocida|desconocida)|desconocida[s]?)[*†‡§¶#\s]*$",
        re.IGNORECASE,
    )
    for ae_item in m["safety"]["adverseEffects"]:
        nm = clean_prose(ae_item["name"], drug).lstrip("-•·* ").strip()
        nm = re.sub(r"[†‡§¶#]+", "", nm)
        nm = re.sub(r"\*{1,3}", "", nm)
        nm = re.sub(r"\s*,\s*$", "", nm).strip()
        if not nm or len(nm) < 3:
            continue
        if intro_ae_re.match(nm) or freq_only_ae_re.match(nm):
            continue
        if re.search(
            r"notificaram|sistema español de farmacovigilancia|es importante notificar|sistema de clasificación por órganos|exploraciones complementarias:?$|pruebas complementarias:?$|^ver secci|^frecuencia desconocida:?$",
            nm,
            re.IGNORECASE,
        ):
            continue
        nm = re.sub(
            r"^Frecuencia\s+(?:desconocida|muy\s+frecuente|frecuente|poco\s+frecuente|rara|muy\s+rara)\s*:\s*",
            "",
            nm,
            flags=re.IGNORECASE,
        ).strip()
        if not nm or len(nm) < 3 or freq_only_ae_re.match(nm):
            continue
        sys_norm = infer_ae_system(nm, ae_item["system"])
        key = (nm.lower(), sys_norm.lower())
        if key in seen_ae:
            continue
        seen_ae.add(key)
        is_crit = ae_item["critical"]
        if CRITICAL_AE_RE.search(nm):
            is_crit = True
        elif is_crit is None:
            is_crit = False
        cleaned_ae.append(
            {
                "name": nm,
                "system": sys_norm,
                "type": ae_item["type"],
                "frequency": ae_item["frequency"],
                "critical": is_crit,
                "action": ae_item["action"],
            }
        )
    m["safety"]["adverseEffects"] = cleaned_ae

    # PharmacologicalProfile prose cleanup
    for pk_val in m["pharmacologicalProfile"].values():
        if isinstance(pk_val, dict):
            pk_val["summary"] = clean_prose(pk_val.get("summary") or "", drug)
            pk_val["detail"] = clean_prose(pk_val.get("detail") or "", drug)

    # Provenance referential integrity: keep only sourceIds that exist in m["sources"]
    valid_sids = {s["id"] for s in m["sources"]}
    vademecum_sids = [s["id"] for s in m["sources"] if "vademecum.es" in s["url"]]
    clean_prov = []
    seen_prov = set()
    for pr in m["provenance"]:
        sid = pr["sourceId"]
        if sid not in valid_sids and sid.startswith("vademecum-es-") and vademecum_sids:
            sid = vademecum_sids[0]
        if sid not in valid_sids:
            continue
        pkey = (pr["path"], sid)
        if pkey not in seen_prov:
            seen_prov.add(pkey)
            clean_prov.append({**pr, "sourceId": sid})
    m["provenance"] = clean_prov

    return m


def apply_override(m: dict, ov: dict) -> dict:
    mode = ov["mode"]
    if mode == "replace":
        for k in (
            "name",
            "atc",
            "therapeuticGroup",
            "therapeuticOverview",
            "mechanismOfAction",
            "indications",
            "alerts",
            "posology",
            "forms",
            "specialPopulations",
            "safety",
            "pharmacologicalProfile",
        ):
            if k in ov:
                m[k] = ov[k]
        m["sources"] = ov["sources"]
        sid = ov["sources"][0]["id"]
        m["provenance"] = [
            {
                "path": p,
                "sourceId": sid,
                "sourceSection": p.strip("/"),
                "extractionMethod": "source_summary",
            }
            for p in (
                "/therapeuticOverview",
                "/mechanismOfAction",
                "/indications",
                "/alerts",
                "/posology",
                "/forms",
                "/specialPopulations",
                "/safety",
                "/pharmacologicalProfile",
            )
        ]
    elif mode == "patch":
        for k in (
            "name",
            "atc",
            "therapeuticGroup",
            "therapeuticOverview",
            "mechanismOfAction",
            "indications",
            "alerts",
            "posology",
            "forms",
            "specialPopulations",
            "pharmacologicalProfile",
        ):
            if k in ov:
                m[k] = ov[k]
        if "posology_fix_renal" in ov:
            fix = ov["posology_fix_renal"]
            fixed_rows = []
            for row in m["posology"]:
                if (
                    row["population"] == "Insuficiencia renal"
                    and "función renal normal" in row["usualDose"].lower()
                ):
                    row = {**row, **fix}
                fixed_rows.append(row)
            m["posology"] = fixed_rows
        if "safety_adverseEffects_replace" in ov:
            m["safety"]["adverseEffects"] = ov["safety_adverseEffects_replace"]
        if "indications" in ov and "posology" not in ov and m["indications"]:
            default_ind = m["indications"][0]["name"]
            for row in m["posology"]:
                if not (row.get("indication") or "").strip():
                    row["indication"] = default_ind
        if "sources_append" in ov:
            existing_urls = {s["url"] for s in m["sources"]}
            # Update legacy/pre-phase2 vademecum.es source entries in-place so provenance stays aligned
            v_urls = {s["url"] for s in ov["sources_append"]}
            m["sources"] = [
                s
                for s in m["sources"]
                if "vademecum.es" not in s["url"] or s["url"] in v_urls
            ]
            existing_urls = {s["url"] for s in m["sources"]}
            for s in ov["sources_append"]:
                if s["url"] not in existing_urls:
                    m["sources"].append(s)
                    if not any(pr["sourceId"] == s["id"] for pr in m["provenance"]):
                        m["provenance"].append(
                            {
                                "path": "/safety/adverseEffects",
                                "sourceId": s["id"],
                                "sourceSection": "Reacciones adversas y poblaciones especiales",
                                "extractionMethod": "source_summary",
                            }
                        )
    return m


def richness_score(m: dict, replace_ids: set[str]) -> tuple:
    return (
        1 if m["id"] in replace_ids else 0,
        len(m["posology"]) * 2
        + len(m["safety"]["adverseEffects"])
        + len(m["safety"]["contraindications"]) * 2,
        len(m["indications"]),
    )


def build_merge_map(monos: dict[str, dict], prod_links: Counter) -> dict[str, str]:
    merge_map = dict(EXPLICIT_MERGES)
    by_stem: dict[str, list[str]] = {}
    for mid in monos:
        if mid in DELETE_MONOGRAPH_IDS or mid in merge_map or mid in NO_MERGE_IDS:
            continue
        if any(mid.endswith(s) for s in ROUTE_SUFFIXES):
            continue
        toks = [t for t in mid.split("-") if t not in SALT_WORDS]
        stem = "-".join(toks)
        if stem:
            by_stem.setdefault(stem, []).append(mid)

    for stem, mids in by_stem.items():
        if len(mids) <= 1:
            continue
        # Only merge if ATC level-4 matches across all non-empty ATCs
        atc4 = {
            monos[mid]["atc"]["code"][:4] for mid in mids if monos[mid]["atc"]["code"]
        }
        if len(atc4) > 1:
            continue
        # Choose canonical: exact stem if present, else highest product link count
        if stem in mids:
            canon = stem
        else:
            canon = max(
                mids, key=lambda x: (prod_links[x], len(monos[x]["posology"]), -len(x))
            )
        for mid in mids:
            if mid != canon:
                merge_map[mid] = canon
    return merge_map


def dedup_list_keep_order(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def main() -> int:
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    overrides = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    replace_ids = {k for k, v in overrides.items() if v.get("mode") == "replace"}

    # 1. Clean product texts & E.F.G.39.033
    for p in data["products"]:
        p["nombre"] = p["nombre"].replace("â€“", "–")
        pa = (p.get("principioActivo") or "").strip()
        if pa:
            parts = [part.strip() for part in pa.split(" - ") if part.strip()]
            deduped = dedup_list_keep_order(parts)
            p["principioActivo"] = " - ".join(deduped)
        if p["ef"] == "E.F.G.39.033":
            if "hidroclorotiazida" not in p["monographIds"]:
                p["monographIds"] = dedup_list_keep_order(
                    p["monographIds"] + ["hidroclorotiazida"]
                )
            if "hidroclorotiazida" not in p["canonicalIngredientIds"]:
                p["canonicalIngredientIds"] = dedup_list_keep_order(
                    p["canonicalIngredientIds"] + ["hidroclorotiazida"]
                )
            p["ingredientLinkStatus"] = "inferred_complete"

    # Count current product links per monograph before merge
    prod_links = Counter()
    for p in data["products"]:
        for mid in set(
            p.get("monographIds", []) + p.get("combinationMonographIds", [])
        ):
            prod_links[mid] += 1

    monos = {m["id"]: m for m in data["monographs"]}

    # 2. Merge duplicates and delete empty/non-drug shells
    merge_map = build_merge_map(monos, prod_links)
    for donor, canon in merge_map.items():
        if donor not in monos or canon not in monos:
            continue
        dm = monos[donor]
        cm = monos[canon]
        keep_id = cm["id"]
        keep_name = cm["name"]
        merged_aliases = dedup_list_keep_order(
            cm["sismedAliases"] + dm["sismedAliases"]
        )
        keep_pos = list(cm["posology"])
        keep_ind = list(cm["indications"])

        # Copy richer clinical content into canonical if donor is richer (without losing canonical name/posology)
        if richness_score(dm, replace_ids) > richness_score(cm, replace_ids):
            cm.update(dm)
            cm["id"] = keep_id
            cm["name"] = keep_name
            if len(keep_pos) > len(cm["posology"]):
                cm["posology"] = keep_pos
            if len(keep_ind) > len(cm["indications"]):
                cm["indications"] = keep_ind
        else:
            if not cm["posology"] and dm["posology"]:
                cm["posology"] = dm["posology"]
            if (
                len(cm["safety"]["adverseEffects"]) < 5
                and len(dm["safety"]["adverseEffects"]) >= 10
            ):
                cm["safety"]["adverseEffects"] = dm["safety"]["adverseEffects"]
            if (
                not cm["safety"]["contraindications"]
                and dm["safety"]["contraindications"]
            ):
                cm["safety"]["contraindications"] = dm["safety"]["contraindications"]
            if not cm["safety"]["interactions"] and dm["safety"]["interactions"]:
                cm["safety"]["interactions"] = dm["safety"]["interactions"]
            if not cm["therapeuticOverview"] and dm["therapeuticOverview"]:
                cm["therapeuticOverview"] = dm["therapeuticOverview"]
            if not cm["mechanismOfAction"] and dm["mechanismOfAction"]:
                cm["mechanismOfAction"] = dm["mechanismOfAction"]
            if (
                not (cm["atc"]["code"] or "").strip()
                and (dm["atc"]["code"] or "").strip()
            ):
                cm["atc"] = dm["atc"]
                cm["therapeuticGroup"] = dm["therapeuticGroup"]

        cm["sismedAliases"] = merged_aliases
        seen_forms = {
            (f["substance"], f["concentration"], f["pharmaceuticalForm"])
            for f in cm["forms"]
        }
        for f in dm["forms"]:
            key = (f["substance"], f["concentration"], f["pharmaceuticalForm"])
            if key not in seen_forms:
                seen_forms.add(key)
                cm["forms"].append(f)

    # Remove donors & deleted shells
    removed_ids = set(merge_map.keys()) | DELETE_MONOGRAPH_IDS
    for rid in removed_ids:
        monos.pop(rid, None)

    # Rewrite references in products & historicalProducts
    def remap(id_list: list[str]) -> list[str]:
        mapped = [merge_map.get(x, x) for x in id_list]
        return dedup_list_keep_order([x for x in mapped if x in monos])

    for p in data["products"]:
        p["monographIds"] = remap(p.get("monographIds", []))
        p["combinationMonographIds"] = remap(p.get("combinationMonographIds", []))
        if p.get("productMonographReference"):
            p["productMonographReference"]["monographIds"] = remap(
                p["productMonographReference"].get("monographIds", [])
            )
    for hp in data["historicalProducts"]:
        hp["monographIds"] = remap(hp.get("monographIds", []))

    # 3. Apply curated vademecum.es overrides and clean all remaining monographs
    for mid, m in monos.items():
        if mid in overrides:
            apply_override(m, overrides[mid])
        clean_monograph_fields(m)

    # 4. Enrich missing sismedAliases on monographs & link clear single-ingredient unlinked products
    alias_lookup: dict[str, str] = {}
    for mid, m in monos.items():
        alias_lookup[norm_search(m["name"])] = mid
        alias_lookup[mid.replace("-", " ")] = mid
        for al in m["sismedAliases"]:
            alias_lookup[norm_search(al)] = mid

    # Link obvious single-ingredient unlinked products (keep partial untouched & multi-ingredient unlinked)
    for p in data["products"]:
        if p["ingredientLinkStatus"] == "unlinked" and p.get("principioActivo"):
            pa = p["principioActivo"].strip()
            if " - " not in pa:
                norm_pa = norm_search(pa)
                if norm_pa in alias_lookup:
                    mid = alias_lookup[norm_pa]
                    p["monographIds"] = [mid]
                    if mid not in p["canonicalIngredientIds"]:
                        p["canonicalIngredientIds"] = dedup_list_keep_order(
                            p["canonicalIngredientIds"] + [mid]
                        )
                    p["ingredientLinkStatus"] = "complete"
                    if pa not in monos[mid]["sismedAliases"]:
                        monos[mid]["sismedAliases"].append(pa)

    # Ensure sismedAliases case-insensitive uniqueness while preserving exact strings
    for m in monos.values():
        m["sismedAliases"] = dedup_list_keep_order(
            [a.strip() for a in m["sismedAliases"] if a.strip()]
        )

    # Sort monographs deterministically by id
    data["monographs"] = [monos[k] for k in sorted(monos.keys())]

    # 5. Recompute statistics accurately matching import_cases.py
    prods = data["products"]
    hprods = data["historicalProducts"]
    stats = data["statistics"]
    stats["products"] = len(prods)
    stats["productsWithMonograph"] = sum(bool(p["monographIds"]) for p in prods)
    stats["productsWithoutMonograph"] = sum(not p["monographIds"] for p in prods)
    stats["productsWithoutActiveIngredient"] = sum(
        not p["principioActivo"] for p in prods
    )
    stats["distinctActiveIngredients"] = len(
        {to_slug(p["principioActivo"]) for p in prods if p["principioActivo"]}
    )
    stats["linkedActiveIngredients"] = len(
        {
            to_slug(p["principioActivo"])
            for p in prods
            if p["ingredientLinkStatus"] in {"complete", "partial"}
            and p["principioActivo"]
        }
    )
    stats["completeIngredientCoverage"] = sum(
        p["ingredientLinkStatus"] == "complete" for p in prods
    )
    stats["partialIngredientCoverage"] = sum(
        p["ingredientLinkStatus"] == "partial" for p in prods
    )
    stats["productsWithInferredIngredients"] = sum(
        p["ingredientResolution"] == "product_name_inference" for p in prods
    )
    stats["productsWithHistoricalMatches"] = sum(
        p["ingredientResolution"] == "historical_product_match" for p in prods
    )
    stats["productsWithSupplementaryData"] = sum(
        bool(p["supplementaryIngredientIds"]) for p in prods
    )
    stats["productsWithCombinationMonograph"] = sum(
        bool(p["combinationMonographIds"]) for p in prods
    )
    stats["productsWithProductReference"] = sum(
        p.get("productMonographReference") is not None for p in prods
    )
    stats["availableMonographs"] = len(data["monographs"])
    stats["linkedMonographs"] = len(
        {mid for p in prods for mid in p["monographIds"]}
        | {mid for hp in hprods for mid in hp["monographIds"]}
    )
    # Recompute historical summary counts as well
    stats["historicalProducts"] = len(hprods)
    stats["historicalProductsWithMonograph"] = sum(
        bool(hp["monographIds"]) for hp in hprods
    )
    stats["historicalProductsWithoutMonograph"] = sum(
        not hp["monographIds"] for hp in hprods
    )
    stats["historicalCompleteIngredientCoverage"] = sum(
        hp.get("ingredientLinkStatus") == "complete" for hp in hprods
    )

    # Sync supplementaryIngredients inside main dataset and supplementary_ingredient_data.json
    supp_data = json.loads(SUPP_PATH.read_text(encoding="utf-8"))
    for entry in data.get("supplementaryIngredients", []):
        entry["monographGenerated"] = entry["ingredientId"] in monos
    for entry in supp_data.get("ingredients", []):
        entry["monographGenerated"] = entry["ingredientId"] in monos

    # Validate before writing
    serialized = json.dumps(data, ensure_ascii=False, indent=2)
    validate_vademecum(serialized.encode("utf-8"))
    for m in data["monographs"]:
        Monograph.model_validate(m)

    # Write main dataset, monographs/ dir, and supplementary_ingredient_data.json
    DATASET_PATH.write_text(serialized + "\n", encoding="utf-8")
    SUPP_PATH.write_text(
        json.dumps(supp_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Sync monographs/*.json 1:1
    for old_file in MONOGRAPHS_DIR.glob("*.json"):
        if old_file.stem not in monos:
            old_file.unlink()
    for mid, m in monos.items():
        (MONOGRAPHS_DIR / f"{mid}.json").write_text(
            json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    print(
        f"Curated successfully: {len(data['monographs'])} monographs "
        f"(merged {len(merge_map)}, deleted {len(DELETE_MONOGRAPH_IDS)}), "
        f"{stats['productsWithMonograph']}/{stats['products']} linked products."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
