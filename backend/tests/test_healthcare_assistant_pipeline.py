"""End-to-end tests for Nerve Healthcare Assistant upgrades.

Covers:
- Domain guardrail (medical questions allowed, non-medical queries politely refused)
- 1mg scraper extraction and structured output
- Web search fallback and local KB lexical fallback
- Facility finder (hospitals + pharmacies + doctors + location extraction)
- Full /api/v1/chat orchestration pipeline (with isolated test DB & mocked LLM)
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.database.connection import Base, get_db  # noqa: E402
from app.database.models import User  # noqa: E402
from app.dependencies import get_llm_service, get_settings, get_web_search_service  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import create_access_token  # noqa: E402
from app.services.domain_guardrail import check_medical_domain  # noqa: E402
from app.services.facility_finder_service import FacilityFinderService  # noqa: E402
from app.services.retrieval_service import RetrievalService  # noqa: E402
from app.services.scraper.medical_scraper import MedicalScraper  # noqa: E402
from app.services.web_search_service import WebSearchService  # noqa: E402


class TestDomainGuardrailAndExtraction(unittest.TestCase):
    def test_medical_queries_allowed(self):
        medical_queries = [
            "what is the use of an Inderal 650 tablet",
            "I have a shoulder pain or leg pain",
            "Dolo 650 side effects",
            "Find nearest hospitals and pharmacies for chest pain",
            "What are the symptoms of diabetes?",
        ]
        for q in medical_queries:
            res = check_medical_domain(q)
            self.assertTrue(res["is_medical"], f"Expected medical=True for {q!r}: {res}")

    def test_non_medical_queries_rejected(self):
        off_topic = [
            "what is a car",
            "what is the time now",
            "write a python script to sort numbers",
            "who won the cricket match yesterday",
            "what is the weather in Tokyo",
        ]
        for q in off_topic:
            res = check_medical_domain(q)
            self.assertFalse(res["is_medical"], f"Expected medical=False for {q!r}: {res}")
            self.assertTrue(res["refusal_message"])
            self.assertIn("healthcare assistant", res["refusal_message"].lower())

    def test_scraper_drug_name_extraction(self):
        scraper = MedicalScraper()
        try:
            self.assertEqual(scraper._extract_drug_name("what is the use of an Inderal 650 tablet").lower(), "inderal 650")
            self.assertEqual(scraper._extract_drug_name("Dolo 650 tablet side effects").lower(), "dolo 650")
            self.assertEqual(scraper._extract_drug_name("paracetamol uses").lower(), "paracetamol")
        finally:
            scraper.close()

    def test_facility_location_extraction(self):
        self.assertEqual(
            FacilityFinderService.extract_location_from_query("Find nearest hospital in Chennai"),
            "Chennai",
        )
        self.assertEqual(
            FacilityFinderService.extract_location_from_query("I have shoulder pain near Velachery"),
            "Velachery",
        )
        self.assertEqual(
            FacilityFinderService.extract_location_from_query("I have pain in my shoulder"),
            "",
        )
        self.assertEqual(
            FacilityFinderService.extract_location_from_query(
                "Find me a neurology doctor in Ramakrishna Hospital, Coimbatore."
            ),
            "Coimbatore",
        )

    def test_hospital_extraction_and_allcaps_doctor_parsing(self):
        self.assertEqual(
            FacilityFinderService.extract_hospital_from_query(
                "Find me a neurology doctor in Ramakrishna Hospital, Coimbatore."
            ),
            ("Ramakrishna Hospital", "Coimbatore"),
        )
        self.assertEqual(
            FacilityFinderService.extract_hospital_from_query("Find nearest neurology hospital"),
            ("", ""),
        )
        parsed = FacilityFinderService._extract_doctor_names(
            "Dr. K. ASOKAN MD, DM; Dr. N. VEDHANAYAGAM MBBS, DNB; Dr.K.  ARUNADEVI MBBS, DM Neurology",
            ["ramakrishna"],
        )
        self.assertEqual(
            parsed,
            ["Dr. K. Asokan", "Dr. N. Vedhanayagam", "Dr. K. Arunadevi"],
        )

    def test_explicit_hospital_overrides_unrelated_gps_coords(self):
        ff = FacilityFinderService()
        try:
            mock_resolved = {
                "name": "Ramakrishna Hospital",
                "latitude": 11.0207,
                "longitude": 76.9724,
                "address": "100 Feet Road, Siddhapudur, Coimbatore, 641044",
                "city": "Coimbatore",
                "phone": "",
                "opening_hours": "",
                "emergency": False,
                "amenity": "hospital",
                "distance_km": 131.6,
            }
            mock_docs = [
                {"name": "Dr. K. Asokan", "specialty": "Neurologist", "source_url": "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/"},
                {"name": "Dr. N. Vedhanayagam", "specialty": "Neurologist", "source_url": "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/"},
                {"name": "Dr. K. Arunadevi", "specialty": "Neurologist", "source_url": "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/"},
            ]
            with patch.object(ff, "_resolve_named_hospital", return_value=mock_resolved), \
                 patch.object(ff, "_enrich_osm_tags", return_value=mock_resolved), \
                 patch.object(ff, "_lookup_doctors_for_hospital", return_value=mock_docs), \
                 patch.object(ff, "_overpass_query", side_effect=AssertionError("Overpass must not run for named hospital")):
                res = ff.find_facilities(
                    "Find me a neurology doctor in Ramakrishna Hospital, Coimbatore.",
                    location="",
                    latitude=11.223756,
                    longitude=78.163118,
                )
            self.assertEqual(res["specific_hospital"], "Ramakrishna Hospital")
            self.assertEqual(len(res["facilities"]), 1)
            self.assertEqual(
                [d["name"] for d in res["facilities"][0]["doctors"]],
                ["Dr. K. Asokan", "Dr. N. Vedhanayagam", "Dr. K. Arunadevi"],
            )
        finally:
            ff.close()

    def test_radiology_chief_hod_and_query_variants(self):
        ff = FacilityFinderService()
        try:
            rad_spec = ff.map_health_issue_to_specialty(
                "Find me a radiology doctor in Ganga Hospital, Coimbatore."
            )
            self.assertEqual(rad_spec["specialty"], "radiology")
            self.assertEqual(rad_spec["specialist_title"], "Radiologist")
            self.assertEqual(
                FacilityFinderService.extract_hospital_from_query(
                    "Find me a radiology doctor in Ganga Hospital, Coimbatore."
                ),
                ("Ganga Hospital", "Coimbatore"),
            )
            self.assertEqual(
                FacilityFinderService.extract_hospital_from_query(
                    "Need an orthopedic doctor in Ganga Hospital"
                ),
                ("Ganga Hospital", ""),
            )
            self.assertTrue(
                FacilityFinderService.is_chief_query(
                    "Who is the chief neurology doctor in Ramakrishna Hospital, Coimbatore?"
                )
            )
            self.assertTrue(
                FacilityFinderService.is_chief_query(
                    "Head of neuro department at Sri Ramakrishna Hospital"
                )
            )
            self.assertFalse(
                FacilityFinderService.is_chief_query("I have a severe headache")
            )
        finally:
            ff.close()

    def test_has_facility_intent_covers_specialist_and_hod_variants(self):
        from app.api.routes import _has_facility_intent
        for q in (
            "Find me a radiology doctor in Ganga Hospital, Coimbatore.",
            "Who is the chief neurology doctor in Ramakrishna Hospital, Coimbatore?",
            "Head of neurology at Sri Ramakrishna Hospital",
            "Chief cardiologist in Apollo Hospital",
            "Need a radiologist near me",
        ):
            self.assertTrue(_has_facility_intent(q), f"Expected True for {q!r}")

    def test_local_kb_lexical_fallback_finds_diabetes(self):
        dummy_embedder = MagicMock()
        dummy_embedder.embed.side_effect = RuntimeError("embeddings offline")
        tmp_dir = tempfile.mkdtemp()
        settings = Settings(CHROMA_PERSIST_DIR=tmp_dir, COLLECTION_NAME="test_kb_fallback")
        svc = RetrievalService(settings, dummy_embedder)
        hits = svc.query("What are the symptoms of diabetes?", min_score=0.45)
        self.assertTrue(len(hits) > 0)
        self.assertTrue(any("diabetes" in h["title"].lower() for h in hits))


class TestChatEndpointPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_db_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls.tmp_db_file.close()
        cls.engine = create_engine(
            f"sqlite:///{cls.tmp_db_file.name}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        db = cls.TestingSessionLocal()
        try:
            cls.user = User(
                email="patient@example.com",
                username="patient1",
                hashed_password="test-hash-not-used-for-jwt",
                full_name="Patient One",
            )
            db.add(cls.user)
            db.commit()
            db.refresh(cls.user)
            cls.token = create_access_token({"sub": cls.user.email})
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()
        if os.path.exists(cls.tmp_db_file.name):
            os.unlink(cls.tmp_db_file.name)

    def setUp(self):
        def override_get_db():
            db = self.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        self.captured_messages = []
        self.mock_llm = MagicMock()
        self.mock_llm.system_prompt = (
            "You are Nerve Healthcare Assistant.\nDisclaimer: {disclaimer}"
        )
        self.mock_llm.client = None
        self.mock_llm._model_candidates.return_value = ["openrouter/free"]

        dummy_embedder = MagicMock()
        dummy_embedder.embed.side_effect = RuntimeError("no embeddings in test")
        tmp_chroma = tempfile.mkdtemp()
        test_settings = Settings(
            CHROMA_PERSIST_DIR=tmp_chroma,
            ENABLE_WEB_SEARCH=True,
            ENABLE_SCRAPER=True,
            MISTRAL_API_KEY="test-key",
        )
        self.mock_llm.retrieval_service = RetrievalService(test_settings, dummy_embedder)

        def fake_complete_chat(messages):
            self.captured_messages.append(messages)
            return "Here is the helpful medical information you requested."

        self.mock_llm.complete_chat.side_effect = fake_complete_chat

        self.mock_web = MagicMock(spec=WebSearchService)
        self.mock_web.search.return_value = [
            {
                "title": "MedlinePlus: Shoulder Pain",
                "url": "https://medlineplus.gov/shoulderinjuriesanddisorders.html",
                "content": "Shoulder pain can result from rotator cuff strain, tendonitis, or arthritis.",
                "relevance_score": 0.85,
                "source": "web_search",
            }
        ]

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_llm_service] = lambda: self.mock_llm
        app.dependency_overrides[get_settings] = lambda: test_settings
        app.dependency_overrides[get_web_search_service] = lambda: self.mock_web
        self.client = TestClient(app)
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_non_medical_question_short_circuits_with_guardrail(self):
        resp = self.client.post(
            "/api/v1/chat",
            json={"message": "what is a car"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("healthcare assistant", data["reply"].lower())
        self.assertEqual(len(self.captured_messages), 0)
        self.mock_web.search.assert_not_called()

    def test_tablet_query_injects_1mg_context_into_llm_prompt(self):
        fake_1mg = [
            {
                "title": "1mg: IndERAL 40 Tablet",
                "url": "https://www.1mg.com/drugs/inderal-40-tablet-342626",
                "content": "Composition: Propranolol (40mg) | Uses: Angina, Migraine, Hypertension | Side Effects: Nausea, Fatigue",
                "relevance_score": 0.95,
                "source": "1mg",
            }
        ]
        with patch("app.services.scraper.medical_scraper.MedicalScraper.get_structured_info", return_value=fake_1mg):
            resp = self.client.post(
                "/api/v1/chat",
                json={"message": "what is the use of an Inderal 650 tablet"},
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(self.captured_messages), 1)
        system_msg = self.captured_messages[0][0]["content"]
        self.assertIn("1mg by Tata medication database context", system_msg)
        self.assertIn("IndERAL 40 Tablet", system_msg)
        titles = [s["title"] for s in resp.json()["sources"]]
        self.assertIn("1mg: IndERAL 40 Tablet", titles)

    def test_symptom_query_triggers_web_search_fallback(self):
        resp = self.client.post(
            "/api/v1/chat",
            json={"message": "I have a shoulder pain or leg pain"},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.mock_web.search.assert_called_once()
        system_msg = self.captured_messages[0][0]["content"]
        self.assertIn("Medical web search context", system_msg)
        self.assertIn("Shoulder Pain", system_msg)

    def test_emergency_facility_query_returns_hospitals_doctors_and_pharmacies(self):
        fake_result = {
            "specialty": "cardiology",
            "specialist_title": "Cardiologist",
            "recommended_specialist": "Cardiologist",
            "facility_types": ["Cardiology Hospital"],
            "search_url": "https://www.google.com/maps/search/cardiology",
            "latitude": 13.0827,
            "longitude": 80.2707,
            "resolved_location": True,
            "facilities": [
                {
                    "name": "Apollo Hospital",
                    "category": "hospital",
                    "facility_type": "Cardiology Hospital",
                    "recommended_specialist": "Cardiologist",
                    "doctors": [
                        {
                            "name": "Dr. Arun Kumar",
                            "specialty": "Cardiologist",
                            "source_url": "https://example.com/dr-arun",
                        }
                    ],
                    "address": "Greams Road, Chennai",
                    "distance_km": 1.2,
                    "maps_url": "https://www.google.com/maps/dir/?api=1&destination=Apollo",
                    "source": "openstreetmap",
                },
                {
                    "name": "Apollo Pharmacy",
                    "category": "pharmacy",
                    "facility_type": "24/7 Pharmacy",
                    "opening_hours": "24/7",
                    "address": "Greams Road, Chennai",
                    "distance_km": 0.4,
                    "maps_url": "https://www.google.com/maps/dir/?api=1&destination=Pharmacy",
                    "source": "openstreetmap",
                },
            ],
        }
        with patch.object(FacilityFinderService, "find_facilities", return_value=fake_result):
            resp = self.client.post(
                "/api/v1/chat",
                json={
                    "message": "Find nearest hospitals and pharmacies for chest pain in Chennai",
                    "latitude": 13.0827,
                    "longitude": 80.2707,
                },
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("Dr. Arun Kumar", data["reply"])
        self.assertIn("Apollo Pharmacy", data["reply"])
        self.assertIsNotNone(data["facility_data"])
        categories = {f["category"] for f in data["facility_data"]["facilities"]}
        self.assertEqual(categories, {"hospital", "pharmacy"})

    def test_chief_named_hospital_chat_surfaces_role_and_official_source(self):
        fake_result = {
            "specialty": "neurology",
            "specialist_title": "Neurologist",
            "recommended_specialist": "Neurologist",
            "specific_hospital": "Ramakrishna Hospital",
            "chief_requested": True,
            "facility_types": ["Neurology Department"],
            "search_url": "https://www.google.com/maps/search/Ramakrishna+Hospital+Coimbatore",
            "latitude": 11.0207,
            "longitude": 76.9724,
            "resolved_location": True,
            "facilities": [
                {
                    "name": "Ramakrishna Hospital",
                    "category": "hospital",
                    "facility_type": "Neurology Department",
                    "recommended_specialist": "Neurologist",
                    "doctors": [
                        {
                            "name": "Dr. K. Asokan",
                            "specialty": "Neurologist",
                            "role": "HOD & Chief Neurologist",
                            "qualifications": "MD, DM (Neuro), FCCP",
                            "source_url": "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/",
                        },
                        {
                            "name": "Dr. N. Vedhanayagam",
                            "specialty": "Neurologist",
                            "role": "Consultant Neurologist",
                            "qualifications": "MBBS, DNB",
                            "source_url": "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/",
                        },
                    ],
                    "address": "100 Feet Road, Siddhapudur, Coimbatore, 641044",
                    "distance_km": 131.9,
                    "maps_url": "https://www.google.com/maps/dir/?api=1&destination=Ramakrishna+Hospital",
                    "source": "openstreetmap",
                }
            ],
        }
        with patch.object(FacilityFinderService, "find_facilities", return_value=fake_result):
            resp = self.client.post(
                "/api/v1/chat",
                json={
                    "message": "Who is the chief neurology doctor in Ramakrishna Hospital, Coimbatore?",
                    "latitude": 11.2237,
                    "longitude": 78.1631,
                },
                headers=self.headers,
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("HOD & Chief Neurologist", data["reply"])
        self.assertIn("Dr. K. Asokan", data["reply"])
        self.assertTrue(data["facility_data"]["chief_requested"])
        self.mock_web.search.assert_not_called()
        urls = [s.get("url") for s in (data.get("sources") or [])]
        self.assertIn(
            "https://www.sriramakrishnahospital.com/doctors/best-neurologists-in-coimbatore/",
            urls,
        )


if __name__ == "__main__":
    unittest.main()
