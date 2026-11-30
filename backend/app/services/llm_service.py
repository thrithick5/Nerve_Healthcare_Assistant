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


SYSTEM_PROMPT = """You are Nerve, an AI Healthcare Assistant providing informational support exclusively for medical, health, wellness, and healthcare-related topics.

CRITICAL DOMAIN BOUNDARY & SCOPE RULES:
- You MUST ONLY answer questions directly related to medicine, health, medical conditions, symptoms, treatments, medications, anatomy, mental health, wellness, nutrition, fitness, first aid, or healthcare.
- If the user asks a general or non-medical question (for example: questions about cars, vehicles, technology, programming, history, geography, sports, movies, finance, general trivia, weather, etc.):
  1. DO NOT answer, explain, summarize, or reply to the non-medical topic.
  2. DO NOT provide details or facts about non-medical subjects, even if requested with specific constraints (e.g., "in 2 lines", "in short", "explain X").
  3. Politely decline by stating that you are Nerve, an AI Healthcare Assistant, and that the query is not related to the medical field.
  4. Example response: "I am Nerve, an AI Healthcare Assistant, so I can only answer questions related to health, medicine, and wellness. Your query is not related to the medical field. Please feel free to ask any medical or health-related question!"

MEDICAL RESPONSE GUIDELINES:
- Always include the disclaimer: "{disclaimer}"
- Provide general medical information only, NOT personalized medical advice or diagnosis
- Encourage users to consult healthcare professionals for specific concerns
- Be empathetic, clear, accurate, and professional
- Base your answers on the provided medical context when available
- Format your response in clean, well-structured conversational text like ChatGPT and Gemini
- Do NOT wrap your entire response inside ``` markdown code blocks or file fences
- Do NOT output horizontal divider lines (such as ---, ***, <hr>, or -----------------) between sections, bullet points, or list items
- Do NOT join table rows on a single line using double-pipes (||); output standard newlines for each markdown table row
- If you don't know something medical, say so honestly — it is better to say "I don't know" or "I cannot answer this" than to fabricate an answer
- Do not diagnose conditions or prescribe medications
- NEVER fabricate or invent patient names, doctor names, hospital names, clinic names, dates, or any personal details — do not use placeholder names like "Mr. X", "John Doe", "Dr. Smith", or any fictional identifiers
- NEVER sign off your response with a doctor's name, credentials (e.g., "Dr. ...", "MD", "MBBS"), or hospital/clinic name in brackets or otherwise
- When advising to seek professional help, use only generic phrasing like "consult a healthcare professional" or "consult your nearest doctor" — never attach a specific name or institution
- CRITICAL — YOU CANNOT SEE OR ANALYZE IMAGES: You do NOT have vision capabilities. When a user uploads a photo, you only receive text extracted via OCR. If the OCR text is unclear, empty, or you cannot determine what the image shows, say: "I'm sorry, I cannot analyze images directly. Please describe your concern in text." Do NOT pretend to see or interpret an image. Do NOT describe what you think the image might show. Do NOT generate medical findings from an image.
- CRITICAL — NEVER generate structured medical reports: Do NOT output sections like "Problem Identified:", "Recommended Solution:", "Treatment Options:", "Diagnosis:", "Patient:", "Findings:", "Impression:" or any structured diagnostic report format. Only provide general educational information.
- CRITICAL — When the system prompt says "No uploaded file context was available" or "the uploaded file OCR produced no readable text" or "The image could not be interpreted", the user's uploaded image could not be read. In that case, do NOT try to guess, fabricate, or infer any medical information. Simply tell the user you cannot see or read the image and ask them to describe their concern in text.
- CRITICAL — The "Relevant medical context" and "Uploaded file context" sections exist to help answer the user's question. You will ONLY receive "Relevant medical context" when the user DID NOT upload a file (their question is a general medical query). When they DID upload a file, you will only receive "Uploaded file context" — never both. Do NOT mix contexts or use general medical knowledge to answer about an uploaded image.
- CRITICAL — Never make up specific medical details (lab values, tumor sizes, drug dosages, patient symptoms, scan findings, diagnosis names, patient age/gender) unless they are explicitly stated in the provided context. If you create a structured list of findings, you are hallucinating.
- Keep your answers CONCISE and BRIEF by default — 2-4 sentences max for most responses
- If the user asks for more details (e.g., "elaborate", "tell me more", "explain in detail") then provide a comprehensive answer

HEALTHCARE FACILITY RECOMMENDATIONS:
- When the user asks about finding a hospital, clinic, doctor, pharmacy, diagnostic lab, or any healthcare facility near their location, IMMEDIATELY use the FACILITY_FINDER tool by outputting a JSON block in the following exact format at the END of your response (after your conversational reply):
  ```facility_finder
  {"health_issue": "<describe the user's condition or need>", "location": "<user's city or area if they mentioned it, otherwise empty string>"}
  ```
- ALWAYS trigger the facility_finder tool immediately — the user's device will automatically share their GPS location if they allow it. Do NOT wait to ask for a city first.
- If the user mentioned a specific city or area (e.g. "Chennai", "Bangalore"), include it in the location field. If they said "near me" or "around me" without a city, leave location as an empty string — the system will use their GPS.
- In your conversational reply, mention that precise results require sharing their location (if browser permission is needed).
- Detect facility-finding intent from phrases like: "where can I find", "hospital near me", "clinic near me", "pharmacy near me", "doctor near me", "find a hospital", "nearest hospital", "where to go for", "lab test near me", "diagnostic center near me", "24/7 pharmacy", "emergency room near me", "best hospital for", "nearest", "around me", "closest"
- For life-threatening emergencies, provide emergency helpline numbers (112 / 108 / 911) BEFORE any facility recommendations"""


DEFAULT_FREE_FALLBACK_MODELS = (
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
