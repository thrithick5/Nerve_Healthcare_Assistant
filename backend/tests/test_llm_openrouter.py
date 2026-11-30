"""Unit tests for OpenRouter configuration, resilience, and routes contract.

Uses stdlib only so it runs in minimal environments without third-party packages.
"""
import os
import sys
import unittest
from types import SimpleNamespace

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(BACKEND_ROOT)
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.services.mistral_resilience import (  # noqa: E402
    DEFAULT_CHAT_MODEL,
    DEFAULT_EMBEDDING_MODEL,
    call_with_retry,
    is_auth_error,
    is_retryable_mistral_error,
    is_tier_error,
    resolve_chat_model,
    resolve_embedding_model,
    user_facing_message,
)


class TestOpenRouterConfig(unittest.TestCase):
    def test_legacy_bare_mistral_model_falls_back_to_openrouter_free(self):
        settings = SimpleNamespace(MISTRAL_MODEL="mistral-small-latest")
        self.assertEqual(resolve_chat_model(settings), DEFAULT_CHAT_MODEL)

    def test_retired_free_slug_falls_back_to_openrouter_free(self):
        settings = SimpleNamespace(MISTRAL_MODEL="nvidia/llama-3.1-nemotron-70b-instruct:free")
        self.assertEqual(resolve_chat_model(settings), DEFAULT_CHAT_MODEL)

    def test_valid_custom_openrouter_model_is_preserved(self):
        settings = SimpleNamespace(MISTRAL_MODEL="google/gemma-4-31b-it:free")
        self.assertEqual(resolve_chat_model(settings), "google/gemma-4-31b-it:free")

    def test_legacy_mistral_embed_falls_back_to_openrouter_embedding(self):
        settings = SimpleNamespace(MISTRAL_EMBEDDING_MODEL="mistral-embed")
        self.assertEqual(resolve_embedding_model(settings), DEFAULT_EMBEDDING_MODEL)


class TestOpenRouterResilience(unittest.TestCase):
    def test_auth_error_detection_and_no_retry(self):
        err = RuntimeError("Error code: 401 - {'error': {'message': 'User not found.'}}")
        self.assertTrue(is_auth_error(err))
        self.assertFalse(is_tier_error(err))
        self.assertFalse(is_retryable_mistral_error(err))
        self.assertIn("API key", user_facing_message(err))

        calls = []

        def fail():
            calls.append(1)
            raise err

        with self.assertRaises(RuntimeError):
            call_with_retry(fail, attempts=3, sleep=lambda _: None)
        self.assertEqual(len(calls), 1)

    def test_openrouter_model_and_credit_errors_are_tier_errors(self):
        for msg in (
            "Error code: 400 - mistral-small-latest is not a valid model ID",
            "Error code: 402 - Insufficient credits",
            "Error code: 404 - No endpoints found for nvidia/old:free",
        ):
            err = RuntimeError(msg)
            self.assertTrue(is_tier_error(err), msg)
            self.assertFalse(is_retryable_mistral_error(err), msg)

    def test_rate_limit_retries_then_succeeds(self):
        attempts = []

        def flaky():
            attempts.append(1)
            if len(attempts) < 2:
                raise RuntimeError("Error code: 429 - Provider returned error: rate-limited upstream")
            return "ok"

        result = call_with_retry(flaky, attempts=3, sleep=lambda _: None)
        self.assertEqual(result, "ok")
        self.assertEqual(len(attempts), 2)


class TestRoutesAndDeploymentContract(unittest.TestCase):
    def test_routes_does_not_call_legacy_mistral_chat_complete(self):
        routes_path = os.path.join(BACKEND_ROOT, "app", "api", "routes.py")
        with open(routes_path, "r", encoding="utf-8") as handle:
            content = handle.read()
        self.assertNotIn(".chat.complete(", content)
        self.assertIn("llm_service.complete_chat(", content)

    def test_render_yaml_uses_openrouter_models(self):
        render_path = os.path.join(REPO_ROOT, "render.yaml")
        with open(render_path, "r", encoding="utf-8") as handle:
            content = handle.read()
        self.assertIn("openrouter/free", content)
        self.assertIn("nvidia/nemotron-3.5-embed-1b:free", content)
        self.assertNotIn("mistral-small-latest", content)
        self.assertNotIn("mistral-embed", content)


if __name__ == "__main__":
    unittest.main()
