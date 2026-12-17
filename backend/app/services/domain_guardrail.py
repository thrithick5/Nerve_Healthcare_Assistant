"""Fast, deterministic + context-aware medical domain guardrail for Nerve."""

from __future__ import annotations

import logging
import re
import zlib
from typing import Any, Optional

logger = logging.getLogger(__name__)

_REFUSAL_TEMPLATES: tuple[str, ...] = (
    (
        "I am Nerve, a dedicated healthcare assistant, so I can only answer medical, "
        "health, medication, and wellness-related questions. Please feel free to ask me "
        "anything about symptoms, medicines, treatments, or general well-being!"
    ),
    (
        "As Nerve, a dedicated healthcare assistant, my scope is limited to medical, "
        "health, medication, and wellness topics. I'm unable to help with general non-health "
        "queries, but I'd be glad to assist if you have any health or medical questions."
    ),
    (
        "I'm Nerve, a dedicated healthcare assistant built exclusively for medical, health, "
        "medication, and wellness support. That question falls outside the healthcare domain, "
        "so please let me know if there's a symptom, medication, or health topic I can help with."
    ),
    (
        "Sorry, I can't help with that topic—Nerve is a dedicated healthcare assistant "
        "and only handles medical, health, medication, and wellness-related questions. "
        "Feel free to ask any health or medical question whenever you need support."
    ),
    (
        "Nerve is a dedicated healthcare assistant designed solely to answer medical, "
        "health, medication, and wellness questions. I can't assist with non-medical requests, "
        "but please reach out anytime with a health, symptom, or medication question."
    ),
)

_TECH_TABLET_EXCLUSION_RE = re.compile(
    r"\b(?:android|ipad|apple|samsung|galaxy\s+tab|lenovo|xiaomi|fire\s+hd|surface|"
    r"stylus|laptop|gaming|ram|gb|inch|screen|battery|charger)\b.*\btablets?\b"
    r"|\btablets?\b.*\b(?:android|ipad|apple|samsung|lenovo|xiaomi|stylus|inch|ram|gb|"
    r"battery|charger|gaming|specs|review)\b",
    re.IGNORECASE,
)

_TECH_VIRUS_EXCLUSION_RE = re.compile(
    r"\b(?:computer\s+virus|antivirus|anti-virus|malware|ransomware|trojan|spyware|"
    r"adware|phishing|windows\s+defender)\b",
    re.IGNORECASE,
)

_GREETING_PREFIX_RE = re.compile(
    r"^(?:hi+|hello+|hey+|good\s+(?:morning|afternoon|evening|night)|greetings|namaste|"
    r"thanks(?:\s+a\s+lot|\s+so\s+much)?|thank\s+you(?:\s+(?:very\s+)?much|\s+so\s+much)?|"
    r"thx|ty)(?:\s+nerve)?(?:[,!.\s]+)",
    re.IGNORECASE,
)

_STANDALONE_GREETING_RE = re.compile(
    r"^(?:"
    r"hi+|hello+|hey+|heyy+|greetings|namaste|"
    r"good\s+(?:morning|afternoon|evening|night)|"
    r"thanks(?:\s+a\s+lot|\s+so\s+much)?|thank\s+you(?:\s+(?:very\s+)?much|\s+so\s+much)?|"
    r"thank\s*u|thx|ty|cheers|"
    r"bye|goodbye|see\s+you|take\s+care|"
    r"ok|okay|got\s+it|understood|noted|alright|sure|cool|nice|great|awesome|"
    r"how\s+are\s+you(?:\s+doing)?|who\s+are\s+you|what\s+are\s+you|"
    r"what\s+can\s+you\s+do|help(?:\s+me)?"
    r")(?:\s+(?:nerve|there|assistant|doc|doctor))?[?!.\s]*$",
    re.IGNORECASE,
)

# Unambiguous medical, health, symptom, drug, facility, and wellness keywords.
_MEDICAL_KEYWORDS_RE = re.compile(
    r"\b(?:"
    # Core healthcare & clinical terms
    r"medical|medicine|medicines|medication|medications|healthcare|health\s+care|"
    r"health|healthy|wellness|clinical|clinic|clinics|hospital|hospitals|"
    r"pharmacy|pharmacies|pharmacist|drugstore|chemist|medical\s+store|dispensary|"
    r"doctor|doctors|physician|surgeon|nurse|midwife|paramedic|dentist|dental|"
    r"cardiologist|dermatologist|neurologist|orthopedic|orthopaedic|pediatrician|"
    r"paediatrician|gynecologist|gynaecologist|psychiatrist|psychologist|optometrist|"
    r"ophthalmologist|urologist|nephrologist|oncologist|endocrinologist|"
    r"gastroenterologist|pulmonologist|physiotherapist|physiotherapy|physical\s+therapy|"
    r"emergency\s+room|urgent\s+care|trauma\s+center|intensive\s+care|icu|ambulance|"
    r"first\s+aid|cpr|defibrillator|telemedicine|checkup|check-up|consultation|"
    r"diagnosis|diagnose|diagnostic|prognosis|symptom|symptoms|syndrome|disease|"
    r"diseases|illness|sickness|disorder|condition|infection|infections|infected|"
    r"treatment|treatments|therapy|remedy|remedies|cure|prevention|preventive|"
    r"recovery|rehab|rehabilitation|surgery|surgical|operation|transplant|"
    r"chemotherapy|radiation\s+therapy|dialysis|biopsy|endoscopy|colonoscopy|"
    r"mammogram|pap\s+smear|ultrasound|sonography|x-?ray|mri|ct\s+scan|ecg|ekg|"
    r"echocardiogram|blood\s+test|urine\s+test|stool\s+test|lab\s+test|lab\s+report|"
    r"pathology|blood\s+bank|blood\s+pressure|blood\s+sugar|sugar\s+level|"
    r"heart\s+rate|pulse\s+rate|oxygen\s+level|spo2|oximeter|thermometer|"
    r"stethoscope|glucometer|body\s+temperature|bmi|"
    # Symptoms & pain
    r"pain|pains|painful|ache|aches|aching|headache|headaches|migraine|migraines|"
    r"earache|toothache|backache|stomachache|stomach\s+ache|belly\s+ache|"
    r"shoulder\s+pain|leg\s+pain|back\s+pain|neck\s+pain|chest\s+pain|knee\s+pain|"
    r"joint\s+pain|muscle\s+pain|body\s+pain|abdominal\s+pain|pelvic\s+pain|"
    r"sore\s+throat|soreness|cramp|cramps|cramping|spasm|spasms|throbbing|"
    r"numbness|numb|tingling|swelling|swollen|inflamed|inflammation|lump|bump|"
    r"rash|rashes|hives|itch|itching|itchy|blister|blisters|bruise|bruises|bruised|"
    r"bleed|bleeding|hemorrhage|haemorrhage|wound|wounds|laceration|abrasion|"
    r"sunburn|burn\s+injury|fracture|fractured|sprain|sprained|strain|strained|"
    r"dislocation|dislocated|stiffness|dizzy|dizziness|vertigo|lightheaded|"
    r"fainting|fainted|syncope|nausea|nauseous|vomit|vomiting|diarrhea|diarrhoea|"
    r"constipation|bloating|flatulence|heartburn|acid\s+reflux|indigestion|"
    r"cough|coughing|phlegm|mucus|sputum|sneeze|sneezing|wheeze|wheezing|"
    r"breathless|breathlessness|shortness\s+of\s+breath|difficulty\s+breathing|"
    r"trouble\s+breathing|congestion|runny\s+nose|sinus|sinuses|hoarseness|"
    r"fever|fevers|febrile|chills|sweating|night\s+sweats|fatigue|exhaustion|"
    r"lethargy|weakness|insomnia|sleeplessness|snoring|sleep\s+apnea|"
    r"seizure|seizures|convulsion|tremor|tremors|palpitations|chest\s+tightness|"
    r"blurred\s+vision|double\s+vision|tinnitus|gum\s+bleeding|ulcer|ulcers|"
    r"jaundice|dehydration|dehydrated|appetite\s+loss|weight\s+loss|weight\s+gain|"
    r"hair\s+loss|hair\s+fall|dandruff|acne|pimple|pimples|eczema|psoriasis|"
    r"dermatitis|rosacea|vitiligo|wart|warts|scabies|ringworm|"
    r"snake\s+bite|dog\s+bite|insect\s+bite|animal\s+bite|bee\s+sting|"
    r"car\s+accident|road\s+accident|car\s+sickness|motion\s+sickness|"
    # Medications, forms, pharma & common drug names
    r"drug|drugs|pill|pills|capsule|capsules|syrup|syrups|suspension|ointment|"
    r"lotion|eyedrops|eye\s+drops|eardrops|ear\s+drops|nasal\s+spray|inhaler|"
    r"nebulizer|suppository|injection|injections|vaccine|vaccines|vaccination|"
    r"immunization|booster\s+shot|tetanus\s+shot|flu\s+shot|"
    r"dose|dosage|overdose|prescription|rx|otc|over-the-counter|"
    r"side\s+effect|side\s+effects|adverse\s+effect|adverse\s+effects|"
    r"contraindication|contraindications|drug\s+interaction|interactions|"
    r"antibiotic|antibiotics|antiviral|antifungal|antiseptic|analgesic|"
    r"painkiller|painkillers|antacid|antihistamine|steroid|corticosteroid|"
    r"beta\s+blocker|beta-blocker|ace\s+inhibitor|insulin|statin|statins|"
    r"paracetamol|acetaminophen|ibuprofen|aspirin|naproxen|diclofenac|"
    r"dolo|crocin|calpol|inderal|propranolol|atenolol|metoprolol|amlodipine|"
    r"losartan|telmisartan|atorvastatin|rosuvastatin|omeprazole|pantoprazole|"
    r"esomeprazole|rabeprazole|ranitidine|famotidine|cetirizine|levocetirizine|"
    r"loratadine|fexofenadine|allegra|montelukast|montair|azithromycin|azithral|"
    r"amoxicillin|augmentin|ciprofloxacin|doxycycline|metronidazole|prednisone|"
    r"prednisolone|levothyroxine|thyronorm|metformin|glycomet|glimepiride|"
    r"sertraline|fluoxetine|escitalopram|alprazolam|clonazepam|lorazepam|"
    r"gabapentin|pregabalin|tramadol|combiflam|saridon|sinarest|ecosprin|"
    r"shelcal|pan-?d|pan\s+40|becosules|benadryl|zyrtec|claritin|tylenol|"
    r"advil|motrin|aleve|nexium|prilosec|lipitor|crestor|glucophage|xanax|"
    r"vitamin|vitamins|multivitamin|supplement|supplements|probiotic|probiotics|"
    r"omega-?3|folate|folic\s+acid|biotin|calcium|iron\s+tablet|zinc\s+tablet|"
    r"magnesium|electrolyte|electrolytes|ors|oral\s+rehydration|melatonin|"
    # Diseases & conditions
    r"diabetes|diabetic|hypertension|hypotension|cholesterol|triglycerides|"
    r"asthma|copd|bronchitis|pneumonia|tuberculosis|covid|covid-?19|coronavirus|"
    r"influenza|common\s+cold|cold\s+and\s+flu|sinusitis|tonsillitis|strep\s+throat|"
    r"malaria|dengue|typhoid|cholera|hepatitis|hiv|aids|herpes|hpv|uti|"
    r"kidney\s+stone|gallstone|appendicitis|gastritis|gerd|ibs|crohn|celiac|"
    r"cirrhosis|fatty\s+liver|anemia|anaemia|leukemia|leukaemia|stroke|"
    r"heart\s+attack|cardiac|angina|arrhythmia|atrial\s+fibrillation|heart\s+failure|"
    r"arthritis|osteoarthritis|rheumatoid|gout|osteoporosis|sciatica|slipped\s+disc|"
    r"scoliosis|epilepsy|parkinson|alzheimer|dementia|neuropathy|multiple\s+sclerosis|"
    r"cancer|tumor|tumour|benign|malignant|lupus|allergy|allergies|allergic|"
    r"anaphylaxis|thyroid|hypothyroid|hyperthyroid|pcos|pcod|endometriosis|"
    r"fibroid|infertility|menopause|menstrual|menstruation|pregnancy|pregnant|"
    r"prenatal|postnatal|trimester|breastfeeding|lactation|miscarriage|"
    r"depression|depressive|anxiety|panic\s+attack|ptsd|ocd|adhd|autism|bipolar|"
    r"schizophrenia|anorexia|bulimia|mental\s+health|stress\s+management|burnout|"
    # Lab markers & anatomy
    r"hemoglobin|haemoglobin|hba1c|wbc|rbc|platelet|platelets|creatinine|"
    r"bilirubin|tsh|crp|esr|lipid\s+profile|liver\s+function|kidney\s+function|"
    r"cbc|anatomy|organ|organs|cardiovascular|respiratory|digestive|nervous\s+system|"
    r"immune\s+system|immunity|endocrine|metabolism|kidney|kidneys|liver|lungs|"
    r"stomach|intestine|colon|bowel|bladder|pancreas|spleen|gallbladder|prostate|"
    r"uterus|ovary|ovaries|cervix|vagina|vaginal|testicle|spinal\s+cord|vertebra|"
    r"tendon|ligament|cartilage|artery|arteries|vein|veins|lymph\s+node|"
    # Nutrition & health-oriented wellness
    r"nutrition|nutritional|nutrient|nutrients|dietary|diabetic\s+diet|gut\s+health|"
    r"hydration|hydrated|sleep\s+hygiene|circadian|ergonomics|posture|"
    r"oral\s+hygiene|skincare|sunscreen|spf|teething|geriatric"
    r")\b",
    re.IGNORECASE,
)

_MEDICAL_SUFFIX_RE = re.compile(
    r"\b[a-z]{4,}(?:"
    r"itis|osis|emia|aemia|pathy|algia|ectomy|otomy|ostomy|plasty|scopy|"
    r"cardiogram|mammogram|sonogram|angiogram|graphy|iasis|megaly|penia|"
    r"phobia|rrhea|rrhoea|stasis|trophy|plasia|plegia|pnea|pnoea|"
    r"carcinoma|melanoma|lymphoma|lipoma|sarcoma|fibroma|glioma|adenoma|"
    r"myoma|hematoma|glaucoma|papilloma|"
    r"cillin|mycin|cycline|floxacin|statin|pril|sartan|olol|dipine|prazole|"
    r"tidine|setron|triptan|mab|vir|azole|conazole|lukast|phylline|barbital|"
    r"zepam|zolam|caine|parin|platin|rubicin|taxel|gliptin|flozin|glutide|"
    r"oxacin|micin|pheniramine|cetam"
    r")\b",
    re.IGNORECASE,
)

# Polysemous body-part + symptom pairing (avoids false positives on "arm of chair", "back of car", etc.)
_BODY_PART_RE = re.compile(
    r"\b(?:head|neck|throat|shoulder|shoulders|arm|arms|elbow|elbows|wrist|wrists|"
    r"hand|hands|finger|fingers|thumb|chest|breast|breasts|rib|ribs|back|spine|"
    r"hip|hips|groin|leg|legs|thigh|thighs|knee|knees|calf|calves|ankle|ankles|"
    r"foot|feet|toe|toes|heel|eye|eyes|ear|ears|nose|jaw|tooth|teeth|gum|gums|"
    r"tongue|lip|lips|stomach|belly|abdomen|pelvis|skin|scalp|joint|joints|"
    r"muscle|muscles|nerve|nerves|heart|lung|brain)\b",
    re.IGNORECASE,
)

_SYMPTOM_MODIFIER_RE = re.compile(
    r"\b(?:pain|pains|ache|aches|aching|hurt|hurts|hurting|sore|stiff|stiffness|"
    r"swollen|swelling|itch|itching|itchy|burn|burning|numb|numbness|tingle|tingling|"
    r"cramp|cramps|spasm|broken|fracture|fractured|sprain|sprained|strain|strained|"
    r"twisted|dislocated|bleed|bleeding|bruise|bruised|rash|lump|bump|weak|weakness|"
    r"injury|injured|infection|infected|discharge|blurry|ringing|redness|tender|"
    r"throbbing|tightness|tight|heavy|heaviness|tenderness|congested|blocked|"
    r"dryness|peeling|bleeds|spotting)\b",
    re.IGNORECASE,
)

# Dosage pattern like "650 mg", "500mg", "10 ml", or "<drug-word> <common-strength>"
_DOSAGE_UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ug|ml|iu|meq)\b",
    re.IGNORECASE,
)

_DRUG_STRENGTH_CONTEXT_RE = re.compile(
    r"\b[a-z][a-z\-]{2,}\s+(?:5|10|20|25|40|50|75|100|120|150|200|250|300|400|500|625|650|800|1000)\b"
    r"(?:\s*(?:mg|mcg|ml|tablet|tablets|tab|capsule|capsules|syrup))?",
    re.IGNORECASE,
)

# Infectious/biological virus check when not preceded by computer/malware qualifiers.
_BIO_VIRUS_RE = re.compile(r"\b(?:virus|viral|bacteria|bacterial|fungal|parasite|parasitic)\b", re.IGNORECASE)

# Clearly non-medical domains (checked ONLY after medical signals do not match).
_NON_MEDICAL_RE = re.compile(
    r"\b(?:"
    # Vehicles & transport
    r"car|cars|sedan|suv|truck|trucks|motorcycle|motorbike|scooter|bicycle|"
    r"airplane|aeroplane|aircraft|train|trains|vehicle|vehicles|horsepower|"
    r"mileage|gearbox|transmission|carburetor|tesla|toyota|honda|bmw|mercedes|"
    r"ford|ferrari|lamborghini|hyundai|"
    # Time, calendar & weather
    r"time\s+now|current\s+time|timezone|time\s+zone|today'?s\s+date|current\s+date|"
    r"day\s+of\s+the\s+week|weather|forecast|climate\s+change|humidity\s+outside|"
    r"rain\s+today|raining\s+today|snowing|thunderstorm|hurricane|cyclone|tornado|"
    # Politics, history, geography & trivia
    r"president|prime\s+minister|election|elections|parliament|senate|congress|"
    r"politician|political\s+party|constitution|capital\s+of|population\s+of|"
    r"currency\s+of|flag\s+of|world\s+war|history\s+of|geography|continent|"
    r"solar\s+system|black\s+hole|black\s+holes|galaxy|planet|planets|"
    # Sports, gaming & entertainment
    r"cricket|football|soccer|basketball|tennis|baseball|hockey|golf|ipl|fifa|"
    r"nba|nfl|olympics|world\s+cup|cricket\s+match|football\s+match|soccer\s+match|"
    r"tennis\s+match|who\s+won|scoreboard|wicket|movie|movies|film|cinema|netflix|"
    r"anime|manga|cartoon|song|songs|lyrics|album|singer|actor|actress|director|"
    r"video\s+game|gaming|playstation|xbox|nintendo|chess|sudoku|poker|"
    # Programming, software & IT
    r"python|javascript|typescript|java|c\+\+|golang|rust|ruby|php|html|css|sql|"
    r"react|angular|vue|django|flask|fastapi|nodejs|node\.js|docker|kubernetes|"
    r"github|git|algorithm|sort\s+a\s+list|binary\s+search|linked\s+list|"
    r"programming|coding|compiler|debugging|software\s+engineering|"
    r"machine\s+learning|neural\s+network|bitcoin|ethereum|cryptocurrency|"
    r"blockchain|nft|iphone|android|laptop|gpu|cpu|linux|windows|macos|"
    # Finance, math, travel, cooking & creative writing
    r"stock\s+price|stock\s+market|share\s+price|mutual\s+fund|income\s+tax|"
    r"mortgage|loan\s+interest|flight\s+ticket|hotel\s+booking|sightseeing|"
    r"recipe|bake\s+a|chocolate\s+cake|biryani|write\s+a\s+poem|write\s+an\s+essay|"
    r"write\s+a\s+story|tell\s+me\s+a\s+joke|riddle|horoscope|astrology|zodiac|"
    r"algebra|calculus|quadratic|derivative|integral|trigonometry|geometry|"
    r"pythagorean|prime\s+number|factorial"
    r")\b",
    re.IGNORECASE,
)

_NON_MEDICAL_PHRASE_RE = re.compile(
    r"(?:"
    r"^\s*(?:what|whats|what's|tell\s+me|check)\s+(?:is\s+)?(?:the\s+)?(?:time|date|day|weather|temperature)\b(?:\s+(?:now|today|tomorrow|outside|here|there|in\s+[a-z\s]+))?\s*\??\s*$|"
    r"\bwrite\s+a\s+(?:[a-z]+\s+)?script\b|"
    r"\brecommend\s+(?:a|an|some)\s+(?:movie|film|show|series|book|novel|game|song|album|laptop|phone|car|restaurant)\b|"
    r"^\s*(?:what\s+is\s+|calculate\s+|solve\s+|evaluate\s+)?[-+]?\d+(?:\.\d+)?\s*(?:[+\-*/^%]|\bplus\b|\bminus\b|\btimes\b|\bdivided\s+by\b)\s*[-+]?\d+(?:\.\d+)?\s*\??\s*$"
    r")",
    re.IGNORECASE,
)

_FOLLOWUP_RE = re.compile(
    r"\b(?:"
    r"elaborate|explain\s+more|tell\s+me\s+more|more\s+details?|in\s+detail|go\s+on|"
    r"continue|why|how|when|where|which\s+one|nearest\s+one|closest\s+one|"
    r"what\s+about|what\s+else|what\s+next|anything\s+else|is\s+it\s+safe|"
    r"is\s+that\s+normal|should\s+i\s+worry|how\s+long|how\s+often|how\s+much|"
    r"can\s+i\s+take|alternatives?|substitutes?|for\s+kids|for\s+children|"
    r"during\s+pregnancy|with\s+food|before\s+food|after\s+food|"
    r"it|its|this|that|they|them|those|these|yes|no|please"
    r")\b",
    re.IGNORECASE,
)

_REFUSAL_SIGNATURE_RE = re.compile(
    r"dedicated\s+healthcare\s+assistant|outside\s+the\s+healthcare\s+domain|"
    r"only\s+(?:answer|handles?)\s+medical|cannot\s+assist\s+with\s+non-medical",
    re.IGNORECASE,
)


def _select_refusal_message(message: str) -> str:
    """Deterministically vary refusal phrasing across clean, polite templates."""
    normalized = re.sub(r"\s+", " ", (message or "").strip().lower())
    idx = zlib.crc32(normalized.encode("utf-8")) % len(_REFUSAL_TEMPLATES)
    return _REFUSAL_TEMPLATES[idx]


def _has_medical_signal(text: str) -> bool:
    """Return True if text carries clear medical, drug, symptom, or healthcare signals."""
    if not text:
        return False

    # Check tech exclusions for "tablet" before evaluating medical keywords.
    cleaned_for_tablet = _TECH_TABLET_EXCLUSION_RE.sub(" ", text)
    if cleaned_for_tablet != text:
        # Remove bare tablet/tablets so tech tablet queries don't trigger medication "tablet".
        cleaned_for_tablet = re.sub(r"\btablets?\b", " ", cleaned_for_tablet, flags=re.IGNORECASE)
    else:
        # Even without exclusion, handle bare "tablet(s)" in _MEDICAL_KEYWORDS_RE?
        # Keep explicit check here so medication queries like "Inderal 650 tablet" match.
        if re.search(r"\btablets?\b", text, re.IGNORECASE):
            return True

    if _MEDICAL_KEYWORDS_RE.search(cleaned_for_tablet):
        return True
    if _MEDICAL_SUFFIX_RE.search(cleaned_for_tablet):
        return True
    if _DOSAGE_UNIT_RE.search(text) or _DRUG_STRENGTH_CONTEXT_RE.search(text):
        return True
    if _BODY_PART_RE.search(text) and _SYMPTOM_MODIFIER_RE.search(text):
        return True
    if not _TECH_VIRUS_EXCLUSION_RE.search(text) and _BIO_VIRUS_RE.search(text):
        return True
    return False


def _has_non_medical_signal(text: str) -> bool:
    """Return True if text matches an unambiguous non-medical topic or task."""
    if not text:
        return False
    if _TECH_TABLET_EXCLUSION_RE.search(text) or _TECH_VIRUS_EXCLUSION_RE.search(text):
        return True
    if _NON_MEDICAL_PHRASE_RE.search(text):
        return True
    if _NON_MEDICAL_RE.search(text):
        return True
    return False


def _inspect_history_context(history: list[dict] | None, current_message: str) -> str:
    """Summarize prior conversation domain as 'medical', 'non_medical', or 'none'."""
    if not history:
        return "none"

    trimmed = list(history)
    cur_norm = (current_message or "").strip().lower()
    if trimmed:
        last = trimmed[-1]
        if (
            isinstance(last, dict)
            and last.get("role") == "user"
            and str(last.get("content", "")).strip().lower() == cur_norm
        ):
            trimmed = trimmed[:-1]

    if not trimmed:
        return "none"

    # Look at the most recent turns (up to 6) to determine active topic context.
    recent = trimmed[-6:]
    saw_medical = False
    saw_non_medical = False
    for turn in reversed(recent):
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role", "")).lower()
        content = str(turn.get("content", "")).strip()
        if not content:
            continue
        if role == "assistant":
            if _REFUSAL_SIGNATURE_RE.search(content):
                saw_non_medical = True
                break
            if _has_medical_signal(content):
                saw_medical = True
                break
        elif role == "user":
            if _STANDALONE_GREETING_RE.match(content):
                continue
            if _has_medical_signal(content):
                saw_medical = True
                break
            if _has_non_medical_signal(content):
                saw_non_medical = True
                break

    if saw_medical:
        return "medical"
    if saw_non_medical:
        return "non_medical"
    return "none"


def _llm_classify(message: str, llm_client: Any, model: Optional[str]) -> Optional[bool]:
    """Optional fast LLM tie-breaker for genuinely ambiguous multi-word queries.

    Returns True for medical, False for non-medical, or None if inconclusive/failed.
    """
    prompt = (
        "Classify whether the user query is related to medicine, healthcare, symptoms, "
        "medications/drugs/brand names/supplements, anatomy, mental health, nutrition, "
        "first aid, lab tests, or finding doctors/hospitals/pharmacies.\n"
        "If it might be a medication name or medical question, classify as MEDICAL.\n"
        "Reply with ONLY one word: MEDICAL or NON_MEDICAL.\n\n"
        f"Query: {message.strip()[:300]}"
    )
    messages = [{"role": "user", "content": prompt}]
    try:
        raw_text = ""
        if hasattr(llm_client, "chat") and hasattr(llm_client.chat, "completions"):
            target_model = model or "openrouter/free"
            resp = llm_client.chat.completions.create(
                model=target_model,
                messages=messages,
                max_tokens=10,
                temperature=0.0,
            )
            choices = getattr(resp, "choices", None) or []
            if choices:
                raw_text = (getattr(choices[0].message, "content", None) or "").strip()
        elif hasattr(llm_client, "complete_chat"):
            raw_text = (llm_client.complete_chat(messages) or "").strip()
        else:
            return None

        upper = raw_text.upper()
        if "NON_MEDICAL" in upper or "NON-MEDICAL" in upper:
            return False
        if "MEDICAL" in upper:
            return True
    except Exception as exc:  # noqa: BLE001 - guardrail must never crash chat
        logger.debug("Guardrail LLM tie-breaker skipped due to error: %s", exc)
    return None


class DomainGuardrail:
    """Medical domain classifier protecting Nerve from off-topic queries."""

    def __init__(self, llm_client: Any = None, model: Optional[str] = None):
        self.llm_client = llm_client
        self.model = model

    def check(
        self,
        message: str,
        history: list[dict] | None = None,
        llm_client: Any = None,
        model: str | None = None,
    ) -> dict:
        """Check whether ``message`` is within Nerve's medical/healthcare domain."""
        text = (message or "").strip()
        if not text:
            return {
                "is_medical": True,
                "reason": "empty_message",
                "refusal_message": None,
            }

        if _STANDALONE_GREETING_RE.match(text):
            return {
                "is_medical": True,
                "reason": "greeting_or_courtesy",
                "refusal_message": None,
            }

        # Strip leading greetings like "Hi, ..." so "Hi, what is the weather?" is caught.
        stripped = _GREETING_PREFIX_RE.sub("", text).strip() or text

        if _has_medical_signal(stripped) or _has_medical_signal(text):
            return {
                "is_medical": True,
                "reason": "medical_keyword_or_pattern",
                "refusal_message": None,
            }

        if _has_non_medical_signal(stripped):
            return {
                "is_medical": False,
                "reason": "non_medical_domain",
                "refusal_message": _select_refusal_message(text),
            }

        history_state = _inspect_history_context(history, text)
        word_count = len(stripped.split())
        if history_state == "medical" and (_FOLLOWUP_RE.search(stripped) or word_count <= 8):
            return {
                "is_medical": True,
                "reason": "medical_followup_context",
                "refusal_message": None,
            }

        if history_state == "non_medical" and _FOLLOWUP_RE.search(stripped) and word_count <= 8:
            return {
                "is_medical": False,
                "reason": "non_medical_followup_context",
                "refusal_message": _select_refusal_message(text),
            }

        active_client = llm_client if llm_client is not None else self.llm_client
        active_model = model if model is not None else self.model

        # Single unknown tokens (e.g., unfamiliar brand/generic drug names) always default to allow.
        if word_count <= 1:
            return {
                "is_medical": True,
                "reason": "ambiguous_single_token_allow",
                "refusal_message": None,
            }

        if active_client is not None:
            verdict = _llm_classify(stripped, active_client, active_model)
            if verdict is False:
                return {
                    "is_medical": False,
                    "reason": "llm_classified_non_medical",
                    "refusal_message": _select_refusal_message(text),
                }
            if verdict is True:
                return {
                    "is_medical": True,
                    "reason": "llm_classified_medical",
                    "refusal_message": None,
                }

        return {
            "is_medical": True,
            "reason": "ambiguous_default_allow",
            "refusal_message": None,
        }


_default_guardrail = DomainGuardrail()


def check_medical_domain(
    message: str,
    history: list[dict] | None = None,
    llm_client: Any = None,
    model: str | None = None,
) -> dict:
    """Validate whether a user message belongs to Nerve's medical/healthcare domain."""
    return _default_guardrail.check(
        message=message,
        history=history,
        llm_client=llm_client,
        model=model,
    )
