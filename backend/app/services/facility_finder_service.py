from __future__ import annotations

import base64
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx
from bs4 import BeautifulSoup


SPECIALTY_MAPPING: dict[str, dict[str, Any]] = {
    "emergency": {
        "specialist_title": "Emergency Medicine Physician",
        "keywords": [
            "chest pain", "severe trauma", "trauma", "stroke", "heart attack",
            "breathing difficulty", "breathlessness", "shortness of breath",
            "unconscious", "fainting", "severe bleeding", "bleeding", "accident",
            "emergency", "critical", "paralysis", "seizure", "choking",
            "anaphylaxis", "severe burn", "burn", "poisoning", "overdose",
            "head injury",
        ],
        "facility_types": ["Emergency Room", "24/7 Hospital", "Trauma Center"],
        "search_queries": [
            "emergency hospital",
            "24/7 emergency care hospital",
            "emergency room near me",
        ],
        "amenities": ["hospital"],
    },
    "cardiology": {
        "specialist_title": "Cardiologist",
        "keywords": [
            "heart", "cardiac", "chest pain", "blood pressure", "hypertension",
            "arrhythmia", "palpitation", "palpitations", "cardiologist",
            "cardiology", "angina", "heart failure", "ecg",
        ],
        "facility_types": ["Cardiology Hospital", "Heart Clinic", "Cardiac Center"],
        "search_queries": [
            "cardiology hospital",
            "heart specialist hospital",
            "cardiac care center",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "orthopedics": {
        "specialist_title": "Orthopedic Surgeon / Orthopedist",
        "keywords": [
            "bone", "bones", "joint", "joint pain", "joints", "fracture",
            "fractured", "broken bone", "knee", "knee pain", "hip", "hip pain",
            "spine", "spinal", "back pain", "lower back pain", "shoulder",
            "shoulder pain", "leg pain", "arm pain", "neck pain", "muscle pain",
            "muscle", "wrist", "wrist pain", "ankle", "ankle pain", "elbow",
            "elbow pain", "ligament", "tendon", "orthopedic", "orthopedics",
            "orthopaedic", "orthopaedics", "orthopedist", "ortho", "arthritis",
            "sprain", "strain", "dislocation", "sciatica", "slip disc",
        ],
        "facility_types": ["Orthopedic Hospital", "Orthopedic Clinic", "Bone & Joint Center"],
        "search_queries": [
            "orthopedic hospital",
            "bone specialist hospital",
            "joint clinic",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "neurology": {
        "specialist_title": "Neurologist",
        "keywords": [
            "brain", "neurology", "neurologist", "neurological", "headache",
            "severe headache", "migraine", "dizziness", "vertigo", "numbness",
            "tingling", "epilepsy", "stroke", "nerve", "nerve pain",
            "paralysis", "parkinson", "alzheimer", "tremor", "memory loss",
            "fainting", "seizure", "convulsion",
        ],
        "facility_types": ["Neurology Hospital", "Neuro Clinic", "Brain & Spine Center"],
        "search_queries": [
            "neurology hospital",
            "brain specialist hospital",
            "neuro clinic",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "pediatrics": {
        "specialist_title": "Pediatrician",
        "keywords": [
            "child", "baby", "infant", "newborn", "toddler", "pediatric",
            "pediatrics", "paediatric", "pediatrician", "kids", "children",
            "vaccination", "child fever", "growth",
        ],
        "facility_types": ["Pediatric Hospital", "Children's Hospital", "Child Care Clinic"],
        "search_queries": [
            "pediatric hospital",
            "children hospital",
            "child specialist hospital",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "dermatology": {
        "specialist_title": "Dermatologist",
        "keywords": [
            "skin", "rash", "rashes", "acne", "eczema", "psoriasis",
            "dermatologist", "dermatology", "hives", "itching", "allergy skin",
            "skin allergy", "hair loss", "pigmentation", "fungal infection",
        ],
        "facility_types": ["Dermatology Clinic", "Skin Care Center", "Skin Hospital"],
        "search_queries": [
            "dermatology clinic",
            "skin specialist hospital",
            "skin care center",
        ],
        "amenities": ["clinic", "hospital"],
    },
    "ophthalmology": {
        "specialist_title": "Ophthalmologist",
        "keywords": [
            "eye", "eyes", "eye pain", "vision", "blurred vision", "glasses",
            "cataract", "glaucoma", "retina", "ophthalmologist", "ophthalmology",
            "eye checkup", "red eye", "conjunctivitis",
        ],
        "facility_types": ["Eye Hospital", "Ophthalmology Clinic", "Eye Care Center"],
        "search_queries": ["eye hospital", "ophthalmology clinic", "eye care center"],
        "amenities": ["hospital", "clinic"],
    },
    "oncology": {
        "specialist_title": "Oncologist",
        "keywords": [
            "cancer", "tumor", "tumour", "oncology", "oncologist",
            "chemotherapy", "radiation", "malignant", "biopsy",
        ],
        "facility_types": ["Cancer Hospital", "Oncology Center", "Tumor Clinic"],
        "search_queries": [
            "cancer hospital",
            "oncology center",
            "tumor treatment hospital",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "gynecology": {
        "specialist_title": "Gynecologist / Obstetrician",
        "keywords": [
            "pregnancy", "pregnant", "gynecologist", "gynecology",
            "gynaecologist", "women health", "menstrual", "period pain",
            "pcos", "maternity", "obstetric", "obstetrician", "fertility",
            "ivf", "womens", "labor pain", "labour",
        ],
        "facility_types": [
            "Gynecology Hospital",
            "Maternity Hospital",
            "Women's Health Center",
        ],
        "search_queries": [
            "gynecology hospital",
            "maternity hospital",
            "women health center",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "dentistry": {
        "specialist_title": "Dentist",
        "keywords": [
            "tooth", "toothache", "dental", "teeth", "braces", "root canal",
            "dentist", "dentistry", "gum", "gums", "gum bleeding", "oral",
            "wisdom tooth", "cavity",
        ],
        "facility_types": ["Dental Hospital", "Dental Clinic", "Oral Care Center"],
        "search_queries": ["dental hospital", "dentist clinic", "oral care center"],
        "amenities": ["clinic", "dentist"],
    },
    "ent": {
        "specialist_title": "ENT Specialist (Otolaryngologist)",
        "keywords": [
            "ear", "ear pain", "earache", "nose", "throat", "sore throat",
            "ent", "otolaryngologist", "hearing", "hearing loss", "sinus",
            "sinusitis", "tonsil", "tonsillitis", "voice", "nasal", "nosebleed",
        ],
        "facility_types": ["ENT Hospital", "ENT Clinic", "Ear Nose Throat Center"],
        "search_queries": [
            "ENT hospital",
            "ear nose throat clinic",
            "ENT specialist",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "pulmonology": {
        "specialist_title": "Pulmonologist",
        "keywords": [
            "lung", "lungs", "breathing", "asthma", "respiratory", "pulmonary",
            "pulmonologist", "pulmonology", "pneumonia", "bronchitis", "copd",
            "cough", "persistent cough", "wheezing", "tuberculosis",
        ],
        "facility_types": ["Pulmonology Hospital", "Lung Clinic", "Respiratory Center"],
        "search_queries": [
            "pulmonology hospital",
            "lung specialist hospital",
            "respiratory clinic",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "gastroenterology": {
        "specialist_title": "Gastroenterologist",
        "keywords": [
            "stomach", "stomach pain", "abdominal pain", "abdomen",
            "belly pain", "digestive", "liver", "gastro", "gastroenterology",
            "gastroenterologist", "colonoscopy", "gastric", "ulcer", "ibs",
            "constipation", "vomiting", "nausea", "diarrhea", "diarrhoea",
            "acidity", "acid reflux", "heartburn", "jaundice", "food poisoning",
        ],
        "facility_types": [
            "Gastroenterology Hospital",
            "Digestive Care Center",
            "Liver Clinic",
        ],
        "search_queries": [
            "gastroenterology hospital",
            "liver specialist hospital",
            "digestive care center",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "urology": {
        "specialist_title": "Urologist",
        "keywords": [
            "kidney", "kidney pain", "kidney stone", "urinary", "uti", "urine",
            "bladder", "prostate", "urologist", "urology", "stone", "dialysis",
        ],
        "facility_types": ["Urology Hospital", "Kidney Hospital", "Urology Clinic"],
        "search_queries": [
            "urology hospital",
            "kidney specialist hospital",
            "urology clinic",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "psychiatry": {
        "specialist_title": "Psychiatrist",
        "keywords": [
            "mental health", "depression", "anxiety", "panic attack",
            "psychiatrist", "psychiatry", "psychology", "psychologist",
            "stress", "bipolar", "ocd", "insomnia", "sleep disorder",
        ],
        "facility_types": [
            "Psychiatric Hospital",
            "Mental Health Center",
            "Psychiatry Clinic",
        ],
        "search_queries": [
            "psychiatric hospital",
            "mental health center",
            "psychiatrist near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "pharmacy": {
        "specialist_title": "Pharmacist",
        "keywords": [
            "medicine", "medicines", "medication", "drug", "drugs", "pharmacy",
            "pharmacies", "medical store", "chemist", "prescription", "tablets",
        ],
        "facility_types": ["24/7 Pharmacy", "Medical Store", "Pharmacy"],
        "search_queries": [
            "24/7 pharmacy near me",
            "medical store near me",
            "pharmacy open now",
        ],
        "amenities": ["pharmacy"],
    },
    "diagnostic": {
        "specialist_title": "Pathologist / Radiologist",
        "keywords": [
            "lab test", "blood test", "x-ray", "xray", "mri", "ct scan",
            "ultrasound", "diagnostic", "pathology", "checkup", "health check",
        ],
        "facility_types": ["Diagnostic Lab", "Pathology Lab", "Imaging Center"],
        "search_queries": [
            "diagnostic lab near me",
            "pathology lab",
            "health checkup center",
        ],
        "amenities": ["clinic", "hospital"],
    },
    "general": {
        "specialist_title": "General Physician",
        "keywords": [
            "doctor", "hospital", "clinic", "general physician", "physician",
            "checkup", "consultation", "fever", "high fever", "cold", "flu",
            "infection", "viral", "weakness", "fatigue", "body pain", "nearest",
        ],
        "facility_types": [
            "Multi-Specialty Hospital",
            "General Hospital",
            "Polyclinic",
        ],
        "search_queries": [
            "hospital near me",
            "general hospital",
            "polyclinic near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
}

# Emergency helplines trigger keywords (shown for red-flag symptoms)
EMERGENCY_QUERY = [
    "chest pain", "stroke", "heart attack", "severe trauma", "trauma",
    "breathing difficulty", "breathlessness", "shortness of breath",
    "unconscious", "fainting", "severe bleeding", "accident", "seizure",
    "choking", "anaphylaxis", "severe burn", "burn", "poisoning",
    "overdose", "paralysis", "head injury",
]

GENERIC_NAVIGATION_WORDS = {
    "doctor", "hospital", "clinic", "nearest", "checkup", "consultation",
}

NARROW_SPECIALTY_EXCLUSIONS: dict[str, tuple[str, ...]] = {
    "dentistry": ("dental", "dentist", "tooth", "teeth", "orthodontic"),
    "ophthalmology": ("eye", "ophthalm", "vision", "netralaya", "retina", "lasik"),
    "gynecology": ("maternity", "fertility", "ivf", "obstetric", "gynaec", "gynec"),
    "psychiatry": ("psychiatric", "mental", "de-addiction", "rehab"),
    "dermatology": ("skin", "derma", "hair clinic", "hair transplant", "cosmetic", "aesthetics"),
    "veterinary": ("veterinary", "vet", "pet ", "animal"),
    "alternative": ("homeo", "homoeo", "ayurved", "siddha", "unani", "naturopath"),
}

MULTI_SPECIALTY_HINTS = (
    "multi", "super speciality", "super specialty", "general hospital",
    "medical college", "apollo", "fortis", "miot", "kauvery", "sims",
    "manipal", "medanta", "narayana", "max ", "aster", "kims", "global",
)

OVER_PASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

NOMINATIM_ENDPOINT = "https://nominatim.openstreetmap.org/search"
NOMINATIM_REVERSE_ENDPOINT = "https://nominatim.openstreetmap.org/reverse"
PHOTON_ENDPOINT = "https://photon.komoot.io/api/"
OSM_API_BASE = "https://api.openstreetmap.org/api/0.6"

WEB_SEARCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

NON_LOCATION_WORDS = {
    "me", "my", "here", "there", "home", "work", "bed", "school", "office",
    "hospital", "hospitals", "clinic", "clinics", "pharmacy", "pharmacies",
    "doctor", "doctors", "pain", "ache", "chest", "shoulder", "leg", "arm",
    "neck", "back", "knee", "head", "stomach", "abdomen", "belly", "throat",
    "ear", "eye", "eyes", "skin", "heart", "lung", "lungs", "morning",
    "night", "evening", "afternoon", "today", "now", "general", "emergency",
    "danger", "trouble", "the", "a", "an", "this", "that", "rest", "sleep",
    "motion", "movement", "breathing", "walking", "sitting", "standing",
    "severe", "mild", "acute", "chronic", "left", "right", "upper", "lower",
    "area", "location", "place", "body", "muscle", "joint", "bones", "fever",
    "cough", "cold", "bleeding", "fracture", "burn", "poisoning", "all",
    "some", "high", "low", "my area", "my location", "my place", "this area",
    "the area", "the hospital", "the clinic", "the chest", "the stomach",
}

HOSPITAL_GENERIC_WORDS = {
    "hospital", "hospitals", "clinic", "clinics", "medical", "centre", "center",
    "college", "institute", "foundation", "trust", "memorial", "multispeciality",
    "multispecialty", "multi", "super", "speciality", "specialty", "general",
    "private", "limited", "pvt", "ltd", "care", "health", "healthcare",
    "services", "research", "unit", "block", "dr", "and", "of", "the", "in",
    "at", "for", "india", "nursing", "home", "polyclinic", "dispensary",
}

DOCTOR_STOP_WORDS = {
    "hospital", "hospitals", "clinic", "clinics", "road", "street", "lane",
    "avenue", "near", "book", "appointment", "appointments", "online", "view",
    "check", "best", "top", "visit", "available", "years", "year", "experience",
    "consult", "consultation", "fees", "fee", "profile", "profiles", "reviews",
    "review", "address", "phone", "schedule", "timings", "timing", "opd",
    "orthopaedician", "orthopedician", "orthopedic", "orthopaedic", "orthopedist",
    "cardiologist", "cardiac", "neurologist", "neurosurgeon", "surgeon",
    "specialist", "specialists", "consultant", "senior", "director",
    "professor", "physician", "doctor", "doctors", "pediatrician",
    "dermatologist", "gastroenterologist", "pulmonologist", "urologist",
    "gynecologist", "gynaecologist", "obstetrician", "oncologist",
    "ophthalmologist", "psychiatrist", "dentist", "pathologist", "radiologist",
    "electrophysiologist", "traumatologist", "interventional", "chief", "hod",
    "head", "senior", "junior", "associate", "visiting", "resident", "fellow",
    "medical", "memorial", "healthcare", "health", "sciences", "institute",
    "department", "center", "centre", "foundation", "nursing", "mbbs", "md",
    "ms", "dm", "dnb", "mch", "frcs", "mrcp", "facc", "fscai", "mnams", "fccp",
    "fesc", "ficc", "fijr", "bds", "mds", "phd", "bams", "bhms", "bpt", "mpt",
    "srh", "kmch", "psg", "kg", "opd", "icu", "ent",
    "is", "are", "was", "at", "in", "of", "for", "with", "and", "or", "the",
    "a", "an", "to", "from", "by", "on", "who", "has", "have", "had", "here",
    "more", "about", "find", "get", "know", "coimbatore", "namakkal",
    "chennai", "bangalore", "bengaluru", "hyderabad", "mumbai", "delhi",
    "kolkata", "pune", "madurai", "trichy", "salem", "erode", "india",
    "tamil", "nadu", "karnataka",
}

DEGREE_AND_TITLE_ACRONYMS = {
    "MBBS", "MD", "MS", "DM", "DNB", "MCH", "FRCS", "MRCP", "FACC", "FSCAI",
    "MNAMS", "FCCP", "FESC", "FICC", "FIJR", "BDS", "MDS", "PHD", "BAMS",
    "BHMS", "BPT", "MPT", "HOD", "OPD", "ICU", "ENT", "SRH", "KMCH", "PSG",
}

DOCTOR_FACILITY_SUFFIX_RE = re.compile(
    r"^\s*(?:'s\s+)?(?:Hospital|Hospitals|Memorial|Clinic|Clinics|PathLabs|"
    r"Pathlabs|Labs|Lab|Diagnostics|Diagnostic|Healthcare|Foundation|"
    r"Institute|Eye|Dental|Diabetes|Pharmacy|Medicals|Centre|Center)\b",
    re.IGNORECASE,
)

DOCTOR_BLACKLIST = {
    "no", "reddy", "reddys", "lal", "lal pathlabs", "batra", "batras",
    "agarwal", "agarwals", "mehta", "mehtas", "kmh", "kamakshi", "fortis",
    "apollo", "kauvery", "miot", "sims", "manipal", "max", "medanta",
    "narayana", "stanley", "royapettah", "kilpauk", "egmore", "google",
    "practo", "lybrate", "vaidam", "hexahealth", "credihealth", "justdial",
    "medicine", "health", "care", "ramakrishna", "sri ramakrishna",
}

DOCTOR_NAME_RE = re.compile(
    r"\bDr\.?\s*(?:[A-Z]\.?\s+){0,2}[A-Z][a-zA-Z]{1,20}"
    r"(?:\s+[A-Z][a-zA-Z]{1,20}|\s+[A-Z]\.?(?![a-zA-Z])){0,3}"
)

GENERIC_HOSPITAL_PREFIX_WORDS = {
    "a", "an", "the", "any", "some", "this", "that", "nearest", "nearby",
    "closest", "best", "good", "top", "great", "emergency", "general",
    "multispeciality", "multispecialty", "multi-specialty", "multi", "super",
    "speciality", "specialty", "cardiology", "cardiac", "heart", "neurology",
    "neuro", "orthopedic", "orthopaedic", "ortho", "pediatric", "paediatric",
    "children", "childrens", "dental", "eye", "skin", "dermatology", "cancer",
    "oncology", "maternity", "gynecology", "ent", "urology", "gastro",
    "gastroenterology", "pulmonology", "psychiatric", "local", "government",
    "govt", "private", "24/7", "24x7", "your", "my", "our", "find",
}

_HOSPITAL_SUFFIX_RE = (
    r"(?:Hospitals?|Medical\s+Cent(?:re|er)|Medical\s+College(?:\s+Hospital)?|"
    r"Nursing\s+Home|Health\s*care|Clinic|Polyclinic|Institute(?:\s+of\s+Medical\s+Sciences)?)"
)


def extract_hospital_from_query(text: str) -> tuple[str, str]:
    """Extract a specific named hospital and optional city from a user query.

    Returns ``(hospital_name, location)``. Generic phrases like
    "nearest hospital" or "neurology hospital" return ``("", "")``.
    """
    if not text or not text.strip():
        return "", ""

    non_name_tokens = (
        r"(?:in|at|from|of|near|to|for|with|and|or|find|me|a|an|the|any|"
        r"doctor|doctors|specialist|specialists|available|nearest|nearby|closest)"
    )
    hosp_word = rf"(?!{non_name_tokens}\b)[A-Za-z][A-Za-z0-9.&'\-]*"
    hosp_group = rf"(\b{hosp_word}(?:\s+{hosp_word}){{0,4}}\s+{_HOSPITAL_SUFFIX_RE})"
    city_group = r"(?:\s*(?:,|\bin|\bat|\bnear)\s*([A-Za-z][A-Za-z.\-']*(?:\s+[A-Za-z][A-Za-z.\-']*){0,2}))?"

    # Prefer match introduced by "in/at/near/from/of <Hospital Name>[, <City>]"
    prep_pattern = re.compile(
        rf"\b(?:in|at|from|of|near|to)\s+{hosp_group}{city_group}",
        re.IGNORECASE,
    )
    bare_pattern = re.compile(
        rf"{hosp_group}{city_group}",
        re.IGNORECASE,
    )

    candidates = list(prep_pattern.finditer(text)) or list(bare_pattern.finditer(text))
    for match in candidates:
        raw_hosp = re.sub(r"\s+", " ", match.group(1)).strip(" .,?!;:")
        raw_city = re.sub(r"\s+", " ", (match.group(2) or "")).strip(" .,?!;:")

        words = raw_hosp.split()
        while words and words[0].lower().strip(".,") in {
            "find", "me", "doctor", "doctors", "specialist", "specialists",
            "in", "at", "from", "of", "near", "to", "for", "a", "an", "the",
            "any", "available", "neurology", "cardiology", "orthopedic",
            "orthopaedic", "dermatology", "pediatric", "gynecology", "ent",
            "urology", "gastroenterology", "oncology", "dental", "eye",
        }:
            words.pop(0)
        if len(words) < 2:
            continue

        prefix_words = [w.lower().strip(".,") for w in words[:-1]]
        if not prefix_words or all(pw in GENERIC_HOSPITAL_PREFIX_WORDS for pw in prefix_words):
            continue

        hosp_clean = " ".join(words)
        if raw_city:
            city_words = [w.lower().strip(".,") for w in raw_city.split()]
            if any(cw in NON_LOCATION_WORDS for cw in city_words):
                raw_city = ""
        return hosp_clean, raw_city

    return "", ""


def extract_location_from_query(text: str) -> str:
    """Extract a city or neighborhood name from natural language like 'in Chennai' or 'near Velachery'."""
    if not text or not text.strip():
        return ""

    hosp_name, hosp_city = extract_hospital_from_query(text)
    if hosp_city:
        return hosp_city

    cleaned_text = text
    if hosp_name:
        cleaned_text = re.sub(re.escape(hosp_name), " ", cleaned_text, flags=re.IGNORECASE)

    word_pat = (
        r"(?!(?:in|near|at|around|from|for|with|having|because|due|since|"
        r"and|or|to|where|that|which|right|now|please|pls|asap|urgently|"
        r"immediately)\b)[A-Za-z][A-Za-z.\-']*"
    )
    pattern = re.compile(
        rf"(?=\b(?:in|near|at|around|from)\s+({word_pat}(?:\s+{word_pat}){{0,3}}"
        rf"(?:\s*,\s*{word_pat}(?:\s+{word_pat}){{0,2}})?))",
        re.IGNORECASE,
    )
    stop_split = re.compile(
        r"\s+(?:pain|ache|hospital|clinic|pharmacy|doctor)\b",
        re.IGNORECASE,
    )

    candidates: list[tuple[bool, str]] = []
    for match in pattern.finditer(cleaned_text):
        raw = match.group(1).strip(" .,?!;:")
        raw = stop_split.split(raw, maxsplit=1)[0].strip(" .,?!;:")
        if not raw or len(raw) < 2:
            continue

        lower = raw.lower()
        words = [w.strip(".,") for w in lower.split()]
        if not words:
            continue
        if lower in NON_LOCATION_WORDS or words[0] in {"my", "the", "a", "an", "this", "that", "your", "our", "his", "her"}:
            continue
        if any(w in NON_LOCATION_WORDS for w in words):
            continue

        is_capitalized = any(w and w[0].isupper() for w in raw.split())
        candidates.append((is_capitalized, raw))

    if not candidates:
        return ""
    for is_cap, cand in candidates:
        if is_cap:
            return cand
    return candidates[0][1]


class FacilityFinderService:
    def __init__(self):
        self.client = httpx.Client(
            headers={
                "User-Agent": "NerveHealthcareAssistant/2.0 (healthcare navigation helper)",
                "Accept": "application/json, text/html",
                "Accept-Language": "en-US,en;q=0.5",
            },
            timeout=15,
            follow_redirects=True,
        )
        self._cache: dict[str, tuple[float, list[dict]]] = {}
        self._doctor_cache: dict[str, tuple[float, list[dict]]] = {}
        self._reverse_cache: dict[str, str] = {}
        self._cache_lock = threading.Lock()
        self._last_request_time: dict[str, float] = {}
        self._overpass_down_until: float = 0.0

    # ─── Query & specialty helpers ────────────────────────────────────────
    @staticmethod
    def extract_location_from_query(text: str) -> str:
        return extract_location_from_query(text)

    @staticmethod
    def extract_hospital_from_query(text: str) -> tuple[str, str]:
        return extract_hospital_from_query(text)

    @staticmethod
    def _keyword_matches(keyword: str, text_lower: str) -> bool:
        pattern = rf"(?<![a-z]){re.escape(keyword)}(?![a-z])"
        return bool(re.search(pattern, text_lower))

    def map_health_issue_to_specialty(self, health_issue: str) -> dict:
        issue_lower = (health_issue or "").lower()
        best_match: Optional[str] = None
        best_score = 0.0

        for specialty, config in SPECIALTY_MAPPING.items():
            matched_kws = [
                kw for kw in config["keywords"]
                if self._keyword_matches(kw, issue_lower)
            ]
            if not matched_kws:
                continue

            # Down-weight pure navigation words ("hospital", "nearest") so clinical
            # symptoms always beat generic facility words when choosing a specialty.
            clinical_score = sum(
                (1.5 if " " in kw else 1.0)
                for kw in matched_kws
                if kw not in GENERIC_NAVIGATION_WORDS
            )
            nav_score = sum(
                0.2 for kw in matched_kws if kw in GENERIC_NAVIGATION_WORDS
            )
            score = clinical_score + nav_score
            if specialty == "general" and clinical_score == 0:
                score = nav_score * 0.5

            if score > best_score:
                best_score = score
                best_match = specialty

        if not best_match:
            best_match = "general"

        cfg = SPECIALTY_MAPPING[best_match]
        specialist_title = cfg["specialist_title"]
        if best_match == "emergency" and any(
            self._keyword_matches(w, issue_lower)
            for w in ("chest pain", "chest", "heart", "heart attack", "cardiac", "angina")
        ):
            specialist_title = "Cardiologist / Emergency Medicine Physician"

        return {
            "specialty": best_match,
            "specialist_title": specialist_title,
            "facility_types": cfg["facility_types"],
            "search_queries": cfg["search_queries"],
            "amenities": cfg["amenities"],
            "keywords": cfg["keywords"],
        }

    def is_emergency(self, health_issue: str) -> bool:
        issue_lower = (health_issue or "").lower()
        return any(self._keyword_matches(kw, issue_lower) for kw in EMERGENCY_QUERY)

    def _is_pharmacy_only_query(self, health_issue: str, specialty_info: dict) -> bool:
        if specialty_info["specialty"] != "pharmacy":
            return False
        if self.is_emergency(health_issue):
            return False
        issue_lower = (health_issue or "").lower()
        hospital_intent_words = (
            "hospital", "clinic", "doctor", "specialist", "emergency",
            "urgent", "er", "opd",
        )
        if any(self._keyword_matches(w, issue_lower) for w in hospital_intent_words):
            return False
        for spec, cfg in SPECIALTY_MAPPING.items():
            if spec in ("pharmacy", "general"):
                continue
            if any(self._keyword_matches(kw, issue_lower) for kw in cfg["keywords"]):
                return False
        return True

    # ─── Geocoding (Nominatim, free OSM) ──────────────────────────────────
    def geocode_location(self, location: str) -> Optional[tuple[float, float]]:
        if not location:
            return None
        try:
            resp = self.client.get(
                NOMINATIM_ENDPOINT,
                params={"q": location, "format": "json", "limit": 1},
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            if data and "lat" in data[0]:
                return float(data[0]["lat"]), float(data[0]["lon"])
        except Exception:
            pass
        return None

    @staticmethod
    def _clean_city_name(city: str) -> str:
        if not city:
            return ""
        cleaned = re.sub(
            r"\s+(?:District|Metropolitan\s+Area|Urban|Division)$",
            "",
            city.strip(),
            flags=re.IGNORECASE,
        )
        return cleaned.strip(" ,")

    def _reverse_geocode_city(self, lat: float, lng: float) -> str:
        cache_key = f"{round(lat, 2)},{round(lng, 2)}"
        with self._cache_lock:
            if cache_key in self._reverse_cache:
                return self._reverse_cache[cache_key]
        city = ""
        try:
            resp = self.client.get(
                NOMINATIM_REVERSE_ENDPOINT,
                params={"lat": lat, "lon": lng, "format": "json", "zoom": 10},
                timeout=6,
            )
            if resp.status_code == 200:
                addr = resp.json().get("address", {})
                raw_city = (
                    addr.get("city")
                    or addr.get("town")
                    or addr.get("state_district")
                    or addr.get("county")
                    or ""
                )
                city = self._clean_city_name(raw_city)
        except Exception:
            pass
        with self._cache_lock:
            self._reverse_cache[cache_key] = city
        return city

    # ─── Real facility search via Overpass + Photon/Nominatim fallback ────
    def _overpass_query(
        self, lat: float, lng: float, amenities: list[str], radius: int = 20000
    ) -> list[dict]:
        cache_key = f"{round(lat, 3)},{round(lng, 3)}|{radius}|{','.join(sorted(amenities))}"
        now = time.time()
        with self._cache_lock:
            if cache_key in self._cache:
                cached_at, cached = self._cache[cache_key]
                if now - cached_at < 900:
                    return [dict(item) for item in cached]
            overpass_down = now < self._overpass_down_until

        result: list[dict] = []
        if not overpass_down:
            amenity_filter = "".join(
                f'  nwr["amenity"="{a}"](around:{radius},{lat},{lng});\n'
                for a in amenities
            )
            query = f"""
[out:json][timeout:8];
(
{amenity_filter}
);
out center tags 50;
"""
            with self._cache_lock:
                last = self._last_request_time.get("overpass", 0)
                wait = max(0.0, last + 1.2 - now)
            if wait > 0:
                time.sleep(wait)

            any_success = False
            for idx, endpoint in enumerate(OVER_PASS_ENDPOINTS):
                try:
                    resp = self.client.post(endpoint, content=query.encode(), timeout=8)
                    with self._cache_lock:
                        self._last_request_time["overpass"] = time.time()
                    content_type = resp.headers.get("content-type", "").lower()
                    if resp.status_code == 200 and "html" not in content_type:
                        data = resp.json()
                        if "elements" in data:
                            any_success = True
                            result = self._normalize_overpass_elements(
                                data.get("elements", []), lat, lng
                            )
                            if result:
                                break
                except Exception:
                    pass
                if idx < len(OVER_PASS_ENDPOINTS) - 1:
                    time.sleep(0.5)

            if not any_success and not result:
                with self._cache_lock:
                    self._overpass_down_until = time.time() + 60.0

        if not result:
            result = self._photon_nominatim_fallback(lat, lng, amenities, radius)

        with self._cache_lock:
            self._cache[cache_key] = (time.time(), result)
        return [dict(item) for item in result]

    def _normalize_overpass_elements(
        self, elements: list[dict], lat: float, lng: float
    ) -> list[dict]:
        facilities = []
        for el in elements:
            tags = el.get("tags", {})
            name = tags.get("name", "").strip()
            if not name:
                continue
            amenity = tags.get("amenity", "")
            if amenity in ("community_centre", "place_of_worship"):
                continue
            if el.get("type") == "node":
                el_lat = el.get("lat")
                el_lng = el.get("lon")
            else:
                center = el.get("center", {})
                el_lat = center.get("lat")
                el_lng = center.get("lon")
            if el_lat is None or el_lng is None:
                continue
            address_parts = [
                tags.get("addr:housenumber", ""),
                tags.get("addr:street", ""),
                tags.get("addr:suburb", ""),
                tags.get("addr:city", ""),
                tags.get("addr:postcode", ""),
            ]
            address = ", ".join(p for p in address_parts if p)
            phone = tags.get("phone") or tags.get("contact:phone") or ""
            facilities.append({
                "name": name,
                "latitude": float(el_lat),
                "longitude": float(el_lng),
                "address": address,
                "city": tags.get("addr:city", ""),
                "phone": phone,
                "opening_hours": tags.get("opening_hours", ""),
                "emergency": tags.get("emergency", "") == "yes",
                "amenity": amenity,
                "healthcare_speciality": tags.get("healthcare:speciality", ""),
                "osm_type": el.get("type", ""),
                "osm_id": el.get("id"),
                "distance_km": self._haversine_km(
                    lat, lng, float(el_lat), float(el_lng)
                ),
            })
        return facilities

    def _photon_nominatim_fallback(
        self, lat: float, lng: float, amenities: list[str], radius: int
    ) -> list[dict]:
        """Fallback OSM search using Photon + Nominatim when Overpass mirrors are overloaded."""
        max_km = radius / 1000.0
        tasks: list[tuple[str, str, str]] = []
        for amenity in amenities:
            if amenity == "hospital":
                tasks.extend([
                    ("photon", "hospital", "amenity:hospital"),
                    ("photon", "general", "amenity:hospital"),
                    ("photon", "medical", "amenity:hospital"),
                    ("nominatim", "hospital", "hospital"),
                ])
            elif amenity == "clinic":
                tasks.extend([
                    ("photon", "clinic", "amenity:clinic"),
                    ("photon", "medical", "amenity:clinic"),
                ])
            elif amenity == "pharmacy":
                tasks.extend([
                    ("photon", "pharmacy", "amenity:pharmacy"),
                    ("photon", "medical", "amenity:pharmacy"),
                    ("nominatim", "pharmacy", "pharmacy"),
                ])
            elif amenity == "dentist":
                tasks.append(("photon", "dental", "amenity:dentist"))

        def run_query(task: tuple[str, str, str]) -> list[dict]:
            source, query_term, tag = task
            found: list[dict] = []
            try:
                if source == "photon":
                    resp = self.client.get(
                        PHOTON_ENDPOINT,
                        params={
                            "q": query_term,
                            "osm_tag": tag,
                            "lat": lat,
                            "lon": lng,
                            "limit": 20,
                        },
                        timeout=8,
                    )
                    if resp.status_code != 200:
                        return found
                    amenity_val = tag.split(":", 1)[1]
                    for feat in resp.json().get("features", []):
                        props = feat.get("properties", {})
                        coords = feat.get("geometry", {}).get("coordinates", [])
                        name = (props.get("name") or "").strip()
                        if not name or len(coords) < 2:
                            continue
                        el_lng, el_lat = float(coords[0]), float(coords[1])
                        dist = self._haversine_km(lat, lng, el_lat, el_lng)
                        if dist > max_km:
                            continue
                        addr_parts = [
                            props.get("housenumber", ""),
                            props.get("street", ""),
                            props.get("district", "") or props.get("locality", ""),
                            props.get("city", ""),
                            props.get("postcode", ""),
                        ]
                        osm_type = {"N": "node", "W": "way", "R": "relation"}.get(
                            props.get("osm_type", ""), ""
                        )
                        found.append({
                            "name": name,
                            "latitude": el_lat,
                            "longitude": el_lng,
                            "address": ", ".join(p for p in addr_parts if p),
                            "city": self._clean_city_name(
                                props.get("city", "") or props.get("county", "")
                            ),
                            "phone": "",
                            "opening_hours": "",
                            "emergency": False,
                            "amenity": props.get("osm_value") or amenity_val,
                            "healthcare_speciality": "",
                            "osm_type": osm_type,
                            "osm_id": props.get("osm_id"),
                            "distance_km": dist,
                        })
                else:
                    delta = min(0.25, max(0.08, max_km / 111.0))
                    viewbox = f"{lng - delta},{lat + delta},{lng + delta},{lat - delta}"
                    resp = self.client.get(
                        NOMINATIM_ENDPOINT,
                        params={
                            "q": query_term,
                            "format": "jsonv2",
                            "viewbox": viewbox,
                            "bounded": 1,
                            "limit": 15,
                            "extratags": 1,
                            "addressdetails": 1,
                        },
                        timeout=8,
                    )
                    if resp.status_code != 200:
                        return found
                    for item in resp.json():
                        name = (item.get("name") or "").strip()
                        if not name:
                            continue
                        el_lat = float(item["lat"])
                        el_lng = float(item["lon"])
                        dist = self._haversine_km(lat, lng, el_lat, el_lng)
                        if dist > max_km:
                            continue
                        ext = item.get("extratags") or {}
                        addr = item.get("address") or {}
                        addr_parts = [
                            addr.get("house_number", ""),
                            addr.get("road", ""),
                            addr.get("suburb", "") or addr.get("neighbourhood", ""),
                            addr.get("city", "") or addr.get("town", ""),
                            addr.get("postcode", ""),
                        ]
                        found.append({
                            "name": name,
                            "latitude": el_lat,
                            "longitude": el_lng,
                            "address": ", ".join(p for p in addr_parts if p),
                            "city": addr.get("city", "") or addr.get("town", ""),
                            "phone": ext.get("phone") or ext.get("contact:phone") or "",
                            "opening_hours": ext.get("opening_hours", ""),
                            "emergency": ext.get("emergency", "") == "yes",
                            "amenity": item.get("type") or tag,
                            "healthcare_speciality": ext.get("healthcare:speciality", ""),
                            "osm_type": item.get("osm_type", ""),
                            "osm_id": item.get("osm_id"),
                            "distance_km": dist,
                        })
            except Exception:
                pass
            return found

        all_items: list[dict] = []
        with ThreadPoolExecutor(max_workers=min(6, max(1, len(tasks)))) as pool:
            for batch in pool.map(run_query, tasks):
                all_items.extend(batch)

        deduped: list[dict] = []
        seen_keys: set[tuple[str, float, float]] = set()
        for item in sorted(all_items, key=lambda x: x["distance_km"]):
            norm_name = re.sub(r"[^a-z0-9]", "", item["name"].lower())
            key = (norm_name, round(item["latitude"], 3), round(item["longitude"], 3))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            deduped.append(item)
        return deduped

    def _enrich_osm_tags(self, facility: dict) -> dict:
        """Fetch OSM element tags when Photon returned a facility without phone/hours/emergency."""
        if facility.get("phone") and facility.get("opening_hours"):
            return facility
        osm_type = facility.get("osm_type")
        osm_id = facility.get("osm_id")
        if osm_type not in ("node", "way", "relation") or not osm_id:
            return facility
        try:
            resp = self.client.get(
                f"{OSM_API_BASE}/{osm_type}/{osm_id}.json",
                timeout=4,
            )
            if resp.status_code != 200:
                return facility
            elements = resp.json().get("elements", [])
            if not elements:
                return facility
            tags = elements[0].get("tags", {})
            if not facility.get("phone"):
                facility["phone"] = tags.get("phone") or tags.get("contact:phone") or ""
            if not facility.get("opening_hours"):
                facility["opening_hours"] = tags.get("opening_hours", "")
            if not facility.get("emergency") and tags.get("emergency") == "yes":
                facility["emergency"] = True
            if not facility.get("healthcare_speciality"):
                facility["healthcare_speciality"] = tags.get("healthcare:speciality", "")
            if not facility.get("address"):
                addr_parts = [
                    tags.get("addr:housenumber", ""),
                    tags.get("addr:street", ""),
                    tags.get("addr:suburb", ""),
                    tags.get("addr:city", ""),
                    tags.get("addr:postcode", ""),
                ]
                facility["address"] = ", ".join(p for p in addr_parts if p)
            if not facility.get("city") and tags.get("addr:city"):
                facility["city"] = tags.get("addr:city", "")
        except Exception:
            pass
        return facility

    @staticmethod
    def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        r = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlng = math.radians(lng2 - lng1)
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(math.radians(lat1))
            * math.cos(math.radians(lat2))
            * math.sin(dlng / 2) ** 2
        )
        return round(r * 2 * math.asin(math.sqrt(a)), 1)

    def _specialty_score(self, name: str, specialty_config: dict) -> int:
        name_lower = name.lower()
        return sum(1 for kw in specialty_config["keywords"] if kw in name_lower)

    def _hospital_rank_key(
        self,
        facility: dict,
        specialty_info: dict,
        is_emergency_query: bool,
    ) -> tuple[float, float]:
        target_spec = specialty_info["specialty"]
        text = (
            f"{facility.get('name', '')} "
            f"{facility.get('healthcare_speciality', '')}"
        ).lower()

        mismatch = False
        for narrow_spec, markers in NARROW_SPECIALTY_EXCLUSIONS.items():
            if narrow_spec == target_spec:
                continue
            if narrow_spec == "dermatology" and target_spec == "dermatology":
                continue
            if any(m in text for m in markers):
                mismatch = True
                break

        spec_hits = sum(
            1
            for kw in specialty_info["keywords"]
            if kw not in GENERIC_NAVIGATION_WORDS and self._keyword_matches(kw, text)
        )
        if not spec_hits and target_spec in text:
            spec_hits = 1

        is_hospital = facility.get("amenity") == "hospital"
        has_emergency = bool(facility.get("emergency"))
        is_multi = any(hint in text for hint in MULTI_SPECIALTY_HINTS)

        facility["score"] = spec_hits
        effective_dist = facility["distance_km"]
        if mismatch:
            effective_dist += 25.0
        else:
            if spec_hits > 0:
                effective_dist -= 3.5
            if is_multi:
                effective_dist -= 1.0
            if is_hospital:
                effective_dist -= 2.0
            if has_emergency and (is_emergency_query or target_spec == "emergency"):
                effective_dist -= 2.5

        return (round(effective_dist, 2), facility["distance_km"])

    # ─── Google Maps URL helpers (external fallback, no SDK) ──────────────
    def generate_maps_search_url(
        self,
        query: str,
        location: str,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> str:
        if latitude is not None and longitude is not None:
            encoded = quote_plus(query)
            return f"https://www.google.com/maps/search/{encoded}/@{latitude},{longitude},13z"
        search_term = f"{query} {location}".strip()
        encoded = quote_plus(search_term)
        return f"https://www.google.com/maps/search/?api=1&query={encoded}"

    def generate_maps_directions_url(
        self,
        destination: str,
        location: str,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> str:
        dest_term = f"{destination} {location}".strip()
        encoded = quote_plus(dest_term)
        if latitude is not None and longitude is not None:
            origin = f"{latitude},{longitude}"
            return f"https://www.google.com/maps/dir/?api=1&origin={origin}&destination={encoded}"
        return f"https://www.google.com/maps/dir/?api=1&destination={encoded}"

    # ─── Rating enrichment (best-effort, short timeout) ───────────────────
    def _enrich_rating(self, facility: dict) -> dict:
        """Try to fetch a Google rating for a facility. Never blocks the main flow for long."""
        try:
            name = facility.get("name", "")
            query = f"{name} {facility.get('category', 'hospital')}"
            url = f"https://www.google.com/search?q={quote_plus(query)}&hl=en"
            resp = self.client.get(url, timeout=6)
            if resp.status_code != 200:
                return facility
            soup = BeautifulSoup(resp.text, "html.parser")
            page_text = soup.get_text(" ", strip=True)
            rating_match = re.search(
                r"(\d+\.\d+)\s*\(([\d,]+)\s*reviews?\)", page_text
            )
            if rating_match:
                facility["rating"] = float(rating_match.group(1))
                facility["review_count"] = int(rating_match.group(2).replace(",", ""))
        except Exception:
            pass
        return facility

    # ─── Real doctor lookup at found hospitals (Bing + Yahoo fallback) ────
    @staticmethod
    def _clean_hospital_name_for_search(name: str) -> str:
        cleaned = re.sub(r"\([^)]*\)", " ", name)
        cleaned = re.sub(
            r"\b(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Limited|Ltd\.?)\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        return re.sub(r"\s+", " ", cleaned).strip(" ,.-")

    @staticmethod
    def _simplify_specialist_for_search(specialist_title: str) -> str:
        primary = specialist_title.split("/")[0].split("(")[0].strip()
        if primary.lower() == "emergency medicine physician":
            return "Emergency"
        if primary.lower() == "orthopedic surgeon":
            return "Orthopedic"
        return primary or "Doctor"

    @staticmethod
    def _distinctive_hospital_tokens(hospital_name: str, city_hint: str = "") -> list[str]:
        city_tokens = {
            t for t in re.findall(r"[a-z0-9]+", city_hint.lower()) if len(t) > 1
        }
        raw_tokens = re.findall(r"[a-z0-9]+", hospital_name.lower())
        tokens: list[str] = []
        single_letter_run: list[str] = []

        for tok in raw_tokens:
            if len(tok) == 1 and tok.isalpha():
                single_letter_run.append(tok)
                continue
            if single_letter_run:
                if len(single_letter_run) >= 2:
                    tokens.append("".join(single_letter_run))
                single_letter_run = []
            if tok in HOSPITAL_GENERIC_WORDS or tok in city_tokens:
                continue
            if tok.isdigit():
                continue
            tokens.append(tok)

        if len(single_letter_run) >= 2:
            tokens.append("".join(single_letter_run))
        if len(tokens) == 1:
            # If the only non-generic token is a single area/name word (e.g.
            # "Vadapalani Multispeciality Hospital"), keep distinguishing words
            # like "multispeciality" so unrelated hospitals in that area don't match.
            for extra in ("multispeciality", "multispecialty", "government", "govt", "general"):
                if extra in raw_tokens and extra not in tokens:
                    tokens.append(extra)
                    break
        return tokens

    @staticmethod
    def _result_matches_hospital(
        text_lower: str,
        url_lower: str,
        distinctive_tokens: list[str],
    ) -> bool:
        if not distinctive_tokens:
            return False
        # Strip doctor slug from URLs so a doctor's own surname (e.g. /dr-prakash-selvam)
        # cannot masquerade as the hospital name (e.g. "S.K. Selvam Hospital").
        clean_url = re.sub(r"/dr-[a-z0-9-]+", "/", url_lower)
        # Skip general encyclopedia/religious biographies that lack any healthcare signal
        if any(dom in clean_url for dom in ("britannica.com", "wikipedia.org", "ramakrishna.org", "belurmath.org")):
            if not any(hw in text_lower for hw in ("hospital", "clinic", "medical center", "medical centre")):
                return False
        combined = f"{text_lower} {clean_url}"
        matched = 0
        for tok in distinctive_tokens:
            variants = [tok]
            if tok == "government":
                variants.append("govt")
            elif tok == "multispeciality":
                variants.append("multispecialty")
            if any(
                re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", combined)
                for v in variants
            ):
                matched += 1
            elif len(tok) >= 3 and re.search(
                rf"(?<![a-z0-9]){re.escape(' '.join(tok))}(?![a-z0-9])", combined
            ):
                matched += 1

        if len(distinctive_tokens) == 1:
            return matched == 1
        if len(distinctive_tokens) == 2:
            return matched == 2
        return matched >= max(2, math.ceil(len(distinctive_tokens) * 0.6))

    @staticmethod
    def _decode_search_url(href: str) -> str:
        if not href:
            return ""
        if "bing.com/ck/a" in href:
            try:
                qs = parse_qs(urlparse(href).query)
                u_val = qs.get("u", [""])[0]
                if u_val.startswith("a1"):
                    b64 = u_val[2:]
                    b64 += "=" * (-len(b64) % 4)
                    decoded = base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
                    if decoded.startswith("http"):
                        return decoded
            except Exception:
                pass
        if "/RU=" in href:
            m = re.search(r"/RU=([^/]+)/", href)
            if m:
                return unquote(m.group(1))
        return href

    @classmethod
    def _extract_doctor_names(
        cls,
        text: str,
        hospital_tokens: list[str],
    ) -> list[str]:
        if not text:
            return []

        # Fix spacing artifacts ("Dr . Name" -> "Dr. Name", "Dr.K. ARUNADEVI" -> "Dr. K. ARUNADEVI")
        normalized = re.sub(r"\b(Dr)\s*\.\s*", r"\1. ", text)
        normalized = re.sub(r"\bDr\.([A-Za-z])", r"Dr. \1", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()

        hospital_token_set = set(hospital_tokens)
        found: list[str] = []
        seen: set[str] = set()

        for match in DOCTOR_NAME_RE.finditer(normalized):
            if DOCTOR_FACILITY_SUFFIX_RE.match(normalized[match.end():]):
                continue
            raw_name = match.group(0).strip(" .,;:-")
            body = re.sub(r"^Dr\.?\s+", "", raw_name)
            parts = body.split()

            cleaned_parts: list[str] = []
            for part in parts:
                part_clean = part.strip(".,;:-")
                part_lower = part_clean.lower()
                part_upper = part_clean.upper()
                if not part_clean:
                    continue
                if part_lower in DOCTOR_STOP_WORDS or part_upper in DEGREE_AND_TITLE_ACRONYMS:
                    break
                # Title-case ALL-CAPS surname/given-name words (e.g. ASOKAN -> Asokan)
                # while keeping single-letter initials like "K." intact.
                if len(part_clean) >= 2 and part_clean.isupper():
                    cleaned_parts.append(part_clean.title())
                else:
                    cleaned_parts.append(part.rstrip(",;:"))

            if not cleaned_parts:
                continue

            # Reject if there is no real surname/given name of >= 3 letters
            alpha_words = [
                p.strip(".") for p in cleaned_parts if len(p.strip(".")) >= 2 and p.strip(".").isalpha()
            ]
            if not any(len(w) >= 3 for w in alpha_words):
                continue

            candidate_body = " ".join(cleaned_parts).strip()
            candidate_lower = candidate_body.lower().replace(".", "").strip()
            if not candidate_lower or candidate_lower in DOCTOR_BLACKLIST:
                continue

            # Reject brand/hospital names turned into fake "Dr. <Hospital>" entries
            word_lowers = [p.strip(".").lower() for p in cleaned_parts if len(p.strip(".")) >= 3]
            if word_lowers and all(
                w in hospital_token_set or w in DOCTOR_BLACKLIST for w in word_lowers
            ):
                continue

            formatted = f"Dr. {candidate_body}"
            dedup_key = re.sub(r"[^a-z]", "", formatted.lower())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            found.append(formatted)

        return found

    @staticmethod
    def _is_directory_domain(url_lower: str) -> bool:
        return any(
            dom in url_lower
            for dom in (
                "hexahealth.com", "practo.com", "lybrate.com", "credihealth.com",
                "vaidam.com", "justdial.com", "sehat.com", "bdir.in", "timesmed.com",
                "medindia.net", "skedoc.com",
            )
        )

    def _crawl_url_for_doctors(
        self,
        url: str,
        hospital_tokens: list[str],
        specialist_title: str,
        specialty_name: str,
        max_doctors: int = 8,
    ) -> list[dict]:
        """Fetch an official hospital/department or directory page and extract verified doctors."""
        if not url or not url.startswith("http"):
            return []
        try:
            resp = self.client.get(url, headers=WEB_SEARCH_HEADERS, timeout=6)
            if resp.status_code != 200 or "html" not in resp.headers.get("content-type", "").lower():
                return []
        except Exception:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        raw_page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        page_title = raw_page_title.lower()
        if not self._result_matches_hospital(page_title, url.lower(), hospital_tokens):
            body_head = soup.get_text(" ", strip=True)[:1500].lower()
            if not self._result_matches_hospital(body_head, url.lower(), hospital_tokens):
                return []

        is_directory = self._is_directory_domain(url.lower())
        spec_stem = (specialty_name or specialist_title.split("/")[0]).lower()[:5]
        url_has_specialty = bool(
            spec_stem and (spec_stem in url.lower() or spec_stem in page_title)
        )
        official_name = ""
        if not is_directory and raw_page_title:
            for seg in re.split(r"\s*[|\-–—:]\s*", raw_page_title):
                seg_clean = seg.strip()
                if self._result_matches_hospital(seg_clean.lower(), "", hospital_tokens) and re.search(
                    _HOSPITAL_SUFFIX_RE, seg_clean, re.IGNORECASE
                ):
                    official_name = seg_clean
                    break

        doctors: list[dict] = []
        seen_names: set[str] = set()

        def _collect_from_tags(tags, require_specialty_context: bool = False):
            spec_words = {
                w for w in re.findall(r"[a-z]{4,}", f"{specialty_name} {specialist_title}".lower())
                if w not in {"physician", "surgeon", "specialist", "doctor"}
            }
            for tag in tags:
                txt = tag.get_text(" ", strip=True)
                if not txt or len(txt) > 220 or "dr" not in txt.lower():
                    continue
                if require_specialty_context and spec_words:
                    card_node = tag.parent.parent if (tag.parent and tag.parent.parent) else tag.parent
                    context_txt = (card_node.get_text(" ", strip=True) if card_node else txt).lower()
                    if not any(sw in context_txt or sw[:5] in context_txt for sw in spec_words):
                        continue
                for doc_name in self._extract_doctor_names(txt, hospital_tokens):
                    dedup_key = re.sub(r"[^a-z]", "", doc_name.lower())
                    if dedup_key in seen_names:
                        continue
                    seen_names.add(dedup_key)
                    doc_entry: dict = {
                        "name": doc_name,
                        "specialty": specialist_title,
                        "source_url": url,
                    }
                    if official_name:
                        doc_entry["_official_hospital_name"] = official_name
                    doctors.append(doc_entry)
                    if len(doctors) >= max_doctors:
                        return

        # Require specialty context on tags whenever the page itself is not specialty-scoped
        need_ctx = is_directory or not url_has_specialty
        _collect_from_tags(
            soup.find_all(["h1", "h2", "h3", "h4", "strong"]),
            require_specialty_context=not url_has_specialty,
        )
        if len(doctors) < max_doctors:
            _collect_from_tags(
                soup.find_all("a"),
                require_specialty_context=need_ctx,
            )
        if not is_directory and len(doctors) < 3:
            _collect_from_tags(soup.find_all(["li", "p"]), require_specialty_context=True)

        return doctors

    def _parse_search_results_for_doctors(
        self,
        items: list[tuple[str, str, str]],
        hospital_tokens: list[str],
        specialist_title: str,
        max_doctors: int = 3,
    ) -> list[dict]:
        doctors: list[dict] = []
        seen_names: set[str] = set()

        for title, snippet, url in items:
            combined_text = f"{title} {snippet}".strip()
            if not self._result_matches_hospital(
                combined_text.lower(), url.lower(), hospital_tokens
            ):
                continue
            for doc_name in self._extract_doctor_names(combined_text, hospital_tokens):
                dedup_key = re.sub(r"[^a-z]", "", doc_name.lower())
                if dedup_key in seen_names:
                    continue
                seen_names.add(dedup_key)
                doctors.append({
                    "name": doc_name,
                    "specialty": specialist_title,
                    "source_url": url or None,
                })
                if len(doctors) >= max_doctors:
                    return doctors
        return doctors

    def _search_yahoo_items(self, query: str) -> list[tuple[str, str, str]]:
        items: list[tuple[str, str, str]] = []
        for host in ("in.search.yahoo.com", "sg.search.yahoo.com", "search.yahoo.com"):
            try:
                resp = self.client.get(
                    f"https://{host}/search?p={quote_plus(query)}",
                    headers=WEB_SEARCH_HEADERS,
                    timeout=7,
                )
                if resp.status_code != 200:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for algo in soup.select("div.algo")[:8]:
                    h3 = algo.select_one("h3")
                    link = algo.select_one("h3 a") or algo.select_one("a")
                    p = algo.select_one(".compText p") or algo.select_one("p")
                    title = h3.get_text(" ", strip=True) if h3 else ""
                    snippet = p.get_text(" ", strip=True) if p else ""
                    href = self._decode_search_url(link.get("href", "") if link else "")
                    if title or snippet:
                        items.append((title, snippet, href))
                if items:
                    break
            except Exception:
                continue
        return items

    def _hexahealth_doctors_fallback(
        self,
        hospital_tokens: list[str],
        specialist_title: str,
        city_hint: str,
        specialty_name: str,
        max_doctors: int = 8,
    ) -> list[dict]:
        """Fallback hospital-doctor directory lookup via HexaHealth (datacenter-friendly)."""
        if not city_hint or not hospital_tokens:
            return []
        city_slug = re.sub(r"[^a-z0-9]+", "-", city_hint.lower()).strip("-")
        if not city_slug:
            return []

        try:
            idx_resp = self.client.get(
                f"https://www.hexahealth.com/{city_slug}/hospitals",
                headers=WEB_SEARCH_HEADERS,
                timeout=8,
            )
            if idx_resp.status_code != 200:
                return []
        except Exception:
            return []

        idx_soup = BeautifulSoup(idx_resp.text, "html.parser")
        matched_hosp_url = ""
        for a in idx_soup.find_all("a", href=True):
            href = a.get("href", "")
            if "/hospital/" not in href:
                continue
            full_href = href if href.startswith("http") else f"https://www.hexahealth.com{href}"
            anchor_txt = a.get_text(" ", strip=True).lower()
            if self._result_matches_hospital(anchor_txt, full_href.lower(), hospital_tokens):
                matched_hosp_url = full_href.rstrip("/")
                break

        if not matched_hosp_url:
            return []

        spec_lower = (specialty_name or specialist_title).lower()
        spec_stems = [
            w[:5] for w in re.findall(r"[a-z]{4,}", f"{spec_lower} {specialist_title.lower()}")
            if w not in {"physician", "surgeon", "specialist", "doctor"}
        ]
        if not spec_stems:
            spec_stems = [spec_lower[:5]]

        slug_candidates = [
            re.sub(r"[^a-z0-9]+", "-", specialist_title.split("/")[0].strip().lower()).strip("-"),
            spec_lower.rstrip("y") + "ist" if spec_lower.endswith("y") else spec_lower,
        ]
        pages_to_try = [f"{matched_hosp_url}/doctors-list/{sc}" for sc in dict.fromkeys(slug_candidates) if sc]
        pages_to_try.append(f"{matched_hosp_url}/doctors-list")

        doctors: list[dict] = []
        seen_names: set[str] = set()
        for page_url in pages_to_try:
            try:
                r = self.client.get(page_url, headers=WEB_SEARCH_HEADERS, timeout=8)
                if r.status_code != 200:
                    continue
            except Exception:
                continue

            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href", "").lower()
                if "/doctor/" not in href:
                    continue
                if not any(stem in href for stem in spec_stems):
                    continue
                raw_txt = a.get_text(" ", strip=True).rstrip(":")
                if not raw_txt:
                    continue
                for doc_name in self._extract_doctor_names(raw_txt, hospital_tokens):
                    dedup_key = re.sub(r"[^a-z]", "", doc_name.lower())
                    if dedup_key in seen_names:
                        continue
                    seen_names.add(dedup_key)
                    doctors.append({
                        "name": doc_name,
                        "specialty": specialist_title,
                        "source_url": page_url,
                    })
                    if len(doctors) >= max_doctors:
                        return doctors
            if doctors:
                return doctors

        return doctors

    def _search_bing_items(self, query: str) -> list[tuple[str, str, str]]:
        items: list[tuple[str, str, str]] = []
        try:
            resp = self.client.get(
                f"https://www.bing.com/search?q={quote_plus(query)}",
                headers=WEB_SEARCH_HEADERS,
                timeout=6,
            )
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for algo in soup.select("li.b_algo")[:8]:
                    h2 = algo.select_one("h2")
                    link = algo.select_one("h2 a") or algo.select_one("a")
                    p = algo.select_one(".b_caption p") or algo.select_one("p")
                    title = h2.get_text(" ", strip=True) if h2 else ""
                    snippet = p.get_text(" ", strip=True) if p else ""
                    href = self._decode_search_url(link.get("href", "") if link else "")
                    if title or snippet:
                        items.append((title, snippet, href))
        except Exception:
            pass
        return items

    def _lookup_doctors_for_hospital(
        self,
        hospital_name: str,
        specialist_title: str,
        city_hint: str = "",
        specialty_name: str = "",
        max_doctors: int = 3,
        allow_page_crawl: bool = False,
    ) -> list[dict]:
        clean_hosp = self._clean_hospital_name_for_search(hospital_name)
        hospital_tokens = self._distinctive_hospital_tokens(clean_hosp, city_hint)
        if not hospital_tokens:
            return []

        cache_key = (
            f"{clean_hosp.lower()}|{specialist_title.lower()}|{city_hint.lower()}|"
            f"{max_doctors}|{int(allow_page_crawl)}"
        )
        now = time.time()
        with self._cache_lock:
            if cache_key in self._doctor_cache:
                cached_at, cached_docs = self._doctor_cache[cache_key]
                if now - cached_at < 3600:
                    return [dict(d) for d in cached_docs]

        search_spec = self._simplify_specialist_for_search(specialist_title)
        doctors: list[dict] = []
        matched_urls: list[str] = []

        yahoo_terms = " ".join(
            part for part in (clean_hosp, city_hint, specialty_name or search_spec, "doctors") if part
        )
        city_part = f" {city_hint}" if city_hint else ""
        bing_query = f'"{clean_hosp}" "{search_spec}" doctor "Dr."{city_part}'

        if allow_page_crawl:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_yahoo = pool.submit(self._search_yahoo_items, yahoo_terms)
                f_bing = pool.submit(self._search_bing_items, bing_query)
                all_items = f_yahoo.result() + f_bing.result()
        else:
            all_items = self._search_bing_items(bing_query)
            snippet_docs = self._parse_search_results_for_doctors(
                all_items, hospital_tokens, specialist_title, max_doctors=max_doctors
            )
            if not snippet_docs:
                yahoo_items = self._search_yahoo_items(
                    " ".join(part for part in (clean_hosp, city_hint, search_spec, "Dr.") if part)
                )
                all_items.extend(yahoo_items)

        # Rank matching URLs so official hospital department pages precede directories
        spec_stem = (specialty_name or search_spec).lower()[:5]
        candidate_urls: list[tuple[int, str]] = []
        seen_urls: set[str] = set()
        for title, snippet, url in all_items:
            if not url or url in seen_urls:
                continue
            combined = f"{title} {snippet}".lower()
            if not self._result_matches_hospital(combined, url.lower(), hospital_tokens):
                continue
            seen_urls.add(url)
            is_dir = self._is_directory_domain(url.lower())
            has_spec = bool(spec_stem and (spec_stem in url.lower() or spec_stem in title.lower()))
            priority = (0 if not is_dir else 2) + (0 if has_spec else 1)
            candidate_urls.append((priority, url))
        candidate_urls.sort(key=lambda x: x[0])
        matched_urls = [u for _, u in candidate_urls[:2]]

        if allow_page_crawl and matched_urls:
            # Crawl the top-ranked URL first; if it is an official specialty page
            # that already returns doctors, do not dilute with generic directory pages.
            for u in matched_urls:
                crawled = self._crawl_url_for_doctors(
                    u,
                    hospital_tokens,
                    specialist_title,
                    specialty_name or search_spec,
                    max_doctors=max_doctors,
                )
                seen_doc_keys = {re.sub(r"[^a-z]", "", d["name"].lower()) for d in doctors}
                for doc in crawled:
                    k = re.sub(r"[^a-z]", "", doc["name"].lower())
                    if k not in seen_doc_keys:
                        seen_doc_keys.add(k)
                        doctors.append(doc)
                        if len(doctors) >= max_doctors:
                            break
                if doctors and not self._is_directory_domain(u.lower()) and (
                    spec_stem and spec_stem in u.lower()
                ):
                    break
                if len(doctors) >= max_doctors:
                    break

        if len(doctors) < max_doctors:
            snippet_docs = self._parse_search_results_for_doctors(
                all_items, hospital_tokens, specialist_title, max_doctors=max_doctors
            )
            seen_doc_keys = {re.sub(r"[^a-z]", "", d["name"].lower()) for d in doctors}
            for doc in snippet_docs:
                k = re.sub(r"[^a-z]", "", doc["name"].lower())
                if k not in seen_doc_keys:
                    seen_doc_keys.add(k)
                    doctors.append(doc)
                    if len(doctors) >= max_doctors:
                        break

        if not doctors and city_hint:
            doctors = self._hexahealth_doctors_fallback(
                hospital_tokens=hospital_tokens,
                specialist_title=specialist_title,
                city_hint=city_hint,
                specialty_name=specialty_name or search_spec,
                max_doctors=max_doctors,
            )

        with self._cache_lock:
            self._doctor_cache[cache_key] = (time.time(), doctors)
        return [dict(d) for d in doctors]

    def _resolve_named_hospital(
        self,
        hospital_name: str,
        location: str = "",
        user_lat: float | None = None,
        user_lng: float | None = None,
    ) -> Optional[dict]:
        """Resolve a specific named hospital via Nominatim (OSM)."""
        q = f"{hospital_name}, {location}".strip(" ,") if location else hospital_name
        hosp_tokens = self._distinctive_hospital_tokens(hospital_name, location)
        try:
            resp = self.client.get(
                NOMINATIM_ENDPOINT,
                params={
                    "q": q,
                    "format": "jsonv2",
                    "extratags": 1,
                    "addressdetails": 1,
                    "limit": 5,
                },
                timeout=8,
            )
            if resp.status_code != 200:
                return None
            items = resp.json()
        except Exception:
            return None

        if not isinstance(items, list) or not items:
            return None

        best_item = None
        for item in items:
            name = (item.get("name") or item.get("display_name") or "").strip()
            category = (item.get("category") or "").lower()
            item_type = (item.get("type") or "").lower()
            if hosp_tokens and not self._result_matches_hospital(name.lower(), "", hosp_tokens):
                continue
            if category == "amenity" and item_type in ("hospital", "clinic", "doctors"):
                best_item = item
                break
            if best_item is None:
                best_item = item

        if best_item is None:
            best_item = items[0]

        lat = float(best_item["lat"])
        lng = float(best_item["lon"])
        addr_obj = best_item.get("address", {})
        extra = best_item.get("extratags", {}) or {}
        resolved_name = (best_item.get("name") or hospital_name).strip()
        city = self._clean_city_name(
            addr_obj.get("city")
            or addr_obj.get("town")
            or addr_obj.get("state_district")
            or location
        )
        distance_km = (
            self._haversine_km(float(user_lat), float(user_lng), lat, lng)
            if user_lat is not None and user_lng is not None
            else None
        )
        return {
            "name": resolved_name,
            "latitude": lat,
            "longitude": lng,
            "address": best_item.get("display_name", ""),
            "city": city,
            "phone": extra.get("phone") or extra.get("contact:phone") or "",
            "opening_hours": extra.get("opening_hours", ""),
            "emergency": extra.get("emergency", "") == "yes",
            "amenity": best_item.get("type") or "hospital",
            "osm_type": best_item.get("osm_type", ""),
            "osm_id": best_item.get("osm_id"),
            "distance_km": distance_km,
        }

    def _find_specific_hospital_doctors(
        self,
        health_issue: str,
        hospital_name: str,
        location: str = "",
        user_lat: float | None = None,
        user_lng: float | None = None,
        include_ratings: bool = False,
    ) -> dict:
        """Find verified specialty doctors at a specific named hospital."""
        specialty_info = self.map_health_issue_to_specialty(health_issue)
        specialist_title = specialty_info["specialist_title"]
        specialty_name = specialty_info["specialty"]

        hospital = self._resolve_named_hospital(hospital_name, location, user_lat, user_lng)
        if hospital is not None:
            hospital = self._enrich_osm_tags(hospital)
            city_hint = hospital.get("city") or self._clean_city_name(location)
            lat, lng = hospital["latitude"], hospital["longitude"]
            resolved_loc = True
        else:
            coords = self.geocode_location(location) if location else None
            lat = coords[0] if coords else None
            lng = coords[1] if coords else None
            city_hint = self._clean_city_name(location)
            resolved_loc = coords is not None
            hospital = {
                "name": hospital_name,
                "latitude": lat,
                "longitude": lng,
                "address": location or "",
                "city": city_hint,
                "phone": "",
                "opening_hours": "",
                "emergency": False,
                "amenity": "hospital",
                "distance_km": None,
            }

        doctors = self._lookup_doctors_for_hospital(
            hospital_name=hospital["name"],
            specialist_title=specialist_title,
            city_hint=city_hint,
            specialty_name=specialty_name,
            max_doctors=10,
            allow_page_crawl=True,
        )
        # If OSM short name (e.g. "Ramakrishna Hospital") differed from user input or returned few docs,
        # retry with user's exact phrasing if different
        if not doctors and hospital["name"].lower() != hospital_name.lower():
            doctors = self._lookup_doctors_for_hospital(
                hospital_name=hospital_name,
                specialist_title=specialist_title,
                city_hint=city_hint,
                specialty_name=specialty_name,
                max_doctors=10,
                allow_page_crawl=True,
            )

        spec_label = specialty_name.title()
        for doc in doctors:
            official = doc.pop("_official_hospital_name", "")
            if official and hospital["name"].lower() in official.lower() and len(official) <= 65:
                hospital["name"] = official
        hospital["category"] = "hospital"
        hospital["specialty"] = specialty_name
        hospital["facility_type"] = f"{spec_label} Department"
        hospital["recommended_specialist"] = specialist_title
        hospital["doctors"] = doctors
        hospital["source"] = "openstreetmap" if resolved_loc else "web_search"
        hospital["maps_url"] = (
            self.generate_maps_directions_url(hospital["name"], city_hint or location, user_lat, user_lng)
            if (user_lat is not None and user_lng is not None)
            else self.generate_maps_search_url(hospital["name"], city_hint or location, lat, lng)
        )

        facilities = [hospital]
        if include_ratings:
            facilities = [self._enrich_rating(hospital)]

        return {
            "specialty": specialty_name,
            "specialist_title": specialist_title,
            "recommended_specialist": specialist_title,
            "specific_hospital": hospital["name"],
            "facility_types": [f"{spec_label} Department"],
            "search_url": self.generate_maps_search_url(
                f"{hospital['name']} {city_hint}".strip(), city_hint or location, lat, lng
            ),
            "facilities": facilities,
            "latitude": lat,
            "longitude": lng,
            "resolved_location": resolved_loc,
        }

    # ─── Main search ──────────────────────────────────────────────────────
    def find_facilities(
        self,
        health_issue: str,
        location: str = "",
        latitude: float | None = None,
        longitude: float | None = None,
        include_ratings: bool = False,
        include_pharmacies: bool = True,
        hospital_name: str = "",
    ) -> dict:
        detected_hosp, detected_city = self.extract_hospital_from_query(health_issue)
        target_hospital = (hospital_name or "").strip() or detected_hosp

        if not location or location.strip().lower() in ("nearby", "near me", "around me", "closest"):
            extracted = detected_city or self.extract_location_from_query(health_issue)
            if extracted:
                location = extracted

        if target_hospital:
            return self._find_specific_hospital_doctors(
                health_issue=health_issue,
                hospital_name=target_hospital,
                location=location,
                user_lat=latitude,
                user_lng=longitude,
                include_ratings=include_ratings,
            )

        specialty_info = self.map_health_issue_to_specialty(health_issue)
        has_explicit_location = bool(
            location and location.strip().lower() not in ("nearby", "near me", "around me", "closest")
        )
        coords = None
        if has_explicit_location:
            coords = self.geocode_location(location)
        if coords is None and latitude is not None and longitude is not None:
            coords = (float(latitude), float(longitude))

        if coords is None:
            return self._build_curated_facilities(
                health_issue,
                location,
                latitude,
                longitude,
                include_pharmacies=include_pharmacies,
            )

        lat, lng = coords
        is_emerg = self.is_emergency(health_issue)
        pharmacy_only = self._is_pharmacy_only_query(health_issue, specialty_info)
        radius = 25000 if is_emerg else 20000

        top_hospitals: list[dict] = []
        top_pharmacies: list[dict] = []

        if pharmacy_only:
            raw_pharmacies = self._overpass_query(lat, lng, ["pharmacy"], radius=12000)
            top_pharmacies = self._select_top_pharmacies(raw_pharmacies, limit=5)
        else:
            hosp_amenities = list(
                dict.fromkeys(["hospital", "clinic"] + specialty_info["amenities"])
            )
            hosp_amenities = [a for a in hosp_amenities if a != "pharmacy"]
            raw_hospitals = self._overpass_query(lat, lng, hosp_amenities, radius=radius)
            if raw_hospitals:
                raw_hospitals.sort(
                    key=lambda f: self._hospital_rank_key(f, specialty_info, is_emerg)
                )
                top_hospitals = raw_hospitals[:3]

            if include_pharmacies:
                raw_pharmacies = self._overpass_query(lat, lng, ["pharmacy"], radius=10000)
                top_pharmacies = self._select_top_pharmacies(raw_pharmacies, limit=3)

        selected = top_hospitals + top_pharmacies
        if not selected:
            return self._build_curated_facilities(
                health_issue,
                location,
                lat,
                lng,
                include_pharmacies=include_pharmacies,
            )

        # Enrich missing OSM phone / hours / emergency tags on the selected top items
        with ThreadPoolExecutor(max_workers=min(6, len(selected))) as pool:
            selected = list(pool.map(self._enrich_osm_tags, selected))

        top_hospitals = selected[: len(top_hospitals)]
        top_pharmacies = selected[len(top_hospitals) :]

        city_hint = (
            self._clean_city_name(location)
            if location and location.strip().lower() not in ("nearby", "near me")
            else ""
        )
        if not city_hint:
            for item in top_hospitals:
                if item.get("city"):
                    city_hint = self._clean_city_name(item["city"])
                    break
        if not city_hint and top_hospitals:
            city_hint = self._reverse_geocode_city(lat, lng)

        # Parallel doctor lookup for the top hospitals/clinics (NEVER for pharmacies)
        if top_hospitals:
            specialist_title = specialty_info["specialist_title"]
            with ThreadPoolExecutor(max_workers=len(top_hospitals)) as pool:
                doctor_lists = list(
                    pool.map(
                        lambda h: self._lookup_doctors_for_hospital(
                            h["name"], specialist_title, city_hint
                        ),
                        top_hospitals,
                    )
                )
            for h, docs in zip(top_hospitals, doctor_lists):
                for doc in docs:
                    doc.pop("_official_hospital_name", None)
                amenity = h.get("amenity") or "hospital"
                category = "clinic" if amenity in ("clinic", "dentist") else "hospital"
                spec_label = specialty_info["specialty"].title()
                if h.get("emergency"):
                    ftype = f"24/7 Emergency / {spec_label} Hospital"
                elif category == "clinic":
                    ftype = f"{spec_label} Clinic"
                else:
                    ftype = f"{spec_label} Hospital"
                h["category"] = category
                h["specialty"] = specialty_info["specialty"]
                h["facility_type"] = ftype
                h["recommended_specialist"] = specialist_title
                h["doctors"] = docs
                h["source"] = "openstreetmap"
                h["maps_url"] = self.generate_maps_directions_url(
                    h["name"], city_hint or location, lat, lng
                )

        for p in top_pharmacies:
            oh = p.get("opening_hours", "")
            p["category"] = "pharmacy"
            p["specialty"] = "pharmacy"
            p["facility_type"] = "24/7 Pharmacy" if "24/7" in oh else "Pharmacy"
            p["recommended_specialist"] = None
            p["doctors"] = None
            p["source"] = "openstreetmap"
            p["maps_url"] = self.generate_maps_directions_url(
                p["name"], city_hint or location, lat, lng
            )

        combined = top_hospitals + top_pharmacies

        if include_ratings and combined:
            with ThreadPoolExecutor(max_workers=min(6, len(combined))) as pool:
                combined = list(pool.map(self._enrich_rating, combined))

        return {
            "specialty": specialty_info["specialty"],
            "specialist_title": specialty_info["specialist_title"],
            "recommended_specialist": specialty_info["specialist_title"],
            "facility_types": specialty_info["facility_types"],
            "search_url": self.generate_maps_search_url(
                specialty_info["search_queries"][0], location, lat, lng
            ),
            "facilities": combined,
            "latitude": lat,
            "longitude": lng,
            "resolved_location": True,
        }

    @staticmethod
    def _select_top_pharmacies(raw_pharmacies: list[dict], limit: int = 3) -> list[dict]:
        if not raw_pharmacies:
            return []
        raw_pharmacies.sort(
            key=lambda p: (
                0 if ("24/7" in p.get("opening_hours", "") and p["distance_km"] <= 5.0) else 1,
                p["distance_km"],
            )
        )
        return raw_pharmacies[:limit]

    def _build_curated_facilities(
        self,
        health_issue: str,
        location: str,
        latitude: float | None = None,
        longitude: float | None = None,
        include_pharmacies: bool = True,
    ) -> dict:
        specialty_info = self.map_health_issue_to_specialty(health_issue)
        primary_query = specialty_info["search_queries"][0]
        search_url = self.generate_maps_search_url(
            primary_query, location, latitude, longitude
        )
        loc_suffix = f" in {location}" if location and location.lower() not in ("nearby", "near me") else " near you"
        pharmacy_only = self._is_pharmacy_only_query(health_issue, specialty_info)

        facilities: list[dict] = []
        if not pharmacy_only:
            for ft in specialty_info["facility_types"][:2]:
                maps_search = self.generate_maps_search_url(
                    ft, location, latitude, longitude
                )
                facilities.append({
                    "name": f"Search: {ft}{loc_suffix}",
                    "rating": None,
                    "review_count": None,
                    "address": "",
                    "maps_url": maps_search,
                    "source": "curated_search",
                    "facility_type": ft,
                    "category": "clinic" if "clinic" in ft.lower() else "hospital",
                    "specialty": specialty_info["specialty"],
                    "recommended_specialist": specialty_info["specialist_title"],
                    "doctors": [],
                    "phone": None,
                    "opening_hours": None,
                    "emergency": None,
                    "distance_km": None,
                })

        if include_pharmacies or pharmacy_only:
            for pharm_type in ("24/7 Pharmacy", "Nearest Pharmacy"):
                maps_search = self.generate_maps_search_url(
                    pharm_type, location, latitude, longitude
                )
                facilities.append({
                    "name": f"Search: {pharm_type}{loc_suffix}",
                    "rating": None,
                    "review_count": None,
                    "address": "",
                    "maps_url": maps_search,
                    "source": "curated_search",
                    "facility_type": pharm_type,
                    "category": "pharmacy",
                    "specialty": "pharmacy",
                    "recommended_specialist": None,
                    "doctors": None,
                    "phone": None,
                    "opening_hours": "24/7" if "24/7" in pharm_type else None,
                    "emergency": None,
                    "distance_km": None,
                })

        return {
            "specialty": specialty_info["specialty"],
            "specialist_title": specialty_info["specialist_title"],
            "recommended_specialist": specialty_info["specialist_title"],
            "facility_types": specialty_info["facility_types"],
            "search_url": search_url,
            "facilities": facilities,
            "latitude": latitude,
            "longitude": longitude,
            "resolved_location": False,
        }

    # ─── Markdown formatter ───────────────────────────────────────────────
    def format_facilities_as_markdown(self, result: dict) -> str:
        specialty_raw = result.get("specialty", "general")
        specialty = specialty_raw.title()
        specialist_title = result.get("specialist_title") or result.get(
            "recommended_specialist"
        ) or SPECIALTY_MAPPING.get(specialty_raw, {}).get(
            "specialist_title", "General Physician"
        )
        facilities = result.get("facilities", [])
        search_url = result.get("search_url", "")

        hospitals = [
            f for f in facilities if f.get("category") != "pharmacy"
        ]
        pharmacies = [
            f for f in facilities if f.get("category") == "pharmacy"
        ]

        lines: list[str] = []
        specific_hospital = result.get("specific_hospital")
        if specific_hospital and hospitals:
            lines.extend([
                f"**{specialty} Doctors at {specific_hospital}**",
                "",
            ])
            for i, f in enumerate(hospitals, 1):
                lines.extend(self._format_facility_entry(i, f, specialist_title))
        elif hospitals:
            lines.extend([
                f"**Recommended Specialist to Ask For:** {specialist_title} ({specialty})",
                "",
                "**Nearest Hospitals & Doctors**",
                "",
            ])
            for i, f in enumerate(hospitals, 1):
                lines.extend(self._format_facility_entry(i, f, specialist_title))

        if pharmacies:
            lines.extend([
                "**Nearest Pharmacies**",
                "",
            ])
            for i, f in enumerate(pharmacies, 1):
                lines.extend(self._format_facility_entry(i, f, None))

        if search_url:
            lines.append(
                f"[Search all {specialty} facilities on Google Maps]({search_url})"
            )
            lines.append("")

        lines.append(
            "**Emergency Helpline Notice:** If you are experiencing a life-threatening emergency, "
            "please call **112 / 108 / 911** immediately or visit the nearest Emergency Room."
        )
        return "\n".join(lines)

    @staticmethod
    def _format_facility_entry(
        index: int, facility: dict, default_specialist: Optional[str]
    ) -> list[str]:
        name = facility.get("name", "Healthcare Facility")
        category = facility.get("category")
        ftype = facility.get("facility_type")
        rating = facility.get("rating")
        reviews = facility.get("review_count")
        address = facility.get("address", "")
        distance = facility.get("distance_km")
        phone = facility.get("phone")
        opening_hours = facility.get("opening_hours")
        emergency = facility.get("emergency")
        doctors = facility.get("doctors") or []
        rec_spec = facility.get("recommended_specialist") or default_specialist
        maps_url = facility.get("maps_url", "")

        header = f"**{index}. {name}**"
        if ftype:
            header += f" — *{ftype}*"
        lines = [header]

        if rating:
            stars = "★" * int(rating) + "☆" * (5 - int(rating))
            review_str = f" ({reviews} reviews)" if reviews else ""
            lines.append(f"   - **Google Rating:** {stars} {rating}{review_str}")
        if distance is not None:
            lines.append(f"   - **Distance:** ~{distance} km away")
        if address:
            lines.append(f"   - **Address:** {address}")
        if phone:
            lines.append(f"   - **Phone:** {phone}")
        if opening_hours:
            lines.append(f"   - **Hours:** {opening_hours}")
        if emergency:
            lines.append("   - **Emergency Care:** 24/7 Emergency tagged")

        if category != "pharmacy":
            if doctors:
                doc_strs = [
                    f"[{d['name']}]({d['source_url']})" if d.get("source_url") else d["name"]
                    for d in doctors
                ]
                lines.append(
                    f"   - **Doctors to Ask For ({rec_spec}):** {', '.join(doc_strs)}"
                )
            elif rec_spec:
                lines.append(
                    f"   - **Specialist Department to Request:** Ask for a **{rec_spec}** at reception"
                )

        if maps_url:
            lines.append(f"   - [Open in Google Maps]({maps_url})")
        lines.append("")
        return lines

    def close(self):
        self.client.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
