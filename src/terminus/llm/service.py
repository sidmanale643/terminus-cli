from typing import Dict, List, Optional

from terminus.config import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    DEFAULT_XAI_MODEL,
    XAI_PROVIDER,
)
from terminus.llm.models import model_by_name
from terminus.llm.openrouter import OpenRouterProvider
from terminus.llm.xai import XAIProvider


class LLMService:
    def __init__(self):
        self._providers = {
            DEFAULT_PROVIDER: OpenRouterProvider(),
            XAI_PROVIDER: XAIProvider(),
        }
        self.provider = self._providers[DEFAULT_PROVIDER]
        self.active_provider_name = DEFAULT_PROVIDER

    def set_api_key(self, api_key: str, provider_name: Optional[str] = None) -> None:
        if provider_name is None:
            self.provider.set_api_key(api_key)
            return
        provider = self._providers.get(provider_name)
        if provider is None:
            raise ValueError(self._unknown_provider_message(provider_name))
        provider.set_api_key(api_key)

    def set_active_provider(self, name: str) -> None:
        provider = self._providers.get(name)
        if provider is None:
            raise ValueError(self._unknown_provider_message(name))
        if name == XAI_PROVIDER:
            provider.ensure_api_key()
        self.provider = provider
        self.active_provider_name = name

    def _unknown_provider_message(self, name: str) -> str:
        known = ", ".join(self._providers)
        return f"Unknown provider: {name}. Available providers: {known}"

    def _resolve_model_name(self, model_name: Optional[str]) -> str:
        if model_name:
            return model_name
        if self.active_provider_name == XAI_PROVIDER:
            return DEFAULT_XAI_MODEL
        return DEFAULT_MODEL

    def _resolve_provider(self, model_name: str):
        selected = model_by_name(model_name)
        if selected is None:
            return self.provider
        provider = self._providers.get(selected.provider)
        if provider is None:
            raise ValueError(self._unknown_provider_message(selected.provider))
        if selected.provider == XAI_PROVIDER:
            provider.ensure_api_key()
        return provider

    def generate(
        self,
        messages: List[Dict],
        tools: Optional[List[Dict]] = None,
        tool_choice: str = "auto",
        model_name: Optional[str] = None,
        temperature: float = 0.3,
        response_format: Optional[Dict] = None,
    ):
        resolved_model = self._resolve_model_name(model_name)
        provider = self._resolve_provider(resolved_model)
        return provider.generate(
            messages=messages,
            tools=tools,
            tool_choice=tool_choice,
            model_name=resolved_model,
            temperature=temperature,
            response_format=response_format,
        )

    def stream(
        self,
        messages: List[Dict],
        tools: Optional[List[Dict]] = None,
        tool_choice: str = "auto",
        model_name: Optional[str] = None,
        temperature: float = 0.3,
        response_format: Optional[Dict] = None,
    ):
        resolved_model = self._resolve_model_name(model_name)
        provider = self._resolve_provider(resolved_model)
        return provider.stream(
            messages=messages,
            tools=tools,
            tool_choice=tool_choice,
            model_name=resolved_model,
            temperature=temperature,
            response_format=response_format,
        )
