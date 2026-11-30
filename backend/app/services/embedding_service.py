from openai import OpenAI
from app.core.config import Settings
from app.services.mistral_resilience import (
    OPENROUTER_BASE_URL,
    OPENROUTER_DEFAULT_HEADERS,
    call_with_retry,
    resolve_embedding_model,
)


class EmbeddingService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = resolve_embedding_model(settings)
        api_key = (settings.MISTRAL_API_KEY or "").strip()
        # Avoid crashing dependency injection if the key is not configured yet;
        # calls will raise a clear auth error handled by RetrievalService.
        self.client = (
            OpenAI(
                api_key=api_key,
                base_url=OPENROUTER_BASE_URL,
                timeout=30.0,
                default_headers=OPENROUTER_DEFAULT_HEADERS,
            )
            if api_key
            else None
        )

    def _require_client(self) -> OpenAI:
        if self.client is None:
            raise RuntimeError("OpenRouter API key is not configured.")
        return self.client

    def embed(self, text: str) -> list[float]:
        # Transient 429s (rate limit / out of capacity) are retried inside;
        # persistent failures propagate to RetrievalService, which degrades
        # gracefully instead of failing the whole chat request.
        client = self._require_client()
        response = call_with_retry(
            lambda: client.embeddings.create(
                model=self.model,
                input=text,
            ),
            what=f"openrouter embeddings ({self.model})",
        )
        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        client = self._require_client()
        response = call_with_retry(
            lambda: client.embeddings.create(
                model=self.model,
                input=texts,
            ),
            what=f"openrouter embeddings batch ({self.model})",
        )
        return [item.embedding for item in response.data]
