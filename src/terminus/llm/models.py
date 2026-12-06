from pydantic import BaseModel
from typing import Any, Optional

from terminus.config import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    DEFAULT_XAI_MODEL,
    XAI_PROVIDER,
)


class Response(BaseModel):
    content: str
    tool_calls: Optional[Any] = None
    reasoning: Optional[str] = None
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    response_tokens: Optional[int] = None


class Model(BaseModel):
    name: str
    provider: str
    context_size: int
    input_tokens_pricing: float
    output_tokens_pricing: float


available_models = [
    Model(
        name=DEFAULT_MODEL,
        provider=DEFAULT_PROVIDER,
        context_size=1048576,
        input_tokens_pricing=0.14,
        output_tokens_pricing=0.28,
    ),
    Model(
        name=DEFAULT_XAI_MODEL,
        provider=XAI_PROVIDER,
        context_size=500_000,
        input_tokens_pricing=2.0,
        output_tokens_pricing=6.0,
    ),
]


def model_by_name(name: str) -> Optional[Model]:
    for model in available_models:
        if model.name == name:
            return model
    return None


def default_model_for_provider(provider: str) -> Model:
    if provider == DEFAULT_PROVIDER:
        model_name = DEFAULT_MODEL
    elif provider == XAI_PROVIDER:
        model_name = DEFAULT_XAI_MODEL
    else:
        known = ", ".join(dict.fromkeys(model.provider for model in available_models))
        raise ValueError(f"Unknown provider: {provider}. Available providers: {known}")
    model = model_by_name(model_name)
    if model is None:
        raise ValueError(f"No default model configured for provider '{provider}'")
    return model
