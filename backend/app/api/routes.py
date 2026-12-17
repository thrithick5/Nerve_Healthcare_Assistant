from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query, Header
from sqlalchemy.orm import Session
from typing import Optional
from fastapi.responses import JSONResponse
import os
import json
import ast
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from app.models.schemas import (
    ChatRequest, ChatResponse, ResetResponse, HealthResponse, Source,
    IngestResponse, RegisterRequest, LoginRequest, AuthResponse,
    UserResponse, ConversationSummary, ConversationDetail,
    UserSettingsUpdate, ConversationRename, SearchRequest,
    GoogleAuthRequest, FacilityRequest, FacilityResponse, FacilityItem,
)
from app.services.llm_service import LLMService
from app.services.ingestion_service import IngestionService
from app.services.auth_service import (
    authenticate_user, create_user, get_user_by_email,
    get_user_by_username, create_access_token, get_user_from_token,
    google_auth,
)
from app.services.chat_history_service import ChatHistoryService
from app.core.config import Settings
from app.dependencies import (
    get_settings, get_llm_service, get_ingestion_service,
    get_file_processor, get_facility_finder, get_web_search_service,
)
from app.database.connection import check_database_reachable, get_db
from app.database.models import ConversationFile
from app.services.domain_guardrail import check_medical_domain
from app.services.file_processor import FileProcessor
from app.services.facility_finder_service import FacilityFinderService
from app.services.web_search_service import WebSearchService
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)

_MEDICATION_QUERY_RE = re.compile(
    r"\b(?:medicine|medicines|medication|medications|drug|drugs|tablet|tablets|"
    r"tab|tabs|pill|pills|capsule|capsules|cap|caps|syrup|syrups|drops|ointment|"
    r"cream|gel|inhaler|injection|dosage|dose|side\s+effects?|adverse\s+effects?|"
    r"uses?\s+of|use\s+of|composition|substitute|substitutes|alternative|"
    r"alternatives|generic|overdose|contraindication|contraindications|"
    r"inderal|dolo|crocin|paracetamol|acetaminophen|ibuprofen|aspirin|"
    r"metformin|amoxicillin|azithromycin|omeprazole|propranolol|atorvastatin|"
    r"cetirizine|combiflam|calpol|augmentin|azithral|allegra|montair|"
    r"ecosprin|telma|atorva|pan\s*-?\s*d|rantac)\b"
    r"|\b\d{1,4}\s?(?:mg|mcg|ml|gm|iu)\b",
    re.IGNORECASE,
)

_FACILITY_TRIGGER_WORDS = (
    "hospital", "hospitals", "clinic", "clinics", "nearest", "nearby",
    "near me", "around me", "closest", "doctor", "doctors", "pharmacy",
    "pharmacies", "medical store", "chemist", "find me", "emergency",
    "care center", "specialist", "where to go", "which doctor",
    "ambulance", "urgent care", "chief", "hod", "head of",
    "cardiologist", "neurologist", "radiologist", "orthopedist",
    "orthopedic", "dermatologist", "gynecologist", "pediatrician",
    "oncologist", "urologist", "nephrologist", "gastroenterologist",
    "pulmonologist", "psychiatrist", "endocrinologist", "neurosurgeon",
    "surgeon",
)


def _is_medication_query(text: str) -> bool:
    return bool(_MEDICATION_QUERY_RE.search(text or ""))


def _has_facility_intent(text: str) -> bool:
    lowered = (text or "").lower()
    if any(w in lowered for w in _FACILITY_TRIGGER_WORDS):
        return True
    hosp, _ = FacilityFinderService.extract_hospital_from_query(text or "")
    return bool(hosp)

router = APIRouter()


def get_current_user(token: str, db: Session):
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


def extract_token(authorization: str) -> str:
    if not authorization:
        return ""
    if authorization.startswith("Bearer "):
        return authorization[7:]
    return authorization


# ─── AUTH ROUTES ───────────────────────────────────────────────────────────
@router.post("/auth/register", response_model=AuthResponse)
async def register(request: RegisterRequest, db: Session = Depends(get_db)):
    if get_user_by_email(db, request.email):
        raise HTTPException(status_code=400, detail="Email already registered")
    if get_user_by_username(db, request.username):
        raise HTTPException(status_code=400, detail="Username already taken")

    user = create_user(db, request.email, request.username, request.password, request.full_name)
    token = create_access_token({"sub": user.email})
    return AuthResponse(
        access_token=token,
        user={
            "id": user.id,
            "email": user.email,
            "username": user.username,
            "full_name": user.full_name,
            "created_at": str(user.created_at),
        },
    )


@router.post("/auth/login", response_model=AuthResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    user = authenticate_user(db, request.email, request.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token({"sub": user.email})
    return AuthResponse(
        access_token=token,
        user={
            "id": user.id,
            "email": user.email,
            "username": user.username,
            "full_name": user.full_name,
            "created_at": str(user.created_at),
        },
    )


@router.post("/auth/google", response_model=AuthResponse)
async def google_login(request: GoogleAuthRequest, db: Session = Depends(get_db)):
    result = google_auth(db, request.credential)
    if not result:
        raise HTTPException(status_code=401, detail="Invalid Google token")
    user, token = result
    return AuthResponse(
        access_token=token,
        user={
            "id": user.id,
            "email": user.email,
            "username": user.username,
            "full_name": user.full_name,
            "created_at": str(user.created_at),
        },
    )


@router.get("/auth/me", response_model=UserResponse)
async def get_current_user_info(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    if not authorization:
        raise HTTPException(status_code=401, detail="No token provided")
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return UserResponse(
        id=user.id,
        email=user.email,
        username=user.username,
        full_name=user.full_name,
        created_at=user.created_at,
    )


# ─── CONVERSATION ROUTES ───────────────────────────────────────────────────
@router.get("/conversations")
async def list_conversations(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    conversations = chat_service.get_user_conversations(user.id)
    return [
        {
            "id": conv.id,
            "title": conv.title,
            "created_at": str(conv.created_at),
            "updated_at": str(conv.updated_at),
            "message_count": len(conv.messages),
        }
        for conv in conversations
    ]


@router.post("/conversations")
async def create_conversation(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    conv = chat_service.create_conversation(user.id)
    return {"id": conv.id, "title": conv.title, "created_at": str(conv.created_at)}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: int, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    conv = chat_service.get_conversation(conversation_id, user.id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    messages = chat_service.get_conversation_messages(conversation_id, user.id)
    msg_list = []
    for m in messages:
        msg_dict = {"role": m.role, "content": m.content, "created_at": str(m.created_at)}
        if m.sources:
            try:
                msg_dict["sources"] = json.loads(m.sources)
            except Exception:
                try:
                    msg_dict["sources"] = ast.literal_eval(m.sources)
                except Exception:
                    msg_dict["sources"] = None
        msg_list.append(msg_dict)

    return {
        "id": conv.id,
        "title": conv.title,
        "created_at": str(conv.created_at),
        "messages": msg_list,
    }


@router.put("/conversations/{conversation_id}/title")
async def rename_conversation(conversation_id: int, request: ConversationRename, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    success = chat_service.update_conversation_title(conversation_id, user.id, request.title)
    if not success:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"message": "Title updated"}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: int, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    success = chat_service.delete_conversation(conversation_id, user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"message": "Conversation deleted"}


@router.get("/conversations/search/{query}")
async def search_conversations(query: str, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    conversations = chat_service.search_conversations(user.id, query)
    return [
        {"id": conv.id, "title": conv.title, "updated_at": str(conv.updated_at)}
        for conv in conversations
    ]


# ─── FILE UPLOAD ROUTE ─────────────────────────────────────────────────────
@router.post("/upload")
async def upload_file(
    authorization: str = Header(default=""),
    file: Optional[UploadFile] = None,
    title: Optional[str] = None,
    file_processor: FileProcessor = Depends(get_file_processor),
    db: Session = Depends(get_db),
):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    if not file:
        raise HTTPException(status_code=400, detail="No file uploaded")

    if not title:
        title = file.filename.rsplit('.', 1)[0] if '.' in file.filename else file.filename

    os.makedirs("temp_uploads", exist_ok=True)
    file_path = f"temp_uploads/{file.filename}"

    try:
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)

        result = file_processor.process_file(file_path, title)
        return {
            "success": result.get("success", False),
            "message": result.get("message", ""),
            "chunks": result.get("chunks", 0),
            "source": result.get("source", ""),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing file: {str(e)}")
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)

def _should_scrape_1mg(text: str, kb_sources: list[dict]) -> bool:
    if _is_medication_query(text):
        return True
    # Catch brand-name tablet questions phrased as "what is <Brand>?" when not in KB
    if not kb_sources and not _has_facility_intent(text):
        if re.search(r"\b(?:what\s+is|tell\s+me\s+about|info(?:rmation)?\s+(?:on|about)|uses?\s+for)\b", text, re.IGNORECASE):
            if not re.search(r"\b(?:pain|ache|fever|cough|cold|flu|cancer|diabetes|stroke|heart\s+attack|symptom)\b", text, re.IGNORECASE):
                return True
    return False


def _gather_medical_context(
    message: str,
    llm_service: LLMService,
    settings: Settings,
    web_search_service: WebSearchService,
) -> tuple[list[dict], list[str]]:
    """Retrieve KB chunks, 1mg drug info, and web search fallback cleanly."""
    sources: list[dict] = []
    context_sections: list[str] = []

    kb_min_rel = getattr(settings, "RAG_MIN_RELEVANCE", 0.45)
    kb_sources = llm_service.retrieval_service.query(message, min_score=kb_min_rel)
    if kb_sources:
        sources.extend(kb_sources)
        kb_parts = [f"Source: {s['title']}\n{s['content']}" for s in kb_sources]
        context_sections.append("Relevant medical knowledge base context:\n" + "\n\n".join(kb_parts))

    run_scraper = bool(settings.ENABLE_SCRAPER and _should_scrape_1mg(message, kb_sources))
    top_kb_score = max((s.get("relevance_score", 0.0) for s in kb_sources), default=0.0)
    is_drug_q = _is_medication_query(message)
    need_web_search = bool(
        getattr(settings, "ENABLE_WEB_SEARCH", True)
        and (not kb_sources or top_kb_score < 0.78 or is_drug_q)
    )

    def _run_1mg() -> list[dict]:
        from app.services.scraper.medical_scraper import MedicalScraper
        scraper = MedicalScraper()
        try:
            return scraper.get_structured_info(message)
        except Exception as exc:  # noqa: BLE001
            logger.warning("1mg scraper failed: %s", exc)
            return []
        finally:
            scraper.close()

    def _run_web() -> list[dict]:
        try:
            max_res = getattr(settings, "WEB_SEARCH_MAX_RESULTS", 4)
            return web_search_service.search(message, max_results=max_res, is_drug_query=is_drug_q)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Web search failed: %s", exc)
            return []

    scraper_sources: list[dict] = []
    web_sources: list[dict] = []

    if run_scraper and need_web_search:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_1mg = pool.submit(_run_1mg)
            f_web = pool.submit(_run_web)
            scraper_sources = f_1mg.result()
            web_sources = f_web.result()
    elif run_scraper:
        scraper_sources = _run_1mg()
    elif need_web_search:
        web_sources = _run_web()

    if scraper_sources:
        sources.extend(scraper_sources)
        mg_parts = [
            f"Source: {s['title']} ({s.get('url', 'https://www.1mg.com')})\n{s['content']}"
            for s in scraper_sources
        ]
        context_sections.append("1mg by Tata medication database context:\n" + "\n\n".join(mg_parts))

    if web_sources:
        seen_urls = {s.get("url") for s in sources if s.get("url")}
        unique_web = [w for w in web_sources if not w.get("url") or w["url"] not in seen_urls]
        if unique_web:
            sources.extend(unique_web)
            web_parts = [
                f"Source: {s['title']} ({s.get('url', '')})\n{s['content']}"
                for s in unique_web
            ]
            context_sections.append("Medical web search context:\n" + "\n\n".join(web_parts))

    return sources, context_sections


def _run_facility_lookup(
    health_issue: str,
    location: str,
    latitude: float | None,
    longitude: float | None,
    hospital_name: str = "",
) -> tuple[dict | None, str]:
    """Query nearest specialty hospitals (with doctor lookup) and pharmacies."""
    ff = FacilityFinderService()
    try:
        resolved_loc = (location or "").strip() or FacilityFinderService.extract_location_from_query(health_issue)
        facility_result = ff.find_facilities(
            health_issue,
            resolved_loc,
            latitude=latitude,
            longitude=longitude,
            include_pharmacies=True,
            hospital_name=hospital_name,
        )
        facility_md = ff.format_facilities_as_markdown(facility_result)
        facility_data = {
            "specialty": facility_result["specialty"],
            "recommended_specialist": facility_result.get("recommended_specialist"),
            "specific_hospital": facility_result.get("specific_hospital"),
            "chief_requested": facility_result.get("chief_requested", False),
            "facility_types": facility_result["facility_types"],
            "search_url": facility_result["search_url"],
            "facilities": facility_result["facilities"],
            "latitude": facility_result.get("latitude"),
            "longitude": facility_result.get("longitude"),
            "resolved_location": facility_result.get("resolved_location", False),
        }
        return facility_data, facility_md
    finally:
        ff.close()


# ─── CHAT ROUTE ───────────────────────────────────────────────────────────
@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    authorization: str = Header(default=""),
    llm_service: LLMService = Depends(get_llm_service),
    settings: Settings = Depends(get_settings),
    web_search_service: WebSearchService = Depends(get_web_search_service),
    db: Session = Depends(get_db),
):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)

    if request.conversation_id:
        conv = chat_service.get_conversation(request.conversation_id, user.id)
        if not conv:
            conv = chat_service.create_conversation(user.id)
    else:
        conv = chat_service.create_conversation(user.id)

    chat_service.add_message(conv.id, "user", request.message)

    if request.file_sources:
        for src in request.file_sources:
            existing = db.query(ConversationFile).filter(
                ConversationFile.conversation_id == conv.id,
                ConversationFile.source == src
            ).first()
            if not existing:
                cf = ConversationFile(
                    conversation_id=conv.id,
                    filename=src.split(":", 1)[1] if ":" in src else src,
                    source=src,
                    ocr_text="",
                )
                db.add(cf)
        db.commit()

    file_contexts = db.query(ConversationFile).filter(
        ConversationFile.conversation_id == conv.id
    ).all()

    history = chat_service.get_history_for_llm(conv.id)

    # Enforce healthcare-only domain boundary before running RAG/scraper/web-search
    if not request.file_sources:
        guardrail = await run_in_threadpool(
            check_medical_domain,
            request.message,
            history,
            llm_service.client,
            llm_service._model_candidates()[0] if llm_service.client else None,
        )
        if not guardrail.get("is_medical", True):
            refusal_reply = guardrail.get("refusal_message") or (
                "I am Nerve, a dedicated healthcare assistant, so I can only answer "
                "questions related to health, medicine, medications, and wellness."
            )
            chat_service.add_message(conv.id, "assistant", refusal_reply, "")
            return ChatResponse(
                reply=refusal_reply,
                conversation_id=conv.id,
                disclaimer=settings.HEALTH_DISCLAIMER,
                sources=None,
                title=conv.title,
            )

    system_prompt = llm_service.system_prompt.replace("{disclaimer}", settings.HEALTH_DISCLAIMER)
    sources = []
    facility_data = None
    pre_facility_md = ""
    req_lat = request.latitude
    req_lng = request.longitude

    if request.file_sources:
        file_chunks_total = 0
        file_context_parts = []
        for fc in file_contexts:
            if fc.source not in request.file_sources:
                continue
            file_chunks = llm_service.retrieval_service.query_by_source(fc.source)
            if file_chunks:
                chunk_texts = "\n".join(c["content"] for c in file_chunks)
                file_chunks_total += len(chunk_texts)
                if len(chunk_texts.strip()) > 50:
                    file_context_parts.append(f"Uploaded file ({fc.filename}):\n{chunk_texts}")
                    sources.append({
                        "title": f"Uploaded File: {fc.filename}",
                        "content": chunk_texts[:200] + "...",
                        "relevance_score": 1.0,
                        "source": fc.source,
                    })
        if file_context_parts:
            system_prompt += "\n\nUploaded file context:\n" + "\n\n".join(file_context_parts)
        if file_chunks_total <= 50:
            system_prompt += "\n\nNOTE: The uploaded file OCR produced no readable text. The image could not be interpreted."
    else:
        if _has_facility_intent(request.message):
            try:
                facility_data, pre_facility_md = await run_in_threadpool(
                    _run_facility_lookup, request.message, "", req_lat, req_lng
                )
            except Exception as e:
                logger.error("pre-LLM facility lookup failed: %s", e, exc_info=True)

        # Skip redundant web search for specific-hospital doctor lookups that already resolved;
        # still gather medical context for symptom/condition + general care queries.
        is_specific_hosp_lookup = bool(facility_data and facility_data.get("specific_hospital"))
        if not is_specific_hosp_lookup:
            sources, context_sections = await run_in_threadpool(
                _gather_medical_context,
                request.message,
                llm_service,
                settings,
                web_search_service,
            )
            if context_sections:
                system_prompt += "\n\n" + "\n\n".join(context_sections)

        if facility_data and pre_facility_md:
            # Surface official hospital doctor source links in sources list too
            for fac in facility_data.get("facilities") or []:
                for doc in fac.get("doctors") or []:
                    src_url = doc.get("source_url")
                    if src_url and not any(s.get("url") == src_url for s in sources):
                        sources.append({
                            "title": f"{fac.get('name', 'Hospital')} — {doc.get('specialty', 'Department')}",
                            "url": src_url,
                            "content": f"Verified doctor listing from official hospital/medical page ({doc.get('name', '')}).",
                            "relevance_score": 0.98,
                            "source": "hospital_website",
                        })
                        break
            system_prompt += (
                "\n\nVerified Facility & Doctor Lookup Context (ALREADY COMPLETED):\n"
                "- Write ONLY a crisp 1-2 sentence direct answer naming the exact hospital and verified doctors "
                "(highlighting the Chief/HOD doctor first if asked, including their role/qualifications when listed).\n"
                "- Do NOT repeat the street address, distance, or Google Maps URLs in your intro sentences because the "
                "structured directory block below already displays them.\n"
                "- Do NOT say 'Let me search' and do NOT output a ```facility_finder``` JSON block.\n\n"
                + pre_facility_md
            )

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(history)

    # Route all chat completions through LLMService.complete_chat so OpenRouter
    # SDK calls, retries, logging, and free-model fallbacks live in one place.
    from app.services.mistral_resilience import (
        is_auth_error,
        is_retryable_mistral_error,
        is_tier_error,
        user_facing_message,
    )

    try:
        reply = await run_in_threadpool(lambda: llm_service.complete_chat(messages))
    except Exception as e:  # noqa: BLE001 - must classify any SDK error
        if is_auth_error(e):
            raise HTTPException(status_code=502, detail=user_facing_message(e))
        if is_tier_error(e) or is_retryable_mistral_error(e):
            raise HTTPException(status_code=503, detail=user_facing_message(e))
        raise HTTPException(status_code=502, detail=user_facing_message(e))

    # Strip any facility_finder block emitted by the LLM
    facility_match = re.search(
        r"```\s*facility_finder\s*\n?\s*(\{.*?\})\s*\n?\s*```",
        reply,
        re.DOTALL | re.IGNORECASE,
    )
    if facility_data is not None:
        if facility_match:
            reply = re.sub(
                r"```\s*facility_finder\s*\n?\s*\{.*?\}\s*\n?\s*```",
                "",
                reply,
                flags=re.DOTALL | re.IGNORECASE,
            ).strip()
        if pre_facility_md:
            reply = f"{reply}\n\n{pre_facility_md}" if reply else pre_facility_md
    elif facility_match:
        try:
            raw_json = facility_match.group(1).strip()
            facility_params = json.loads(raw_json)
            health_issue = facility_params.get("health_issue", "").strip() or request.message
            location = facility_params.get("location", "").strip()
            hosp_name = facility_params.get("hospital_name", "").strip()
            facility_data, facility_md = await run_in_threadpool(
                _run_facility_lookup, health_issue, location, req_lat, req_lng, hosp_name
            )
            reply = re.sub(
                r"```\s*facility_finder\s*\n?\s*\{.*?\}\s*\n?\s*```",
                "",
                reply,
                flags=re.DOTALL | re.IGNORECASE,
            ).strip()
            reply = f"{reply}\n\n{facility_md}" if reply else facility_md
        except Exception as e:
            logger.error("facility_finder regex processing failed: %s", e, exc_info=True)

    sources_str = json.dumps(sources) if sources else ""
    chat_service.add_message(conv.id, "assistant", reply, sources_str)

    parsed_sources = []
    if sources:
        for s in sources:
            try:
                parsed_sources.append(Source(**s))
            except Exception:
                pass

    response_data = {
        "reply": reply,
        "conversation_id": conv.id,
        "disclaimer": settings.HEALTH_DISCLAIMER,
        "sources": parsed_sources if parsed_sources else None,
        "title": conv.title,
    }
    if facility_data:
        response_data["facility_data"] = facility_data
    return ChatResponse(**response_data)


# ─── RESET ROUTE ──────────────────────────────────────────────────────────
@router.post("/reset", response_model=ResetResponse)
async def reset_conversation(
    conversation_id: int,
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    token = extract_token(authorization)
    user = get_user_from_token(db, token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    chat_service = ChatHistoryService(db)
    conv = chat_service.get_conversation(conversation_id, user.id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    for msg in conv.messages:
        db.delete(msg)
    db.commit()

    return ResetResponse(message="Conversation reset", conversation_id=conv.id)


# ─── HEALTH / INGEST / STATS ──────────────────────────────────────────────
@router.get("/health", response_model=HealthResponse)
async def health_check(settings: Settings = Depends(get_settings)):
    # Always report healthy so Render does not restart-loop the service while
    # the database is down; the DB's real state is exposed in `database`.
    reachable = await run_in_threadpool(check_database_reachable)
    return HealthResponse(
        status="healthy",
        version=settings.APP_VERSION,
        database="up" if reachable else "down",
    )


@router.post("/ingest", response_model=IngestResponse)
async def ingest_documents(
    directory: str = "data/medical_knowledge",
    ingestion_service: IngestionService = Depends(get_ingestion_service),
):
    import os
    if not os.path.isdir(directory):
        return IngestResponse(success=False, message=f"Directory not found: {directory}", chunks_ingested=0)
    chunks = ingestion_service.ingest_directory(directory)
    stats = ingestion_service.get_collection_stats()
    return IngestResponse(success=True, message=f"Ingested {chunks} chunks", chunks_ingested=chunks, total_chunks=stats["total_chunks"])


@router.get("/stats", response_model=dict)
async def get_stats(ingestion_service: IngestionService = Depends(get_ingestion_service)):
    return ingestion_service.get_collection_stats()


@router.post("/search-medical")
async def search_medical(query: str, db: Session = Depends(get_db)):
    from app.services.scraper import MedicalScraper
    scraper = MedicalScraper()
    try:
        result = scraper.scrape_medical_info(query)
        return {"query": query, "results": result}
    finally:
        scraper.close()


# ─── FACILITY FINDER ROUTE ────────────────────────────────────────────────
@router.post("/find-facilities", response_model=FacilityResponse)
async def find_facilities(
    request: FacilityRequest,
    authorization: str = Header(default=""),
    facility_finder: FacilityFinderService = Depends(get_facility_finder),
):
    token = extract_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="No token provided")

    result = facility_finder.find_facilities(
        request.health_issue,
        request.location,
        latitude=request.latitude,
        longitude=request.longitude,
        include_ratings=True,
    )
    formatted_md = facility_finder.format_facilities_as_markdown(result)
    facilities = [FacilityItem(**f) for f in result["facilities"]]
    return FacilityResponse(
        specialty=result["specialty"],
        facility_types=result["facility_types"],
        search_url=result["search_url"],
        facilities=facilities,
        formatted_markdown=formatted_md,
        latitude=result.get("latitude"),
        longitude=result.get("longitude"),
        resolved_location=result.get("resolved_location", False),
    )
