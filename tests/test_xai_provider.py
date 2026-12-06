import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from terminus.agent.core import Agent
from terminus.cli.application import build_parser
from terminus.config import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    DEFAULT_XAI_MODEL,
    XAI_BASE_URL,
    XAI_PROVIDER,
)
from terminus.llm.models import default_model_for_provider, model_by_name
from terminus.llm.openrouter import OpenRouterProvider
from terminus.llm.service import LLMService
from terminus.llm.xai import XAI_API_KEY_MISSING_ERROR, XAIProvider


def _completion(content="hello", reasoning="think", model=DEFAULT_XAI_MODEL):
    message = SimpleNamespace(
        content=content,
        reasoning_content=reasoning,
        reasoning=None,
        tool_calls=None,
    )
    usage = SimpleNamespace(
        prompt_tokens=3,
        completion_tokens=5,
        total_tokens=8,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=2),
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=usage,
        model=model,
    )


def _stream_chunk(content="", reasoning=None, tool_calls=None, usage=None):
    delta = SimpleNamespace(
        content=content,
        reasoning_content=reasoning,
        reasoning=None,
        tool_calls=tool_calls,
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta)],
        usage=usage,
        model=DEFAULT_XAI_MODEL,
    )


class TestXAIProvider(unittest.TestCase):
    def test_missing_api_key_is_a_clear_error(self):
        provider = XAIProvider()
        with patch.dict(os.environ, {"XAI_API_KEY": ""}, clear=False):
            with patch("terminus.llm.xai.OpenAI") as client:
                with self.assertRaises(ValueError) as caught:
                    provider.generate(messages=[{"role": "user", "content": "hi"}])
        self.assertEqual(str(caught.exception), XAI_API_KEY_MISSING_ERROR)
        self.assertIn("XAI_API_KEY", str(caught.exception))
        client.assert_not_called()

    def test_client_uses_xai_endpoint_and_env_key(self):
        provider = XAIProvider()
        with patch.dict(os.environ, {"XAI_API_KEY": "xai-test-key"}, clear=False):
            with patch("terminus.llm.xai.OpenAI") as client:
                provider._client()
        client.assert_called_once_with(
            base_url="https://api.x.ai/v1",
            api_key="xai-test-key",
            timeout=3600.0,
        )
        self.assertEqual(XAI_BASE_URL, "https://api.x.ai/v1")
        self.assertNotIn("openrouter", client.call_args.kwargs["base_url"])

    def test_generate_sends_grok_model_without_openrouter_body(self):
        provider = XAIProvider()
        provider.set_api_key("xai-test-key")
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _completion()
        with patch("terminus.llm.xai.OpenAI", return_value=mock_client) as xai_client:
            with patch("terminus.llm.openrouter.OpenAI") as openrouter_client:
                response = provider.generate(
                    messages=[{"role": "user", "content": "hi"}],
                    tools=[{"type": "function", "function": {"name": "read_file"}}],
                    model_name=DEFAULT_XAI_MODEL,
                )
        openrouter_client.assert_not_called()
        self.assertEqual(xai_client.call_args.kwargs["base_url"], "https://api.x.ai/v1")
        params = mock_client.chat.completions.create.call_args.kwargs
        self.assertEqual(params["model"], "grok-4.7")
        self.assertNotIn("extra_body", params)
        self.assertEqual(params["tool_choice"], "auto")
        self.assertTrue(params["parallel_tool_calls"])
        self.assertEqual(response.content, "hello")
        self.assertEqual(response.reasoning, "think")
        self.assertEqual(response.prompt_tokens, 3)
        self.assertEqual(response.response_tokens, 5)

    def test_stream_reads_reasoning_content(self):
        provider = XAIProvider()
        provider.set_api_key("xai-test-key")
        tool_call = SimpleNamespace(
            index=0,
            id="call-1",
            function=SimpleNamespace(name="read_file", arguments="{}"),
        )
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = [
            _stream_chunk(reasoning="plan"),
            _stream_chunk(content="done", tool_calls=[tool_call]),
        ]
        with patch("terminus.llm.xai.OpenAI", return_value=mock_client):
            chunks = list(provider.stream(messages=[{"role": "user", "content": "hi"}]))
        params = mock_client.chat.completions.create.call_args.kwargs
        self.assertTrue(params["stream"])
        self.assertNotIn("extra_body", params)
        self.assertEqual(params["model"], "grok-4.7")
        self.assertEqual([chunk.reasoning for chunk in chunks], ["plan", None])
        self.assertEqual(chunks[1].content, "done")
        self.assertEqual(chunks[1].tool_calls, [tool_call])


class TestOpenRouterUnchanged(unittest.TestCase):
    def test_openrouter_client_still_uses_openrouter(self):
        provider = OpenRouterProvider()
        with patch.dict(os.environ, {"OPEN_ROUTER_API_KEY": "or-key"}, clear=False):
            with patch("terminus.llm.openrouter.OpenAI") as client:
                provider._client()
        client.assert_called_once_with(
            base_url="https://openrouter.ai/api/v1",
            api_key="or-key",
        )

    def test_openrouter_request_keeps_usage_extra_body(self):
        service = LLMService()
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _completion(
            model=DEFAULT_MODEL
        )
        with patch.dict(os.environ, {"OPEN_ROUTER_API_KEY": "or-key"}, clear=False):
            with patch("terminus.llm.openrouter.OpenAI", return_value=mock_client):
                with patch("terminus.llm.xai.OpenAI") as xai_client:
                    service.generate(
                        messages=[{"role": "user", "content": "hi"}],
                        model_name=DEFAULT_MODEL,
                    )
        xai_client.assert_not_called()
        params = mock_client.chat.completions.create.call_args.kwargs
        self.assertEqual(params["model"], DEFAULT_MODEL)
        self.assertEqual(params["extra_body"], {"usage": {"include": True}})
        self.assertIsInstance(service.provider, OpenRouterProvider)
        self.assertEqual(service.active_provider_name, DEFAULT_PROVIDER)


class TestLLMServiceRouting(unittest.TestCase):
    def test_grok_model_is_sent_to_xai_even_if_openrouter_is_active(self):
        service = LLMService()
        self.assertEqual(service.active_provider_name, DEFAULT_PROVIDER)
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _completion()
        with patch.dict(os.environ, {"XAI_API_KEY": "xai-test-key"}, clear=False):
            with patch("terminus.llm.xai.OpenAI", return_value=mock_client):
                with patch("terminus.llm.openrouter.OpenAI") as openrouter_client:
                    service.generate(
                        messages=[{"role": "user", "content": "hi"}],
                        model_name="grok-4.7",
                    )
        openrouter_client.assert_not_called()
        params = mock_client.chat.completions.create.call_args.kwargs
        self.assertEqual(params["model"], "grok-4.7")

    def test_selecting_xai_defaults_to_grok_4_7(self):
        service = LLMService()
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _completion()
        with patch.dict(os.environ, {"XAI_API_KEY": "xai-test-key"}, clear=False):
            service.set_active_provider(XAI_PROVIDER)
            with patch("terminus.llm.xai.OpenAI", return_value=mock_client):
                service.generate(messages=[{"role": "user", "content": "hi"}])
        self.assertEqual(service.active_provider_name, XAI_PROVIDER)
        params = mock_client.chat.completions.create.call_args.kwargs
        self.assertEqual(params["model"], "grok-4.7")

    def test_selecting_xai_without_a_key_leaves_openrouter_active(self):
        service = LLMService()
        with patch.dict(os.environ, {"XAI_API_KEY": ""}, clear=False):
            with self.assertRaises(ValueError) as caught:
                service.set_active_provider(XAI_PROVIDER)
        self.assertIn("XAI_API_KEY", str(caught.exception))
        self.assertEqual(service.active_provider_name, DEFAULT_PROVIDER)
        self.assertIsInstance(service.provider, OpenRouterProvider)

    def test_set_api_key_targets_the_named_provider(self):
        service = LLMService()
        service.set_api_key("or-memory", provider_name=DEFAULT_PROVIDER)
        service.set_api_key("xai-memory", provider_name=XAI_PROVIDER)
        self.assertEqual(service._providers[DEFAULT_PROVIDER]._api_key, "or-memory")
        self.assertEqual(service._providers[XAI_PROVIDER]._api_key, "xai-memory")
        with patch.dict(os.environ, {"XAI_API_KEY": ""}, clear=False):
            service.set_active_provider(XAI_PROVIDER)
        self.assertEqual(service.active_provider_name, XAI_PROVIDER)

    def test_unknown_provider_is_rejected(self):
        service = LLMService()
        with self.assertRaises(ValueError) as caught:
            service.set_active_provider("litellm")
        self.assertIn("Unknown provider: litellm", str(caught.exception))
        self.assertEqual(service.active_provider_name, DEFAULT_PROVIDER)


class TestModelCatalog(unittest.TestCase):
    def test_grok_4_7_is_the_xai_default(self):
        model = default_model_for_provider(XAI_PROVIDER)
        self.assertEqual(model.name, "grok-4.7")
        self.assertEqual(DEFAULT_XAI_MODEL, "grok-4.7")
        self.assertEqual(model.provider, XAI_PROVIDER)
        self.assertEqual(model.context_size, 500_000)
        self.assertIs(model_by_name("grok-4.7"), model)

    def test_openrouter_default_is_unchanged(self):
        model = default_model_for_provider(DEFAULT_PROVIDER)
        self.assertEqual(model.name, DEFAULT_MODEL)
        self.assertEqual(model.provider, DEFAULT_PROVIDER)


class TestCLISelection(unittest.TestCase):
    def test_parser_accepts_provider_model_and_query(self):
        parser = build_parser()
        args = parser.parse_args(
            ["--provider", "xai", "--model", "grok-4.7", "Summarize this"]
        )
        self.assertEqual(args.provider, "xai")
        self.assertEqual(args.model, "grok-4.7")
        self.assertEqual(args.query, ["Summarize this"])

    def test_parser_rejects_unknown_provider(self):
        parser = build_parser()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(["--provider", "not-a-provider"])

    def _agent(self, directory):
        with patch("terminus.session.DEFAULT_DATABASE_DIR", directory):
            return Agent(cwd=directory)

    def test_provider_flag_defaults_model_and_requires_key(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"XAI_API_KEY": ""}, clear=False):
                agent = self._agent(directory)
                with self.assertRaises(ValueError) as caught:
                    agent.configure_selection(provider=XAI_PROVIDER)
                self.assertIn("XAI_API_KEY", str(caught.exception))
                self.assertEqual(agent.model, DEFAULT_MODEL)
                self.assertEqual(
                    agent.llm_service.active_provider_name, DEFAULT_PROVIDER
                )

            with patch.dict(os.environ, {"XAI_API_KEY": "xai-test-key"}, clear=False):
                agent.configure_selection(provider=XAI_PROVIDER)
            self.assertEqual(agent.model, "grok-4.7")
            self.assertEqual(agent.llm_service.active_provider_name, XAI_PROVIDER)
            self.assertIsNone(agent.model_selection_warning)

    def test_model_flag_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            agent = self._agent(directory)
            with self.assertRaises(ValueError) as caught:
                agent.configure_selection(
                    provider=XAI_PROVIDER, model_name=DEFAULT_MODEL
                )
            self.assertIn(DEFAULT_MODEL, str(caught.exception))
            self.assertEqual(agent.model, DEFAULT_MODEL)

    def test_saved_xai_model_without_key_stays_on_openrouter(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"XAI_API_KEY": "xai-test-key"}, clear=False):
                first = self._agent(directory)
                first.switch_model(model_by_name(DEFAULT_XAI_MODEL))
            with patch.dict(os.environ, {"XAI_API_KEY": ""}, clear=False):
                second = self._agent(directory)
            self.assertEqual(second.model, DEFAULT_MODEL)
            self.assertEqual(second.llm_service.active_provider_name, DEFAULT_PROVIDER)
            self.assertIn("XAI_API_KEY", second.model_selection_warning)
            self.assertIn(DEFAULT_XAI_MODEL, second.model_selection_warning)


if __name__ == "__main__":
    unittest.main()
