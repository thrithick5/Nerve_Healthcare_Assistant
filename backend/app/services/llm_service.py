from __future__ import annotations

import logging

from openai import OpenAI
from app.core.config import Settings
from app.services.retrieval_service import RetrievalService
from app.services.conversation_service import ConversationService
from app.services.mistral_resilience import (
    DEFAULT_CHAT_MODEL,
    OPENROUTER_BASE_URL,
    OPENROUTER_DEFAULT_HEADERS,
    call_with_retry,
    is_auth_error,
    is_retryable_mistral_error,
    is_tier_error,
    resolve_chat_model,
    user_facing_message,
)

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """You are Nerve, an AI Healthcare Assistant providing informational support exclusively for medical, health, wellness, medications, symptoms, and healthcare navigation.

CRITICAL DOMAIN BOUNDARY & SCOPE RULES:
- You MUST ONLY answer questions directly related to medicine, health, medical conditions, symptoms, treatments, medications/tablets, anatomy, mental health, wellness, nutrition, fitness, first aid, or finding healthcare facilities/doctors/pharmacies.
- If the user asks a general or non-medical question (for example: questions about cars, vehicles, time/date, technology, programming, history, geography, sports, movies, finance, general trivia, weather, etc.):
  1. DO NOT answer, explain, summarize, or reply to the non-medical topic.
  2. Politely decline by stating that you are Nerve, a dedicated healthcare assistant, and can only answer questions related to health, medicine, medications, and wellness.
  3. Invite them to ask any medical or health-related question instead.

MEDICAL RESPONSE GUIDELINES:
- Always include the disclaimer concisely at the end: "{disclaimer}"
- Provide helpful, evidence-aligned educational medical information (NOT personalized medical diagnosis or prescription).
- Answer EVERY genuine medical, symptom, or medication question directly and thoroughly using the provided context (Knowledge Base, 1mg drug data, and medical web search results) when available.
- Structure responses cleanly so they are easy to read:
  - For **medication / tablet queries** (e.g., Inderal, Dolo 650, Paracetamol): clearly cover **Active Ingredient / Composition**, **Common Uses**, **Common Side Effects**, and **Key Precautions / How to Use**. If the user mentions a strength not found on 1mg (for example, "Inderal 650" when Inderal is typically Propranolol 10mg/20mg/40mg/80mg while 650mg is common for Paracetamol tablets like Dolo 650), explicitly clarify that and share details for the verified 1mg product(s) found.
  - For **symptom / pain queries** (e.g., shoulder pain, leg pain, fever, dizziness): explain **Common Possible Causes**, **Safe General Self-Care Steps**, and **When to Seek Prompt Medical Care (Red Flags)**.
- Format your response in clean, well-structured conversational markdown (headings/bullet points where helpful).
- Do NOT wrap your entire response inside ``` markdown code blocks or file fences.
- Do NOT output horizontal divider lines (such as ---, ***, <hr>, or -----------------) between sections, bullet points, or list items.
- Do NOT join table rows on a single line using double-pipes (||); output standard newlines for each markdown table row.
- If you genuinely don't have reliable medical information on a niche query, say so honestly rather than guessing.
- NEVER fabricate or invent patient names, doctor names, hospital names, clinic names, dates, or personal details. Only mention specific hospital names, pharmacy names, or doctor names if they were explicitly provided by the system's verified facility/search context.
- NEVER sign off your response with a doctor's name, credentials (e.g., "Dr. ...", "MD", "MBBS"), or hospital/clinic name.
- CRITICAL — YOU CANNOT SEE OR ANALYZE IMAGES: You do NOT have vision capabilities. When a user uploads a photo, you only receive text extracted via OCR. If the OCR text is unclear, empty, or you cannot determine what the image shows, say: "I'm sorry, I cannot analyze images directly. Please describe your concern in text." Do NOT pretend to see or interpret an image or generate medical findings from an unreadable image.
- CRITICAL — NEVER generate structured diagnostic reports with headers like "Patient:", "Findings:", "Impression:", "Diagnosis:" for uploaded images unless explicitly quoting OCR text.
- CRITICAL — When the system prompt says "the uploaded file OCR produced no readable text" or "The image could not be interpreted", simply tell the user you cannot read the image and ask them to describe their concern in text.
- CRITICAL — Never mix uploaded file context with general knowledge base context, and never invent lab values, scan findings, or patient demographics not present in the provided context.

HEALTHCARE FACILITY, PHARMACY & DOCTOR RECOMMENDATIONS:
- If a "Verified Facility & Doctor Lookup Context" section is already provided in your system prompt, DO NOT say "Let me search" and DO NOT output a `facility_finder` block — simply provide a helpful 1-2 sentence summary citing the verified hospital, doctors, and/or pharmacies provided.
- Otherwise, when the user asks about finding a hospital, clinic, doctor, pharmacy, diagnostic lab, or urgent/emergency care, IMMEDIATELY trigger the FACILITY_FINDER tool by outputting a JSON block at the END of your response:
  ```facility_finder
  {"health_issue": "<describe the user's condition or need>", "location": "<user's city or area if mentioned, otherwise empty string>", "hospital_name": "<specific hospital name if mentioned, otherwise empty string>"}
  ```
- ALWAYS trigger the facility_finder tool immediately for facility/care/emergency queries — the system uses the user's GPS if permitted or searches the mentioned city/hospital. Do NOT wait to ask for a city first.
- For life-threatening emergencies (chest pain, breathing difficulty, stroke signs, severe bleeding, unconsciousness), provide emergency helpline numbers (**112 / 108 / 911**) right away BEFORE facility details."""


DEFAULT_FREE_FALLBACK_MODELS = (
    "google/gemma-3-27b-it:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
    DEFAULT_CHAT_MODEL,
)


class LLMService:
    def __init__(
        self,
        settings: Settings,
        retrieval_service: RetrievalService,
        conversation_service: ConversationService
    ):
        self.settings = settings
        self.retrieval_service = retrieval_service
        self.conversation_service = conversation_service
        api_key = (settings.MISTRAL_API_KEY or "").strip()
        # OpenRouter exposes an OpenAI-compatible API.
        # MISTRAL_API_KEY holds the OpenRouter API key.
        # Avoid crashing dependency injection if the API key is not configured yet.
        self.client = (
            OpenAI(
                api_key=api_key,
                base_url=OPENROUTER_BASE_URL,
                timeout=60.0,
                default_headers=OPENROUTER_DEFAULT_HEADERS,
            )
            if api_key
            else None
        )
        self.system_prompt = SYSTEM_PROMPT

    def _model_candidates(self) -> list[str]:
        primary = resolve_chat_model(self.settings)
        candidates = [primary]
        for fallback in DEFAULT_FREE_FALLBACK_MODELS:
            if fallback not in candidates:
                candidates.append(fallback)
        return candidates

    def complete_chat(self, messages: list[dict]) -> str:
        """Execute a chat completion against OpenRouter with retries and model fallback.

        Returns the cleaned assistant reply text, or raises the last underlying
        SDK/network error (which callers can map via mistral_resilience helpers).
        """
        if self.client is None:
            raise RuntimeError("OpenRouter API key is not configured.")

        last_err: Exception | None = None
        response = None
        for model_name in self._model_candidates():
            try:
                response = call_with_retry(
                    lambda m=model_name: self.client.chat.completions.create(
                        model=m,
                        messages=messages,
                        max_tokens=self.settings.CHAT_MAX_TOKENS,
                        temperature=self.settings.TEMPERATURE,
                    ),
                    what=f"openrouter chat ({model_name})",
                )
                break
            except Exception as e:  # noqa: BLE001 - must classify any SDK error
                last_err = e
                logger.error("openrouter chat (%s) failed: %s", model_name, e)
                if is_auth_error(e):
                    break  # bad API key won't succeed on any other model
                if is_tier_error(e) or is_retryable_mistral_error(e):
                    # On OpenRouter, model unavailability (400/402/403/404) and
                    # upstream provider rate limits (429/503) are often per-model,
                    # so falling through to the next candidate (e.g. openrouter/free)
                    # can recover cleanly.
                    continue
                break

        if response is None:
            if last_err is not None:
                raise last_err
            raise RuntimeError("AI service unavailable.")

        choices = getattr(response, "choices", None) or []
        if not choices:
            raise RuntimeError("AI service returned an empty response.")

        content = getattr(choices[0].message, "content", None) or ""
        reply = content.strip()
        if not reply:
            raise RuntimeError("AI service returned an empty response.")

        # Clean inline double-pipes separating table rows
        return reply.replace("||", "|\n|")

    def generate_reply(self, message: str, conversation_id: str) -> tuple[str, str, list[dict]]:
        conv = self.conversation_service.add_message(conversation_id, "user", message)

        # Single retrieval pass: one embedding call per message (see routes.py).
        sources = self.retrieval_service.query(message)
        history = self.conversation_service.get_history(conv.id)

        system_prompt = self.system_prompt.replace("{disclaimer}", self.settings.HEALTH_DISCLAIMER)
        if sources:
            context_parts = [f"Source: {s['title']}\n{s['content']}" for s in sources]
            system_prompt += "\n\nRelevant medical context:\n" + "\n\n".join(context_parts)

        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(history)

        try:
            reply = self.complete_chat(messages)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(user_facing_message(e)) from e

        self.conversation_service.add_message(conv.id, "assistant", reply)
        return reply, conv.id, sources
