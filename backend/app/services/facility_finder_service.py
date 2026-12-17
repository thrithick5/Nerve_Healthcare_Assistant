from __future__ import annotations

import base64
import html
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse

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
            "bladder", "prostate", "urologist", "urology", "stone",
        ],
        "facility_types": ["Urology Hospital", "Kidney Hospital", "Urology Clinic"],
        "search_queries": [
            "urology hospital",
            "kidney specialist hospital",
            "urology clinic",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "nephrology": {
        "specialist_title": "Nephrologist",
        "keywords": [
            "nephrology", "nephrologist", "renal", "kidney failure",
            "chronic kidney", "ckd", "dialysis", "nephrotic",
            "glomerulonephritis",
        ],
        "facility_types": ["Nephrology Hospital", "Dialysis Center", "Kidney Care Center"],
        "search_queries": [
            "nephrology hospital",
            "nephrologist near me",
            "kidney dialysis hospital",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "radiology": {
        "specialist_title": "Radiologist",
        "keywords": [
            "radiology", "radiologist", "radiological", "imaging",
            "interventional radiology", "ct scan", "mri", "ultrasound",
            "sonography", "mammogram", "mammography", "dexa", "x-ray",
            "xray", "pet scan",
        ],
        "facility_types": ["Radiology Department", "Imaging Center", "Diagnostic Center"],
        "search_queries": [
            "radiology hospital",
            "radiology imaging center",
            "radiologist near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "endocrinology": {
        "specialist_title": "Endocrinologist",
        "keywords": [
            "endocrinology", "endocrinologist", "endocrine", "thyroid",
            "hypothyroid", "hyperthyroid", "hormone", "hormonal", "pituitary",
            "adrenal", "goiter", "goitre", "parathyroid", "osteoporosis",
        ],
        "facility_types": ["Endocrinology Hospital", "Hormone & Thyroid Clinic", "Specialty Hospital"],
        "search_queries": [
            "endocrinology hospital",
            "thyroid specialist",
            "endocrinologist near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "diabetology": {
        "specialist_title": "Diabetologist",
        "keywords": [
            "diabetology", "diabetologist", "diabetes", "diabetic",
            "blood sugar", "high sugar", "insulin", "hba1c", "glucose",
        ],
        "facility_types": ["Diabetes Care Center", "Diabetology Clinic", "Multi-Specialty Hospital"],
        "search_queries": [
            "diabetology hospital",
            "diabetes specialist hospital",
            "diabetologist near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "neurosurgery": {
        "specialist_title": "Neurosurgeon",
        "keywords": [
            "neurosurgery", "neurosurgeon", "neuro surgery", "brain surgery",
            "spine surgery", "spinal surgery", "craniotomy", "brain tumor",
            "brain tumour", "aneurysm", "hydrocephalus", "neurotrauma",
        ],
        "facility_types": ["Neurosurgery Hospital", "Brain & Spine Center", "Neurosciences Center"],
        "search_queries": [
            "neurosurgery hospital",
            "neurosurgeon near me",
            "brain and spine surgery center",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "plastic_surgery": {
        "specialist_title": "Plastic & Reconstructive Surgeon",
        "keywords": [
            "plastic surgery", "plastic surgeon", "plastic",
            "reconstructive surgery", "reconstructive", "microsurgery",
            "hand surgery", "cosmetic surgery", "burn reconstruction",
            "cleft lip", "cleft palate", "skin graft", "rhinoplasty",
        ],
        "facility_types": ["Plastic & Reconstructive Surgery Center", "Multi-Specialty Hospital", "Surgical Center"],
        "search_queries": [
            "plastic surgery hospital",
            "reconstructive surgeon",
            "plastic surgeon near me",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "vascular_surgery": {
        "specialist_title": "Vascular Surgeon",
        "keywords": [
            "vascular surgery", "vascular surgeon", "vascular",
            "varicose veins", "varicose", "dvt", "deep vein thrombosis",
            "peripheral artery", "claudication",
        ],
        "facility_types": ["Vascular Surgery Center", "Multi-Specialty Hospital", "Vascular Clinic"],
        "search_queries": [
            "vascular surgery hospital",
            "vascular surgeon near me",
            "varicose veins specialist",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "rheumatology": {
        "specialist_title": "Rheumatologist",
        "keywords": [
            "rheumatology", "rheumatologist", "rheumatoid",
            "rheumatoid arthritis", "lupus", "sle", "autoimmune", "gout",
            "ankylosing spondylitis", "fibromyalgia", "vasculitis",
        ],
        "facility_types": ["Rheumatology Clinic", "Autoimmune & Arthritis Center", "Multi-Specialty Hospital"],
        "search_queries": [
            "rheumatology hospital",
            "rheumatologist near me",
            "arthritis specialist",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "hematology": {
        "specialist_title": "Hematologist",
        "keywords": [
            "hematology", "haematology", "hematologist", "haematologist",
            "anemia", "anaemia", "leukemia", "leukaemia", "lymphoma",
            "thalassemia", "thalassaemia", "hemophilia", "haemophilia",
            "platelet", "blood disorder", "myeloma", "sickle cell",
        ],
        "facility_types": ["Hematology Department", "Blood Disorder Center", "Multi-Specialty Hospital"],
        "search_queries": [
            "hematology hospital",
            "hematologist near me",
            "blood disorder specialist",
        ],
        "amenities": ["hospital", "clinic"],
    },
    "anesthesiology": {
        "specialist_title": "Anesthesiologist",
        "keywords": [
            "anesthesiology", "anaesthesiology", "anesthesiologist",
            "anaesthesiologist", "anesthesia", "anaesthesia",
            "pain management", "pain clinic", "epidural", "nerve block",
        ],
        "facility_types": ["Anesthesiology Department", "Pain Management Clinic", "Multi-Specialty Hospital"],
        "search_queries": [
            "anesthesiology hospital",
            "pain management specialist",
            "anesthesiologist near me",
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
        "specialist_title": "Pathologist / Diagnostic Specialist",
        "keywords": [
            "lab test", "blood test", "diagnostic", "diagnostics",
            "pathology", "pathologist", "checkup", "health check",
            "health checkup",
        ],
        "facility_types": ["Diagnostic Lab", "Pathology Lab", "Health Checkup Center"],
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
    "night", "evening", "afternoon", "today", "now", "please", "pls",
    "urgently", "asap", "immediately", "general", "emergency",
    "danger", "trouble", "the", "a", "an", "this", "that", "rest", "sleep",
    "motion", "movement", "breathing", "walking", "sitting", "standing",
    "severe", "mild", "acute", "chronic", "left", "right", "upper", "lower",
    "area", "location", "place", "body", "muscle", "joint", "bones", "fever",
    "cough", "cold", "bleeding", "fracture", "burn", "poisoning", "all",
    "some", "high", "low", "my area", "my location", "my place", "this area",
    "the area", "the hospital", "the clinic", "the chest", "the stomach",
}

AGGREGATOR_AND_SOCIAL_DOMAINS = (
    "hexahealth.", "practo.", "justdial.", "lybrate.", "credihealth.",
    "vaidam.", "wikipedia.", "britannica.", "google.", "facebook.",
    "instagram.", "youtube.", "linkedin.", "twitter.", "x.com",
    "yelp.", "webmd.", "healthgrades.", "medindia.", "sehat.",
    "bdir.", "timesmed.", "skedoc.", "clinicspots.", "medifee.",
    "mouthshut.", "ambitionbox.", "glassdoor.", "sulekha.", "indiamart.",
    "crunchbase.", "zaubacorp.",
)

CHIEF_QUERY_RE = re.compile(
    r"\b(?:"
    r"chief|hod|h\.o\.d\.?|director|chairman|chairperson|"
    r"lead\s+(?:doctor|specialist|surgeon|physician|consultant)|"
    r"senior\s*most|most\s+senior|"
    r"head\s+(?:of(?:\s+the)?\s+\w+|doctor|doctors|specialist|specialists|"
    r"surgeon|surgeons|physician|physicians|consultant|consultants|"
    r"[a-z]+(?:ologist|logist|iatrist|ician|ist|surgeon))"
    r")\b",
    re.IGNORECASE,
)

DEGREE_TOKEN_RE = re.compile(
    r"\b(?:"
    r"M\.?B\.?B\.?S\.?|M\.?D\.?|M\.?S\.?|D\.?M\.?|D\.?N\.?B\.?|M\.?Ch\.?|"
    r"F\.?R\.?C\.?S\.?|M\.?R\.?C\.?P\.?|F\.?R\.?C\.?R\.?|D\.?M\.?R\.?D\.?|"
    r"F\.?C\.?C\.?P\.?|F\.?A\.?C\.?C\.?|F\.?S\.?C\.?A\.?I\.?|M\.?N\.?A\.?M\.?S\.?|"
    r"F\.?E\.?S\.?C\.?|F\.?I\.?C\.?C\.?|F\.?I\.?J\.?R\.?|F\.?A\.?C\.?P\.?|"
    r"F\.?A\.?M\.?S\.?|Ph\.?D\.?|B\.?D\.?S\.?|M\.?D\.?S\.?|D\.?A\.?|"
    r"D\.?C\.?H\.?|D\.?G\.?O\.?|D\.?L\.?O\.?|D\.?O\.?|D\.?P\.?M\.?|"
    r"D\.?T\.?C\.?D\.?|D\.?D\.?V\.?L\.?|D\.?Ortho|F\.?I\.?C\.?S\.?|"
    r"F\.?I\.?A\.?G\.?E\.?S\.?|F\.?M\.?A\.?S\.?|F\.?I\.?M\.?S\.?A\.?|"
    r"F\.?E\.?B\.?S\.?|M\.?R\.?C\.?O\.?G\.?|F\.?R\.?C\.?O\.?G\.?|"
    r"B\.?A\.?M\.?S\.?|B\.?H\.?M\.?S\.?|B\.?P\.?T\.?|M\.?P\.?T\.?"
    r")\b",
    re.IGNORECASE,
)

ROLE_PHRASE_RE = re.compile(
    r"\b(?:"
    r"HOD|H\.O\.D\.?|Chief|Head(?:\s+of(?:\s+the)?\s+(?:Department|Dept\.?|Unit|Division))?|"
    r"Chairman|Chairperson|Director|Dean|Professor|Prof\.?|"
    r"Senior\s+Consultant|Principal\s+Consultant|Associate\s+Consultant|"
    r"Junior\s+Consultant|Visiting\s+Consultant|Consultant|"
    r"Senior\s+Registrar|Registrar|Senior\s+Resident|Resident|Fellow|Medical\s+Officer"
    r")\b",
    re.IGNORECASE,
)

CARD_CTA_NOISE_RE = re.compile(
    r"^(?:consult\s+now|view\s+profile|book\s+(?:an?\s+)?appointment|get\s+appointment|"
    r"make\s+an?\s+appointment|appointment|know\s+more|read\s+more|view\s+more|"
    r"call\s+now|book\s+now|more\s+info|details|schedule)$",
    re.IGNORECASE,
)

_SPECIALTY_STEM_OVERRIDES: dict[str, tuple[str, ...]] = {
    "orthopedics": ("orthop", "orthopaed", "ortho"),
    "anesthesiology": ("anesthes", "anaesthes", "anesthe", "anaesthe"),
    "gynecology": ("gynec", "gynaec", "obstet", "matern"),
    "pediatrics": ("pediat", "paediat"),
    "hematology": ("hemat", "haemat"),
    "radiology": ("radiol",),
    "neurology": ("neurol",),
    "neurosurgery": ("neurosurg", "neuro-surg", "neuro_surg"),
    "plastic_surgery": ("plastic",),
    "vascular_surgery": ("vascular",),
    "diabetology": ("diabet",),
    "endocrinology": ("endocrin", "diabet"),
    "oncology": ("oncol", "cancer"),
    "ophthalmology": ("ophthalm", "eye"),
    "dentistry": ("dent",),
    "ent": ("ent", "otolaryng", "ear-nose-throat"),
    "diagnostic": ("pathol", "diagnost"),
    "general": ("general-medicine", "general_medicine", "internal-medicine"),
}

_DYNAMIC_DEPT_STOP_WORDS = {
    "find", "me", "my", "need", "want", "looking", "for", "a", "an", "the",
    "any", "some", "best", "top", "good", "great", "famous", "experienced",
    "available", "nearest", "nearby", "closest", "chief", "hod", "head",
    "lead", "senior", "most", "junior", "female", "male", "lady", "who",
    "is", "are", "which", "please", "pls", "show", "give", "get",
    "recommend", "suggest", "general", "family", "regular", "normal",
    "local", "hospital", "clinic", "medical", "emergency", "urgent",
    "in", "at", "of", "on", "to", "from", "with", "and", "or",
}


def is_chief_query(text: str) -> bool:
    """Return True when the user asks for a Chief, HOD, Head, Director, or Chairman doctor."""
    return bool(text and CHIEF_QUERY_RE.search(text))


def _role_seniority_rank(role: Optional[str]) -> int:
    """Lower rank means higher clinical seniority (Chairman/HOD/Chief/Head first)."""
    if not role:
        return 70
    r = role.lower()
    if re.search(r"\b(?:chairman|chairperson)\b", r):
        return 0
    if re.search(r"\b(?:hod|h\.o\.d\.?|chief|head\s+of|head\b(?!\s*(?:ache|injury|pain)))\b", r):
        return 10
    if re.search(r"\bdirector\b", r):
        return 20
    if re.search(r"\b(?:prof(?:essor)?)\b", r) and "assistant" not in r and "associate" not in r:
        return 25
    if re.search(r"\b(?:senior\s+consultant|principal\s+consultant|sr\.?\s+consultant)\b", r):
        return 30
    if re.search(r"\b(?:associate\s+consultant|junior\s+consultant|visiting\s+consultant)\b", r):
        return 45
    if re.search(r"\b(?:associate\s+professor|assistant\s+professor)\b", r):
        return 45
    if re.search(
        r"\b(?:consultant|specialist|neurologist|cardiologist|"
        r"radiologist|surgeon|physician)\b",
        r,
    ):
        return 35
    if re.search(r"\b(?:senior\s+registrar|senior\s+resident|sr\.?\s+registrar|sr\.?\s+resident)\b", r):
        return 55
    if re.search(r"\b(?:registrar|resident|medical\s+officer)\b", r):
        return 58
    if re.search(r"\bfellow\b", r):
        return 60
    return 65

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
        r"(?:in|at|from|of|near|to|for|with|and|or|find|me|need|want|looking|"
        r"a|an|the|any|best|top|good|chief|hod|head|lead|doctor|doctors|"
        r"specialist|specialists|surgeon|surgeons|physician|physicians|"
        r"consultant|consultants|available|nearest|nearby|closest)"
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

    strip_prefix_words = {
        "find", "me", "need", "want", "looking", "doctor", "doctors",
        "specialist", "specialists", "surgeon", "surgeons", "physician",
        "physicians", "consultant", "consultants", "chief", "hod", "head",
        "lead", "best", "top", "good", "in", "at", "from", "of", "near", "to",
        "for", "a", "an", "the", "any", "available", "neurology", "cardiology",
        "orthopedic", "orthopaedic", "dermatology", "pediatric", "gynecology",
        "ent", "urology", "gastroenterology", "oncology", "dental", "eye",
        "radiology", "radiologist", "nephrology", "nephrologist",
        "endocrinology", "endocrinologist", "diabetology", "diabetologist",
        "neurosurgery", "neurosurgeon", "plastic", "vascular", "rheumatology",
        "rheumatologist", "hematology", "haematology", "hematologist",
        "anesthesiology", "anaesthesiology", "anesthesiologist",
    }

    candidates = list(prep_pattern.finditer(text)) or list(bare_pattern.finditer(text))
    for match in candidates:
        raw_hosp = re.sub(r"\s+", " ", match.group(1)).strip(" .,?!;:")
        raw_city = re.sub(r"\s+", " ", (match.group(2) or "")).strip(" .,?!;:")

        words = raw_hosp.split()
        while words and words[0].lower().strip(".,") in strip_prefix_words:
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
    def is_chief_query(text: str) -> bool:
        return is_chief_query(text)

    @staticmethod
    def _keyword_matches(keyword: str, text_lower: str) -> bool:
        pattern = rf"(?<![a-z]){re.escape(keyword)}(?![a-z])"
        return bool(re.search(pattern, text_lower))

    @staticmethod
    def _extract_dynamic_department(health_issue: str) -> Optional[dict]:
        """Extract an unknown department/specialist phrase like '<word> doctor' or '<word> specialist'."""
        if not health_issue or not health_issue.strip():
            return None
        hosp_name, hosp_city = extract_hospital_from_query(health_issue)
        cleaned = health_issue
        if hosp_name:
            cleaned = re.sub(re.escape(hosp_name), " ", cleaned, flags=re.IGNORECASE)
        if hosp_city:
            cleaned = re.sub(re.escape(hosp_city), " ", cleaned, flags=re.IGNORECASE)

        dept_phrase = ""
        role_word = ""
        m = re.search(
            r"\b([a-z][a-z\s\-]{2,40}?)\s+"
            r"(doctor|doctors|specialist|specialists|surgeon|surgeons|"
            r"consultant|consultants|physician|physicians|department|dept)\b",
            cleaned,
            re.IGNORECASE,
        )
        if m:
            raw_tokens = [
                t.strip(".,?!;:-")
                for t in re.split(r"\s+", m.group(1).strip())
                if t.strip(".,?!;:-")
            ]
            while raw_tokens and raw_tokens[0].lower() in _DYNAMIC_DEPT_STOP_WORDS:
                raw_tokens.pop(0)
            kept = [t for t in raw_tokens[-2:] if t.lower() not in _DYNAMIC_DEPT_STOP_WORDS and len(t) >= 3]
            if kept:
                dept_phrase = " ".join(kept)
                role_word = m.group(2).lower()

        if not dept_phrase:
            m_spec = re.search(
                r"\b([a-z]{4,}(?:ologist|iatrist|therapist|etrician|iatrician))\b",
                cleaned,
                re.IGNORECASE,
            )
            if m_spec:
                cand = m_spec.group(1).lower()
                if cand not in {"psychologist", "pathologist", "radiologist", "cardiologist"}:
                    dept_phrase = cand

        if not dept_phrase:
            return None

        dept_lower = re.sub(r"\s+", " ", dept_phrase.lower()).strip()
        dept_title = dept_lower.title()
        if role_word in ("surgeon", "surgeons"):
            specialist_title = f"{dept_title} Surgeon"
        elif " " not in dept_lower and dept_lower.endswith("ology"):
            specialist_title = f"{dept_lower[:-5].title()}ologist"
        elif " " not in dept_lower and dept_lower.endswith("iatry"):
            specialist_title = f"{dept_lower[:-5].title()}iatrist"
        elif " " not in dept_lower and dept_lower.endswith("therapy"):
            specialist_title = f"{dept_lower[:-7].title()}therapist"
        elif " " not in dept_lower and dept_lower.endswith(("ologist", "iatrist", "therapist", "ician", "ist")):
            specialist_title = dept_title
        else:
            specialist_title = f"{dept_title} Specialist"

        specialty_slug = re.sub(r"[^a-z0-9]+", "_", dept_lower).strip("_") or "general"
        return {
            "specialty": specialty_slug,
            "specialist_title": specialist_title,
            "facility_types": [
                f"{dept_title} Department",
                f"{dept_title} Clinic",
                "Multi-Specialty Hospital",
            ],
            "search_queries": [
                f"{dept_lower} hospital",
                f"{dept_lower} specialist",
                f"{dept_lower} clinic",
            ],
            "amenities": ["hospital", "clinic"],
            "keywords": [dept_lower, specialist_title.lower()],
        }

    def map_health_issue_to_specialty(self, health_issue: str) -> dict:
        issue_lower = (health_issue or "").lower()
        best_match: Optional[str] = None
        best_score = 0.0
        best_clinical_score = 0.0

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
            elif (
                specialty == "pharmacy"
                and set(matched_kws) <= {"medicine", "medicines"}
                and re.search(
                    r"\b(?:doctor|doctors|specialist|specialists|physician|"
                    r"physicians|consultant|consultants|department|dept)\b",
                    issue_lower,
                )
            ):
                score = 0.05
                clinical_score = 0.0

            if score > best_score:
                best_score = score
                best_match = specialty
                best_clinical_score = clinical_score

        if best_match is None or best_clinical_score == 0:
            dynamic = self._extract_dynamic_department(health_issue)
            if dynamic is not None:
                return dynamic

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
            website = self._normalize_website_url(
                tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
            )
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
                "website": website,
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
                            "website": self._normalize_website_url(
                                ext.get("website") or ext.get("contact:website") or ext.get("url") or ""
                            ),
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
        """Fetch OSM element tags when Photon/Nominatim returned incomplete metadata."""
        if facility.get("phone") and facility.get("opening_hours") and facility.get("website"):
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
            if not facility.get("website"):
                facility["website"] = self._normalize_website_url(
                    tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
                )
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

            # Drop a trailing single letter that is the start of a dotted degree (e.g. "M.B.B.S", "M.S")
            if (
                len(cleaned_parts) >= 2
                and len(cleaned_parts[-1].strip(".")) == 1
                and cleaned_parts[-1].strip(".").isalpha()
                and re.match(r"^\.(?:[A-Za-z]\.?){1,4}\b", normalized[match.end():])
            ):
                cleaned_parts.pop()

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

    @staticmethod
    def _is_non_official_domain(url_lower: str) -> bool:
        host = urlparse(url_lower).netloc.lower() if "://" in url_lower else url_lower
        target = host or url_lower
        return any(dom in target for dom in AGGREGATOR_AND_SOCIAL_DOMAINS)

    @classmethod
    def _normalize_website_url(cls, raw_url: str) -> str:
        url = (raw_url or "").strip()
        if not url:
            return ""
        if not re.match(r"^https?://", url, re.IGNORECASE):
            if "." in url and " " not in url:
                url = f"https://{url}"
            else:
                return ""
        if cls._is_non_official_domain(url.lower()):
            return ""
        return url

    @staticmethod
    def _specialty_search_stems(specialty_name: str, specialist_title: str) -> list[str]:
        spec_key = (specialty_name or "").strip().lower()
        stems: list[str] = list(_SPECIALTY_STEM_OVERRIDES.get(spec_key, ()))
        ignored = {
            "physician", "surgeon", "specialist", "doctor", "medicine",
            "reconstructive", "diagnostic", "department", "dept", "general",
            "lab", "care", "center", "centre", "surgery",
        }
        raw_words = re.findall(
            r"[a-z]{3,}",
            f"{spec_key.replace('_', ' ')} {specialist_title.lower()}",
        )
        for w in raw_words:
            if w in ignored:
                continue
            if w not in stems:
                stems.append(w)
            if spec_key not in _SPECIALTY_STEM_OVERRIDES and len(w) >= 6:
                prefix = w[:5]
                if prefix not in stems:
                    stems.append(prefix)
        return stems

    @staticmethod
    def _stem_matches(stem: str, raw_text: str) -> bool:
        if not stem or not raw_text:
            return False
        # Split CamelCase JS identifiers (e.g. NeuroSurgery -> neuro surgery)
        expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw_text).lower()
        if len(stem) <= 4:
            return bool(re.search(rf"(?<![a-z]){re.escape(stem)}(?![a-z])", expanded))
        return stem in expanded

    @classmethod
    def _format_api_doctor_name(
        cls,
        raw_name: str,
        hospital_tokens: Optional[list[str]] = None,
    ) -> tuple[str, Optional[str]]:
        """Normalize API/JS doctor name to 'Dr. ...' or 'Prof. Dr. ...' and extract inline degrees."""
        s = html.unescape(raw_name or "")
        s = re.sub(r"\s+", " ", s).strip(" ,;:-")
        if not s:
            return "", None

        has_prof = bool(re.match(r"^(?:\(\s*Prof\.?\s*\)|Prof\.?\b)\s*", s, re.IGNORECASE))
        if has_prof:
            s = re.sub(r"^(?:\(\s*Prof\.?\s*\)|Prof\.?\b)\s*", "", s, flags=re.IGNORECASE).strip()
        s = re.sub(r"^(?:\(\s*Dr\.?\s*\)|Dr\.?\b)\s*", "", s, flags=re.IGNORECASE).strip(" .")
        # Fix missing spaces after single-letter initials (e.g. P.Sudharani -> P. Sudharani)
        s = re.sub(r"\b([A-Z])\.([A-Za-z])", r"\1. \2", s)
        s = re.sub(r"\s+", " ", s).strip()

        # Strip trailing degree tokens (e.g. "Dr C Sekar MD" -> name="Dr. C Sekar", qual="MD")
        primary_degrees = {
            "MBBS", "MD", "MS", "DM", "DNB", "MCH", "FRCS", "MRCP", "FRCR",
            "DMRD", "FCCP", "FACC", "FSCAI", "MNAMS", "PHD", "BDS", "MDS",
        }
        tokens = s.split()
        extracted_quals: list[str] = []
        while len(tokens) >= 2:
            tail = tokens[-1].strip(".,;:")
            tail_upper = tail.upper().replace(".", "")
            prev_has_comma = tokens[-2].endswith(",")
            is_deg = tail_upper in primary_degrees or (
                (prev_has_comma or bool(extracted_quals))
                and tail_upper in DEGREE_AND_TITLE_ACRONYMS
            )
            if is_deg:
                extracted_quals.insert(0, tail)
                tokens.pop()
                tokens[-1] = tokens[-1].rstrip(",")
            else:
                break

        cleaned_parts: list[str] = []
        for part in tokens:
            part_clean = part.strip(".,;:-")
            if not part_clean:
                continue
            if part_clean.lower() in DOCTOR_STOP_WORDS:
                break
            # Title-case ALL-CAPS full words (>=3 letters) while keeping initials ("BT", "K.") intact
            if len(part_clean) >= 3 and part_clean.isupper():
                cleaned_parts.append(part_clean.title())
            else:
                cleaned_parts.append(part.rstrip(",;:"))

        if not cleaned_parts:
            return "", None

        alpha_words = [
            p.strip(".") for p in cleaned_parts if len(p.strip(".")) >= 2 and p.strip(".").isalpha()
        ]
        if not any(len(w) >= 3 for w in alpha_words):
            return "", None

        candidate_body = " ".join(cleaned_parts).strip()
        candidate_lower = candidate_body.lower().replace(".", "").strip()
        if not candidate_lower or candidate_lower in DOCTOR_BLACKLIST:
            return "", None

        hosp_set = set(hospital_tokens or [])
        word_lowers = [p.strip(".").lower() for p in cleaned_parts if len(p.strip(".")) >= 3]
        if word_lowers and all(w in hosp_set or w in DOCTOR_BLACKLIST for w in word_lowers):
            return "", None

        prefix = "Prof. Dr. " if has_prof else "Dr. "
        inline_qual = ", ".join(extracted_quals) if extracted_quals else None
        return f"{prefix}{candidate_body}", inline_qual

    @staticmethod
    def _enrich_role_from_biography(role: str, biography: str) -> str:
        clean_role = re.sub(r"<[^>]+>", " ", role or "")
        clean_role = re.sub(r",(?=\S)", ", ", clean_role)
        clean_role = re.sub(r"\s+", " ", clean_role).strip(" .,;:-")
        if not biography:
            return clean_role
        bio_lower = re.sub(r"<[^>]+>", " ", biography).lower()
        bio_lower = re.sub(r"\s+", " ", bio_lower)
        role_lower = clean_role.lower()
        if re.search(r"\b(?:hod|chief|head|chairman|chairperson|director)\b", role_lower):
            return clean_role
        if re.search(
            r"\b(?:heads\s+the\s+department|head\s+of\s+(?:the\s+)?department|"
            r"heading\s+the\s+department|in-?charge\s+of\s+the\s+department)\b",
            bio_lower,
        ):
            return f"{clean_role} (Head of Department)" if clean_role else "Head of Department"
        if re.search(r"\b(?:chief\s+of\s+(?:the\s+)?department|chief\s+of\s+service)\b", bio_lower):
            return f"{clean_role} (Chief)" if clean_role else "Chief of Department"
        return clean_role

    @staticmethod
    def _doctor_dedup_key(name: str) -> str:
        stripped = re.sub(r"^(?:prof\.?\s*)?(?:dr\.?\s*)", "", (name or "").lower())
        return re.sub(r"[^a-z]", "", stripped)

    @classmethod
    def _sort_and_dedup_doctors(cls, doctors: list[dict], max_doctors: int) -> list[dict]:
        merged: list[dict] = []
        by_key: dict[str, dict] = {}
        for doc in doctors:
            key = cls._doctor_dedup_key(doc.get("name", ""))
            if not key:
                continue
            if key in by_key:
                existing = by_key[key]
                if not existing.get("role") and doc.get("role"):
                    existing["role"] = doc["role"]
                elif doc.get("role") and existing.get("role"):
                    if _role_seniority_rank(doc["role"]) < _role_seniority_rank(existing["role"]):
                        existing["role"] = doc["role"]
                if not existing.get("qualifications") and doc.get("qualifications"):
                    existing["qualifications"] = doc["qualifications"]
                if not existing.get("_official_hospital_name") and doc.get("_official_hospital_name"):
                    existing["_official_hospital_name"] = doc["_official_hospital_name"]
                continue
            entry = dict(doc)
            by_key[key] = entry
            merged.append(entry)

        merged.sort(key=lambda d: _role_seniority_rank(d.get("role")))
        return merged[:max_doctors]

    @staticmethod
    def _find_doctor_card_node(tag):
        """Walk up from a matched doctor tag to its enclosing single-doctor card."""
        card = tag
        stop_parents = {"body", "html", "[document]", "section", "main", "table", "tbody", "ul", "ol"}
        for _ in range(4):
            parent = getattr(card, "parent", None)
            if parent is None or getattr(parent, "name", None) in stop_parents:
                break
            p_text = parent.get_text(" ", strip=True)
            dr_count = len(re.findall(r"\bdr\.?\s*[a-z]", p_text, re.IGNORECASE))
            if len(p_text) > 450 or dr_count > 1:
                break
            card = parent
            if parent.name in ("a", "article", "li", "tr"):
                if len(p_text) > len(tag.get_text(" ", strip=True)) + 5:
                    break
        return card

    @classmethod
    def _extract_role_and_qualifications(
        cls,
        card_node,
        doc_name: str,
        inline_remainder: str = "",
    ) -> tuple[Optional[str], Optional[str]]:
        """Extract concise role and degree qualifications from an enclosing doctor card."""
        raw_lines: list[str] = []
        if card_node is not None:
            raw_lines.extend(card_node.get_text("\n", strip=True).splitlines())
        if inline_remainder:
            raw_lines.append(inline_remainder)

        name_words = [
            w.strip(".,").lower()
            for w in re.sub(r"^(?:prof\.?\s*)?(?:dr\.?\s*)", "", doc_name, flags=re.I).split()
            if len(w.strip(".,")) >= 3
        ]
        last_name_word = name_words[-1] if name_words else ""

        segments: list[str] = []
        for line in raw_lines:
            clean_line = re.sub(r"\s+", " ", line).strip(" ,;:-|•")
            if not clean_line or CARD_CTA_NOISE_RE.match(clean_line):
                continue
            if "dr" in clean_line.lower() and last_name_word and last_name_word in clean_line.lower():
                m_tail = re.search(rf"\b{re.escape(last_name_word)}\b[.,;:\s\-]*(.+)$", clean_line, re.I)
                if not m_tail:
                    continue
                clean_line = m_tail.group(1).strip(" ,;:-|•")
                if not clean_line or CARD_CTA_NOISE_RE.match(clean_line):
                    continue
            for part in re.split(r"\s+(?:\||-|–|—|·)\s+|;\s*", clean_line):
                part_clean = part.strip(" ,;:-|•&/")
                if part_clean and not CARD_CTA_NOISE_RE.match(part_clean):
                    segments.append(part_clean)

        role_val = ""
        qual_val = ""
        for seg in segments:
            if len(seg) > 120:
                continue
            has_deg = bool(DEGREE_TOKEN_RE.search(seg))
            has_role = bool(ROLE_PHRASE_RE.search(seg))
            if has_deg and has_role:
                m_role = ROLE_PHRASE_RE.search(seg)
                if m_role and DEGREE_TOKEN_RE.search(seg[: m_role.start()]):
                    q_part = seg[: m_role.start()].strip(" ,;:-|•")
                    r_part = seg[m_role.start() :].strip(" ,;:-|•")
                    if q_part and not qual_val:
                        qual_val = q_part
                    if r_part and not role_val:
                        role_val = r_part
                elif not role_val:
                    role_val = seg
            elif has_deg and not qual_val:
                qual_val = seg
            elif has_role and not role_val:
                role_val = seg

        return (role_val or None), (qual_val or None)

    @staticmethod
    def _is_spa_shell(html_text: str, soup: BeautifulSoup) -> Optional[str]:
        """Detect a React/Vite SPA HTML shell and return its main module script src."""
        if not html_text or len(html_text) >= 12000:
            return None
        has_mount = bool(soup.find(id=re.compile(r"^(?:root|app|__next)$", re.I)))
        if not has_mount:
            return None
        module_scripts: list[str] = []
        fallback_scripts: list[str] = []
        for s in soup.find_all("script", src=True):
            src = (s.get("src") or "").strip()
            if not src:
                continue
            if (s.get("type") or "").lower() == "module":
                module_scripts.append(src)
            elif re.search(r"/(?:assets|static|js)/(?:index|main|app)[-.]", src, re.I):
                fallback_scripts.append(src)
        candidates = module_scripts or fallback_scripts
        return candidates[0] if candidates else None

    def _extract_doctors_from_api_json(
        self,
        data: Any,
        hospital_tokens: list[str],
        specialist_title: str,
        specialty_name: str,
        source_url: str,
        official_name: str = "",
    ) -> list[dict]:
        """Extract doctors from a hospital API JSON payload."""
        doc_lists: list[list[dict]] = []
        stems = self._specialty_search_stems(specialty_name, specialist_title)

        def _collect_lists(node: Any, depth: int = 0) -> None:
            if depth > 3 or node is None:
                return
            if isinstance(node, list):
                if node and all(isinstance(x, dict) for x in node[:3]):
                    if any("name" in x or "doctor_name" in x or "full_name" in x for x in node[:3]):
                        doc_lists.append(node)
                        return
                    # Directory shape: [{"name": "Orthopaedics", "doctors": [...]}, ...]
                    for spec_entry in node:
                        sub_name = str(spec_entry.get("name") or spec_entry.get("speciality") or "")
                        sub_docs = spec_entry.get("doctors") or spec_entry.get("doctorlist")
                        if isinstance(sub_docs, list) and any(
                            self._stem_matches(st, sub_name) for st in stems
                        ):
                            doc_lists.append(sub_docs)
                return
            if isinstance(node, dict):
                for key in (
                    "doctorlist", "doctors", "doctor_list", "faculty",
                    "specialists", "team", "staff", "members", "items",
                    "data", "results", "specialities", "specialties",
                ):
                    if key in node:
                        _collect_lists(node[key], depth + 1)

        _collect_lists(data)
        extracted: list[dict] = []
        for lst in doc_lists:
            for item in lst:
                if not isinstance(item, dict):
                    continue
                if item.get("is_active") in (0, False, "0"):
                    continue
                raw_name = str(
                    item.get("name")
                    or item.get("doctor_name")
                    or item.get("full_name")
                    or ""
                ).strip()
                if not raw_name:
                    continue
                doc_name, inline_qual = self._format_api_doctor_name(raw_name, hospital_tokens)
                if not doc_name:
                    continue
                raw_role = str(
                    item.get("designation")
                    or item.get("role")
                    or item.get("position")
                    or item.get("title")
                    or ""
                ).strip()
                raw_bio = str(item.get("biography") or item.get("bio") or item.get("description") or "")
                role = self._enrich_role_from_biography(raw_role, raw_bio)
                raw_qual = str(
                    item.get("qualification")
                    or item.get("qualifications")
                    or item.get("degree")
                    or item.get("degrees")
                    or ""
                ).strip(" ,;")
                qual = raw_qual or inline_qual
                doc_entry: dict = {
                    "name": doc_name,
                    "specialty": specialist_title,
                    "role": role or None,
                    "qualifications": qual or None,
                    "source_url": source_url,
                }
                if official_name:
                    doc_entry["_official_hospital_name"] = official_name
                extracted.append(doc_entry)
        return extracted

    def _extract_doctors_from_js_chunk(
        self,
        js_text: str,
        hospital_tokens: list[str],
        specialist_title: str,
        source_url: str,
        official_name: str = "",
    ) -> list[dict]:
        """Parse embedded JS object arrays like {name:..., qualification:..., designation:...}."""
        if not js_text:
            return []
        extracted: list[dict] = []
        obj_re = re.compile(
            r"\{[^{}]{0,420}?\bname\s*:\s*(?:`[^`]*`|'[^']*'|\"[^\"]*\")[^{}]{0,420}?\}",
            re.DOTALL,
        )

        def _extract_field(obj_str: str, keys: tuple[str, ...]) -> str:
            key_pat = "|".join(keys)
            m = re.search(
                rf"(?:^|[,{{\s])(?:{key_pat})\s*:\s*(`[^`]*`|'[^']*'|\"[^\"]*\")",
                obj_str,
            )
            if not m:
                return ""
            val = m.group(1)[1:-1]
            if "${" in val:
                return ""
            return re.sub(r"\s+", " ", html.unescape(val)).strip(" ,;")

        for m in obj_re.finditer(js_text):
            obj_str = m.group(0)
            if not re.search(
                r"\b(?:qualification|qualifications|designation|role|degree|degrees)\s*:",
                obj_str,
            ):
                continue
            raw_name = _extract_field(obj_str, ("name", "doctor_name", "full_name"))
            if not raw_name:
                continue
            doc_name, inline_qual = self._format_api_doctor_name(raw_name, hospital_tokens)
            if not doc_name:
                continue
            raw_role = _extract_field(obj_str, ("designation", "role", "position"))
            raw_qual = _extract_field(obj_str, ("qualification", "qualifications", "degree", "degrees"))
            role = re.sub(r"\s+", " ", raw_role).strip(" .") if raw_role else None
            qual = raw_qual or inline_qual
            doc_entry: dict = {
                "name": doc_name,
                "specialty": specialist_title,
                "role": role,
                "qualifications": qual or None,
                "source_url": source_url,
            }
            if official_name:
                doc_entry["_official_hospital_name"] = official_name
            extracted.append(doc_entry)
        return extracted

    def _crawl_spa_for_doctors(
        self,
        base_url: str,
        main_js_src: str,
        hospital_tokens: list[str],
        specialist_title: str,
        specialty_name: str,
        official_name: str = "",
        max_doctors: int = 10,
    ) -> list[dict]:
        """Crawl a React/Vite SPA's main bundle, specialty chunk, and JSON APIs for doctors."""
        main_js_url = urljoin(base_url, main_js_src)
        parsed_base = urlparse(base_url)
        parsed_js = urlparse(main_js_url)
        if parsed_js.netloc and parsed_base.netloc and parsed_js.netloc != parsed_base.netloc:
            return []

        try:
            js_resp = self.client.get(main_js_url, headers=WEB_SEARCH_HEADERS, timeout=8)
            if js_resp.status_code != 200 or not js_resp.text:
                return []
            main_js = js_resp.text
        except Exception:
            return []

        stems = self._specialty_search_stems(specialty_name, specialist_title)
        root_url = f"{parsed_base.scheme}://{parsed_base.netloc}/"

        # Find a clean human-readable frontend route for source_url (e.g. /radiology)
        clean_source_url = base_url
        best_route_score = -1
        for m_rt in re.finditer(
            r"(?:to|path|link)\s*:\s*[`'\"](/[a-zA-Z0-9_/-]{2,60})[`'\"]",
            main_js,
        ):
            route_path = m_rt.group(1)
            if any(self._stem_matches(st, route_path) for st in stems):
                score = 10 - route_path.count("/") * 2
                if any(
                    bad in route_path.lower()
                    for bad in ("fellowship", "award", "report", "news", "research", "pdf")
                ):
                    score -= 8
                if score > best_route_score:
                    best_route_score = score
                    clean_source_url = urljoin(root_url, route_path)

        # Locate lazy JS chunks in the main bundle
        chunk_refs = list(dict.fromkeys(re.findall(r"[A-Za-z0-9_./-]+\.js", main_js)))
        main_js_dir = main_js_url.rsplit("/", 1)[0] + "/"

        def _resolve_chunk_url(ref: str) -> str:
            if ref.startswith("./"):
                return urljoin(main_js_dir, ref)
            if ref.startswith("/") or "/" in ref:
                return urljoin(root_url, "/" + ref.lstrip("./"))
            return urljoin(main_js_dir, ref)

        scored_chunks: list[tuple[int, str]] = []
        directory_chunks: list[str] = []
        skip_chunk_words = ("react-", "vendor", "fa6-", "icon", "enquiry", "index-")
        subpage_penalties = (
            "fellowship", "research", "presentation", "book", "chapter",
            "publication", "award", "news", "testimonial", "candidate",
            "pdfview", "sidebar", "visitingprof",
        )

        for ref in chunk_refs:
            fname = ref.rsplit("/", 1)[-1]
            fname_lower = fname.lower()
            if any(sw in fname_lower for sw in skip_chunk_words):
                continue
            base_part = re.sub(r"-[A-Za-z0-9_-]{6,}\.js$", "", fname)
            if re.match(r"^doctors?$", base_part, re.I):
                directory_chunks.append(_resolve_chunk_url(ref))
            if not any(self._stem_matches(st, base_part) for st in stems):
                continue
            score = 10
            if any(
                re.sub(r"([a-z])([A-Z])", r"\1 \2", base_part).lower().startswith(st)
                for st in stems
            ):
                score += 5
            if any(pen in fname_lower for pen in subpage_penalties):
                score -= 7
            scored_chunks.append((score, _resolve_chunk_url(ref)))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        seen_chunk_urls: set[str] = set()
        chunk_urls_to_fetch: list[str] = []
        for _, cu in scored_chunks:
            if cu not in seen_chunk_urls:
                seen_chunk_urls.add(cu)
                chunk_urls_to_fetch.append(cu)
            if len(chunk_urls_to_fetch) >= 2:
                break

        all_doctors: list[dict] = []

        def _extract_from_chunk_url(chunk_url: str) -> list[dict]:
            try:
                cr = self.client.get(chunk_url, headers=WEB_SEARCH_HEADERS, timeout=7)
                if cr.status_code != 200 or not cr.text:
                    return []
                chunk_txt = cr.text
            except Exception:
                return []

            found: list[dict] = []
            # 1) Discover API endpoints referenced inside the chunk
            api_vars: dict[str, str] = {}
            for vm in re.finditer(
                r"\b([A-Za-z0-9_$]{1,20})\s*=\s*[`'\"]((?:https?://[^`'\"]*)?/(?:api|v\d+)[^`'\"]*)[`'\"]",
                chunk_txt,
            ):
                api_vars[vm.group(1)] = vm.group(2)

            api_paths: list[str] = []
            for tm in re.finditer(r"\$\{([A-Za-z0-9_$]{1,20})\}(/[A-Za-z0-9_/-]+)", chunk_txt):
                var_name, sub_path = tm.group(1), tm.group(2)
                if var_name in api_vars:
                    api_paths.append(api_vars[var_name].rstrip("/") + sub_path)
            for lm in re.finditer(
                r"[`'\"]((?:https?://[^`'\"]*)?/(?:api|v\d+)/[A-Za-z0-9_/-]+)[`'\"]",
                chunk_txt,
            ):
                api_paths.append(lm.group(1))

            seen_apis: set[str] = set()
            for ap in api_paths:
                full_api = urljoin(root_url, ap)
                if full_api in seen_apis:
                    continue
                seen_apis.add(full_api)
                try:
                    ar = self.client.get(full_api, headers=WEB_SEARCH_HEADERS, timeout=6)
                    if ar.status_code == 200 and "json" in ar.headers.get("content-type", "").lower():
                        found.extend(
                            self._extract_doctors_from_api_json(
                                ar.json(),
                                hospital_tokens,
                                specialist_title,
                                specialty_name,
                                clean_source_url,
                                official_name=official_name,
                            )
                        )
                except Exception:
                    continue
                if len(seen_apis) >= 3:
                    break

            # 2) Also parse embedded JS object arrays in the chunk
            found.extend(
                self._extract_doctors_from_js_chunk(
                    chunk_txt,
                    hospital_tokens,
                    specialist_title,
                    clean_source_url,
                    official_name=official_name,
                )
            )
            return found

        for cu in chunk_urls_to_fetch:
            all_doctors.extend(_extract_from_chunk_url(cu))

        if not all_doctors and directory_chunks:
            for dcu in directory_chunks[:1]:
                all_doctors.extend(_extract_from_chunk_url(dcu))

        return self._sort_and_dedup_doctors(all_doctors, max_doctors=max_doctors)

    def _crawl_url_for_doctors(
        self,
        url: str,
        hospital_tokens: list[str],
        specialist_title: str,
        specialty_name: str,
        max_doctors: int = 10,
        html_response_text: Optional[str] = None,
    ) -> list[dict]:
        """Fetch an official hospital/department or directory page and extract verified doctors."""
        if not url or not url.startswith("http"):
            return []
        html_text = html_response_text
        if html_text is None:
            try:
                resp = self.client.get(url, headers=WEB_SEARCH_HEADERS, timeout=6)
                if resp.status_code != 200 or "html" not in resp.headers.get("content-type", "").lower():
                    return []
                html_text = resp.text
                url = str(resp.url)
            except Exception:
                return []

        soup = BeautifulSoup(html_text, "html.parser")
        raw_page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        page_title = raw_page_title.lower()
        if not self._result_matches_hospital(page_title, url.lower(), hospital_tokens):
            body_head = soup.get_text(" ", strip=True)[:1500].lower()
            if not self._result_matches_hospital(body_head, url.lower(), hospital_tokens):
                return []

        is_directory = self._is_directory_domain(url.lower())
        official_name = ""
        if not is_directory and raw_page_title:
            for seg in re.split(r"\s*[|\-–—:]\s*", raw_page_title):
                seg_clean = seg.strip()
                if self._result_matches_hospital(seg_clean.lower(), "", hospital_tokens) and re.search(
                    _HOSPITAL_SUFFIX_RE, seg_clean, re.IGNORECASE
                ):
                    official_name = seg_clean
                    break

        if not is_directory:
            spa_js_src = self._is_spa_shell(html_text, soup)
            if spa_js_src:
                spa_docs = self._crawl_spa_for_doctors(
                    url,
                    spa_js_src,
                    hospital_tokens,
                    specialist_title,
                    specialty_name,
                    official_name=official_name,
                    max_doctors=max_doctors,
                )
                if spa_docs:
                    return spa_docs

        stems = self._specialty_search_stems(specialty_name, specialist_title)
        url_has_specialty = any(
            self._stem_matches(st, url) or self._stem_matches(st, page_title)
            for st in stems
        )

        doctors: list[dict] = []
        seen_names: set[str] = set()

        def _collect_from_tags(tags, require_specialty_context: bool = False):
            for tag in tags:
                txt = tag.get_text(" ", strip=True)
                if not txt or len(txt) > 220 or "dr" not in txt.lower():
                    continue
                card_node = self._find_doctor_card_node(tag)
                if require_specialty_context and stems:
                    context_txt = card_node.get_text(" ", strip=True) if card_node else txt
                    if not any(self._stem_matches(st, context_txt) for st in stems):
                        continue
                for doc_name in self._extract_doctor_names(txt, hospital_tokens):
                    dedup_key = self._doctor_dedup_key(doc_name)
                    if dedup_key in seen_names:
                        continue
                    seen_names.add(dedup_key)
                    role, qual = self._extract_role_and_qualifications(card_node, doc_name)
                    doc_entry: dict = {
                        "name": doc_name,
                        "specialty": specialist_title,
                        "role": role,
                        "qualifications": qual,
                        "source_url": url,
                    }
                    if official_name:
                        doc_entry["_official_hospital_name"] = official_name
                    doctors.append(doc_entry)
                    if len(doctors) >= 40:
                        return

        # Extract all matching cards before seniority sorting so a Chief/HOD listed lower is not missed
        need_ctx = is_directory or not url_has_specialty
        _collect_from_tags(
            soup.find_all(["h1", "h2", "h3", "h4", "strong"]),
            require_specialty_context=not url_has_specialty,
        )
        if len(doctors) < 40:
            _collect_from_tags(
                soup.find_all("a"),
                require_specialty_context=need_ctx,
            )
        if not is_directory and len(doctors) < 3:
            _collect_from_tags(soup.find_all(["li", "p"]), require_specialty_context=True)

        return self._sort_and_dedup_doctors(doctors, max_doctors=max_doctors)

    def _crawl_official_website(
        self,
        official_urls: list[str],
        home_url: str,
        hospital_tokens: list[str],
        specialist_title: str,
        specialty_name: str,
        max_doctors: int = 10,
    ) -> list[dict]:
        """Crawl verified official hospital URLs (direct specialty pages, homepage nav, or SPA)."""
        all_doctors: list[dict] = []
        visited: set[str] = set()
        stems = self._specialty_search_stems(specialty_name, specialist_title)

        for direct_url in official_urls[:2]:
            if not urlparse(direct_url).path.strip("/"):
                continue
            norm = direct_url.rstrip("/")
            if norm in visited:
                continue
            visited.add(norm)
            found = self._crawl_url_for_doctors(
                direct_url,
                hospital_tokens,
                specialist_title,
                specialty_name,
                max_doctors=max_doctors,
            )
            all_doctors.extend(found)
            if all_doctors:
                return self._sort_and_dedup_doctors(all_doctors, max_doctors=max_doctors)

        if not home_url:
            return []

        try:
            resp = self.client.get(home_url, headers=WEB_SEARCH_HEADERS, timeout=7)
            if resp.status_code != 200 or "html" not in resp.headers.get("content-type", "").lower():
                return []
            final_home = str(resp.url)
            home_html = resp.text
        except Exception:
            return []

        home_soup = BeautifulSoup(home_html, "html.parser")
        spa_js_src = self._is_spa_shell(home_html, home_soup)
        if spa_js_src:
            return self._crawl_url_for_doctors(
                final_home,
                hospital_tokens,
                specialist_title,
                specialty_name,
                max_doctors=max_doctors,
                html_response_text=home_html,
            )

        base_host = urlparse(final_home).netloc.lower().lstrip("www.")

        def _discover_nav_links(soup_obj: BeautifulSoup, page_url: str) -> tuple[list[str], list[str]]:
            spec_scored: list[tuple[int, str]] = []
            doc_dir_links: list[str] = []
            seen_hrefs: set[str] = set()
            skip_path_words = (
                "appointment", "contact", "privacy", "terms", "career",
                "gallery", "video", "testimonial", "feedback", ".pdf",
                ".jpg", ".png", ".webp",
            )
            for a in soup_obj.find_all("a", href=True):
                href = (a.get("href") or "").strip()
                if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    continue
                abs_url = urljoin(page_url, href)
                parsed = urlparse(abs_url)
                if parsed.scheme not in ("http", "https"):
                    continue
                link_host = parsed.netloc.lower().lstrip("www.")
                if link_host != base_host:
                    continue
                clean_abs = abs_url.split("#", 1)[0]
                if clean_abs in seen_hrefs or clean_abs.rstrip("/") == page_url.rstrip("/"):
                    continue
                seen_hrefs.add(clean_abs)

                low_path = parsed.path.lower()
                if any(sw in low_path for sw in skip_path_words):
                    continue
                anchor_txt = a.get_text(" ", strip=True)
                has_spec = any(
                    self._stem_matches(st, low_path) or self._stem_matches(st, anchor_txt)
                    for st in stems
                )
                has_doc = bool(re.search(r"doctor|specialist|faculty|team", f"{low_path} {anchor_txt}", re.I))
                if has_spec:
                    score = 10 + (5 if has_doc else 0)
                    if any(d in low_path for d in ("/department", "/majordepartment", "/minordepartment", "/doctors", "/specialit")):
                        score += 3
                    spec_scored.append((score, clean_abs))
                elif has_doc and len(doc_dir_links) < 3:
                    doc_dir_links.append(clean_abs)
            spec_scored.sort(key=lambda x: x[0], reverse=True)
            return [u for _, u in spec_scored], doc_dir_links

        spec_links, doc_dir_links = _discover_nav_links(home_soup, final_home)
        for sub_url in spec_links[:3]:
            if sub_url.rstrip("/") in visited:
                continue
            visited.add(sub_url.rstrip("/"))
            found_sub = self._crawl_url_for_doctors(
                sub_url,
                hospital_tokens,
                specialist_title,
                specialty_name,
                max_doctors=max_doctors,
            )
            all_doctors.extend(found_sub)
            if all_doctors:
                break

        if not all_doctors:
            for d_url in doc_dir_links[:2]:
                if d_url.rstrip("/") in visited:
                    continue
                visited.add(d_url.rstrip("/"))
                try:
                    dr = self.client.get(d_url, headers=WEB_SEARCH_HEADERS, timeout=6)
                    if dr.status_code != 200 or "html" not in dr.headers.get("content-type", "").lower():
                        continue
                    d_soup = BeautifulSoup(dr.text, "html.parser")
                    sub_spec_links, _ = _discover_nav_links(d_soup, str(dr.url))
                    for su in sub_spec_links[:2]:
                        if su.rstrip("/") in visited:
                            continue
                        visited.add(su.rstrip("/"))
                        all_doctors.extend(
                            self._crawl_url_for_doctors(
                                su,
                                hospital_tokens,
                                specialist_title,
                                specialty_name,
                                max_doctors=max_doctors,
                            )
                        )
                    if not all_doctors:
                        all_doctors.extend(
                            self._crawl_url_for_doctors(
                                str(dr.url),
                                hospital_tokens,
                                specialist_title,
                                specialty_name,
                                max_doctors=max_doctors,
                                html_response_text=dr.text,
                            )
                        )
                except Exception:
                    continue
                if all_doctors:
                    break

        return self._sort_and_dedup_doctors(all_doctors, max_doctors=max_doctors)

    def _generate_domain_candidates(
        self,
        hospital_name: str,
        city_hint: str = "",
        hospital_tokens: Optional[list[str]] = None,
    ) -> list[str]:
        """Generate likely official domain URLs from a hospital name without hardcoding."""
        clean_hosp = self._clean_hospital_name_for_search(hospital_name)
        city_words = {t for t in re.findall(r"[a-z0-9]+", (city_hint or "").lower()) if len(t) > 1}
        raw_words = [
            re.sub(r"[^a-z0-9]", "", w.lower())
            for w in clean_hosp.split()
        ]
        raw_words = [w for w in raw_words if w and w not in city_words]
        if not raw_words:
            return []

        non_conj = [w for w in raw_words if w not in {"and", "of", "the", "for", "in", "at"}]
        compact = "".join(non_conj)
        tokens = hospital_tokens or self._distinctive_hospital_tokens(clean_hosp, city_hint)
        core = "".join(tokens)

        bases: list[str] = []

        def _add_base(b: str) -> None:
            b = re.sub(r"[^a-z0-9]", "", b.lower())
            if b and len(b) >= 4 and b not in bases:
                bases.append(b)

        _add_base(compact)
        if compact.endswith("hospital"):
            _add_base(compact + "s")
        elif compact.endswith("hospitals"):
            _add_base(compact[:-1])

        if len(non_conj) >= 2 and non_conj[0] in {"sri", "shri", "st", "saint", "dr"}:
            _add_base("".join(non_conj[1:]))

        if core:
            _add_base(f"{core}hospital")
            _add_base(f"{core}hospitals")
            if raw_words[0] not in {"sri", "shri"}:
                _add_base(f"sri{core}hospital")
            _add_base(f"{core}healthcare")
            _add_base(core)

        if len(non_conj) >= 3:
            acronym = "".join(w[0] for w in non_conj if w)
            if len(acronym) >= 3:
                _add_base(f"{acronym}hospitals")
                _add_base(f"{acronym}hospital")

        urls: list[str] = []
        for b in bases[:5]:
            urls.append(f"https://www.{b}.com/")
            urls.append(f"https://{b}.com/")
        for b in bases[:2]:
            urls.append(f"https://www.{b}.in/")
            urls.append(f"https://www.{b}.org/")
        return list(dict.fromkeys(urls))[:16]

    def _probe_official_domain_candidates(
        self,
        hospital_name: str,
        city_hint: str,
        hospital_tokens: list[str],
    ) -> str:
        """Concurrently probe derived official domains and verify title/meta match."""
        candidates = self._generate_domain_candidates(hospital_name, city_hint, hospital_tokens)
        if not candidates:
            return ""
        city_lower = (city_hint or "").lower()
        healthcare_markers = (
            "hospital", "clinic", "medical", "health", "care",
            "doctor", "centre", "center", "surgery", "specialit",
        )

        def _probe(url: str) -> Optional[tuple[int, str]]:
            try:
                resp = self.client.get(
                    url,
                    headers=WEB_SEARCH_HEADERS,
                    follow_redirects=True,
                    timeout=3.0,
                )
                if resp.status_code != 200 or "html" not in resp.headers.get("content-type", "").lower():
                    return None
                final_url = str(resp.url)
                if self._is_non_official_domain(final_url.lower()):
                    return None
                soup = BeautifulSoup(resp.text[:15000], "html.parser")
                title = soup.title.get_text(" ", strip=True) if soup.title else ""
                meta_desc = ""
                meta_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
                if meta_tag:
                    meta_desc = str(meta_tag.get("content") or "")
                head_text = f"{title} {meta_desc}".lower()
                if not head_text.strip():
                    head_text = soup.get_text(" ", strip=True)[:800].lower()
                if not self._result_matches_hospital(head_text, final_url.lower(), hospital_tokens):
                    return None
                body_check = f"{head_text} {soup.get_text(' ', strip=True)[:800].lower()}"
                if not any(hm in body_check for hm in healthcare_markers):
                    return None
                score = 10
                if city_lower and city_lower in body_check:
                    score += 5
                if "www." in urlparse(final_url).netloc.lower():
                    score += 2
                if urlparse(final_url).netloc.lower().endswith(".com"):
                    score += 1
                return (score, final_url)
            except Exception:
                return None

        best: Optional[tuple[int, str]] = None
        pool = ThreadPoolExecutor(max_workers=min(8, len(candidates)))
        try:
            futures = [pool.submit(_probe, u) for u in candidates]
            try:
                for fut in as_completed(futures, timeout=4.0):
                    try:
                        res = fut.result()
                    except Exception:
                        continue
                    if res and (best is None or res[0] > best[0]):
                        best = res
                        # Return immediately once a city-verified www .com match is found
                        if res[0] >= 18:
                            break
            except Exception:
                pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return best[1] if best else ""

    def _discover_hospital_website(
        self,
        hospital_name: str,
        city_hint: str = "",
        hospital_tokens: Optional[list[str]] = None,
        website_hint: str = "",
        search_items: Optional[list[tuple[str, str, str]]] = None,
    ) -> tuple[str, list[str]]:
        """Discover the hospital's official website via OSM extratags -> Yahoo -> Domain Probe."""
        tokens = hospital_tokens or self._distinctive_hospital_tokens(hospital_name, city_hint)
        candidate_urls: list[str] = []
        home_url = ""

        # 1) OSM extratags website
        hint = self._normalize_website_url(website_hint)
        if hint:
            parsed = urlparse(hint)
            home_url = f"{parsed.scheme}://{parsed.netloc}/"
            if hint.rstrip("/") != home_url.rstrip("/"):
                candidate_urls.append(hint)

        # 2) Yahoo regional mirrors (filtering out directories/aggregators/social)
        items = list(search_items or [])
        if not items:
            q = " ".join(p for p in (hospital_name, city_hint, "official website") if p)
            items = self._search_yahoo_items(q)

        scored_official: list[tuple[int, str]] = []
        seen: set[str] = set()
        for title, snippet, url in items:
            if not url or url in seen:
                continue
            url_low = url.lower()
            if self._is_non_official_domain(url_low):
                continue
            combined = f"{title} {snippet}".lower()
            if not self._result_matches_hospital(combined, url_low, tokens):
                continue
            seen.add(url)
            parsed = urlparse(url)
            host = parsed.netloc.lower()
            if not host:
                continue
            score = 0
            if any(tok in host for tok in tokens):
                score += 10
            if host.startswith("www.") or host.count(".") == 1:
                score += 3
            if any(sub in host for sub in ("mail.", "portal.", "careers.", "blog.", "shop.")):
                score -= 5
            scored_official.append((score, url))

        scored_official.sort(key=lambda x: x[0], reverse=True)
        for score, u in scored_official:
            if score < 5 and home_url:
                continue
            candidate_urls.append(u)
            if not home_url and score >= 5:
                parsed = urlparse(u)
                home_url = f"{parsed.scheme}://{parsed.netloc}/"

        # If initial search yielded no official domain, run one targeted Yahoo official-site query
        if not home_url and search_items is not None:
            q_site = " ".join(p for p in (hospital_name, city_hint, "official website") if p)
            for title, snippet, url in self._search_yahoo_items(q_site):
                if not url or self._is_non_official_domain(url.lower()):
                    continue
                if self._result_matches_hospital(f"{title} {snippet}".lower(), url.lower(), tokens):
                    parsed = urlparse(url)
                    host = parsed.netloc.lower()
                    if any(tok in host for tok in tokens):
                        home_url = f"{parsed.scheme}://{parsed.netloc}/"
                        if url not in candidate_urls:
                            candidate_urls.append(url)
                        break

        # 3) Domain probe fallback if search engines failed/rate-limited
        if not home_url and tokens:
            probed = self._probe_official_domain_candidates(hospital_name, city_hint, tokens)
            if probed:
                parsed = urlparse(probed)
                home_url = f"{parsed.scheme}://{parsed.netloc}/"
                if probed not in candidate_urls:
                    candidate_urls.append(probed)

        return home_url, list(dict.fromkeys(candidate_urls))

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
                dedup_key = self._doctor_dedup_key(doc_name)
                if dedup_key in seen_names:
                    continue
                seen_names.add(dedup_key)
                doctors.append({
                    "name": doc_name,
                    "specialty": specialist_title,
                    "role": None,
                    "qualifications": None,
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
                    follow_redirects=True,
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

        stems = self._specialty_search_stems(specialty_name, specialist_title)
        spec_lower = (specialty_name or specialist_title).lower()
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
                if not any(self._stem_matches(stem, href) for stem in stems):
                    continue
                raw_txt = a.get_text(" ", strip=True).rstrip(":")
                if not raw_txt:
                    continue
                card_node = self._find_doctor_card_node(a)
                for doc_name in self._extract_doctor_names(raw_txt, hospital_tokens):
                    dedup_key = self._doctor_dedup_key(doc_name)
                    if dedup_key in seen_names:
                        continue
                    seen_names.add(dedup_key)
                    role, qual = self._extract_role_and_qualifications(card_node, doc_name)
                    doctors.append({
                        "name": doc_name,
                        "specialty": specialist_title,
                        "role": role,
                        "qualifications": qual,
                        "source_url": page_url,
                    })
                    if len(doctors) >= 40:
                        return self._sort_and_dedup_doctors(doctors, max_doctors=max_doctors)
            if doctors:
                return self._sort_and_dedup_doctors(doctors, max_doctors=max_doctors)

        return []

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
        website_hint: str = "",
    ) -> list[dict]:
        clean_hosp = self._clean_hospital_name_for_search(hospital_name)
        hospital_tokens = self._distinctive_hospital_tokens(clean_hosp, city_hint)
        if not hospital_tokens:
            return []

        cache_key = (
            f"{clean_hosp.lower()}|{specialty_name.lower()}|{specialist_title.lower()}|"
            f"{city_hint.lower()}|{max_doctors}|{int(allow_page_crawl)}|{website_hint.lower()}"
        )
        now = time.time()
        with self._cache_lock:
            if cache_key in self._doctor_cache:
                cached_at, cached_docs = self._doctor_cache[cache_key]
                ttl = 3600 if cached_docs else 120
                if now - cached_at < ttl:
                    return [dict(d) for d in cached_docs]

        search_spec = self._simplify_specialist_for_search(specialist_title)
        spec_term = (specialty_name or search_spec).replace("_", " ")
        doctors: list[dict] = []

        yahoo_terms = " ".join(
            part for part in (clean_hosp, city_hint, spec_term, "doctors") if part
        )
        city_part = f" {city_hint}" if city_hint else ""
        bing_query = f'"{clean_hosp}" "{search_spec}" doctor "Dr."{city_part}'

        if allow_page_crawl:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_yahoo = pool.submit(self._search_yahoo_items, yahoo_terms)
                f_bing = pool.submit(self._search_bing_items, bing_query)
                yahoo_items = f_yahoo.result()
                bing_items = f_bing.result()
            all_items = yahoo_items + bing_items

            # 1) Discover official hospital website (OSM extratags -> Yahoo -> Domain probe fallback)
            home_url, official_urls = self._discover_hospital_website(
                hospital_name=clean_hosp,
                city_hint=city_hint,
                hospital_tokens=hospital_tokens,
                website_hint=website_hint,
                search_items=all_items,
            )

            # Prioritize specialty-matching official URLs first
            stems = self._specialty_search_stems(specialty_name or search_spec, specialist_title)
            official_urls.sort(
                key=lambda u: 0 if any(self._stem_matches(st, u) for st in stems) else 1
            )

            # 2) Crawl ONLY official hospital website first (HTML + React/Vite SPA)
            if official_urls or home_url:
                doctors = self._crawl_official_website(
                    official_urls=official_urls,
                    home_url=home_url,
                    hospital_tokens=hospital_tokens,
                    specialist_title=specialist_title,
                    specialty_name=specialty_name or search_spec,
                    max_doctors=max_doctors,
                )

            # 3) Fall back to medical directories & snippets ONLY if official site had no doctors
            if not doctors:
                dir_urls: list[str] = []
                seen_dir: set[str] = set()
                for title, snippet, url in all_items:
                    if not url or url in seen_dir or not self._is_directory_domain(url.lower()):
                        continue
                    if self._result_matches_hospital(f"{title} {snippet}".lower(), url.lower(), hospital_tokens):
                        seen_dir.add(url)
                        dir_urls.append(url)
                for d_url in dir_urls[:2]:
                    doctors.extend(
                        self._crawl_url_for_doctors(
                            d_url,
                            hospital_tokens,
                            specialist_title,
                            specialty_name or search_spec,
                            max_doctors=max_doctors,
                        )
                    )
                    if doctors:
                        break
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

        if not doctors:
            doctors = self._parse_search_results_for_doctors(
                all_items, hospital_tokens, specialist_title, max_doctors=max_doctors
            )

        if not doctors and city_hint:
            doctors = self._hexahealth_doctors_fallback(
                hospital_tokens=hospital_tokens,
                specialist_title=specialist_title,
                city_hint=city_hint,
                specialty_name=specialty_name or search_spec,
                max_doctors=max_doctors,
            )

        doctors = self._sort_and_dedup_doctors(doctors, max_doctors=max_doctors)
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
            "website": self._normalize_website_url(
                extra.get("website") or extra.get("contact:website") or extra.get("url") or ""
            ),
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
        chief_requested = is_chief_query(health_issue)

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
                "website": "",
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
            website_hint=hospital.get("website", ""),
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
                website_hint=hospital.get("website", ""),
            )

        spec_label = specialty_name.replace("_", " ").title()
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

        result = {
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
        if chief_requested:
            result["chief_requested"] = True
        return result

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
        chief_requested = is_chief_query(health_issue)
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
            spec_name = specialty_info["specialty"]
            with ThreadPoolExecutor(max_workers=len(top_hospitals)) as pool:
                doctor_lists = list(
                    pool.map(
                        lambda h: self._lookup_doctors_for_hospital(
                            h["name"],
                            specialist_title,
                            city_hint,
                            specialty_name=spec_name,
                            website_hint=h.get("website", ""),
                        ),
                        top_hospitals,
                    )
                )
            for h, docs in zip(top_hospitals, doctor_lists):
                for doc in docs:
                    doc.pop("_official_hospital_name", None)
                amenity = h.get("amenity") or "hospital"
                category = "clinic" if amenity in ("clinic", "dentist") else "hospital"
                spec_label = specialty_info["specialty"].replace("_", " ").title()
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

        result = {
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
        if chief_requested:
            result["chief_requested"] = True
        return result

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
        chief_requested = is_chief_query(health_issue)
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

        result = {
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
        if chief_requested:
            result["chief_requested"] = True
        return result

    # ─── Markdown formatter ───────────────────────────────────────────────
    def format_facilities_as_markdown(self, result: dict) -> str:
        specialty_raw = result.get("specialty", "general")
        specialty = specialty_raw.replace("_", " ").title()
        specialist_title = result.get("specialist_title") or result.get(
            "recommended_specialist"
        ) or SPECIALTY_MAPPING.get(specialty_raw, {}).get(
            "specialist_title", "General Physician"
        )
        chief_requested = bool(result.get("chief_requested"))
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
            heading = (
                f"**Chief / Head {specialty} Doctors at {specific_hospital}**"
                if chief_requested
                else f"**{specialty} Doctors at {specific_hospital}**"
            )
            lines.extend([heading, ""])
            for i, f in enumerate(hospitals, 1):
                lines.extend(
                    self._format_facility_entry(i, f, specialist_title, chief_requested=chief_requested)
                )
        elif hospitals:
            lines.extend([
                f"**Recommended Specialist to Ask For:** {specialist_title} ({specialty})",
                "",
                "**Nearest Hospitals & Doctors**",
                "",
            ])
            for i, f in enumerate(hospitals, 1):
                lines.extend(
                    self._format_facility_entry(i, f, specialist_title, chief_requested=chief_requested)
                )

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
    def _format_doctor_display(doc: dict) -> str:
        name_part = f"[{doc['name']}]({doc['source_url']})" if doc.get("source_url") else doc["name"]
        meta_parts = [p for p in (doc.get("role"), doc.get("qualifications")) if p]
        if meta_parts:
            return f"{name_part} ({' — '.join(meta_parts)})"
        return name_part

    @classmethod
    def _format_facility_entry(
        cls,
        index: int,
        facility: dict,
        default_specialist: Optional[str],
        chief_requested: bool = False,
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
                if chief_requested:
                    chief_docs = [d for d in doctors if _role_seniority_rank(d.get("role")) <= 20]
                    other_docs = [d for d in doctors if _role_seniority_rank(d.get("role")) > 20]
                    if chief_docs:
                        chief_strs = [f"**{cls._format_doctor_display(d)}**" for d in chief_docs]
                        lines.append(
                            f"   - **Chief / Head of Department ({rec_spec}):** {', '.join(chief_strs)}"
                        )
                        if other_docs:
                            other_strs = [cls._format_doctor_display(d) for d in other_docs]
                            lines.append(
                                f"   - **Other {rec_spec} Specialists:** {', '.join(other_strs)}"
                            )
                    else:
                        doc_strs = [cls._format_doctor_display(d) for d in doctors]
                        lines.append(
                            f"   - **Doctors to Ask For ({rec_spec}):** {', '.join(doc_strs)}"
                        )
                else:
                    doc_strs = [cls._format_doctor_display(d) for d in doctors]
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
