import os
from typing import Dict, Iterator, List, Optional

from openai import OpenAI

from terminus.config import DEFAULT_XAI_MODEL, XAI_API_KEY_ENV, XAI_BASE_URL
from terminus.llm.models import Response

XAI_API_KEY_MISSING_ERROR = (
    "XAI_API_KEY environment variable is not set. Set XAI_API_KEY to call the xAI API."
)


class XAIProvider:
    def __init__(self):
        self._api_key: str | None = None

    def set_api_key(self, key: str) -> None:
        self._api_key = key

    def ensure_api_key(self) -> str:
        return self._get_api_key()

    def _get_api_key(self) -> str:
        if self._api_key and self._api_key.strip():
            return self._api_key.strip()
        api_key = os.getenv(XAI_API_KEY_ENV)
        if api_key and api_key.strip():
            return api_key.strip()
        raise ValueError(XAI_API_KEY_MISSING_ERROR)

    def _client(self):
        return OpenAI(
            base_url=XAI_BASE_URL,
            api_key=self._get_api_key(),
            timeout=3600.0,
        )

    def _build_request_params(
        self,
        messages: List[Dict],
        tools: Optional[List[Dict]],
        tool_choice: str,
        model_name: str,
        temperature: float,
        response_format: Optional[Dict] = None,
    ) -> Dict:
        request_params = {
            "model": model_name,
            "messages": messages,
            "temperature": temperature,
        }
        if response_format:
            request_params["response_format"] = response_format
        if tools:
            request_params["tools"] = tools
            request_params["tool_choice"] = tool_choice
            request_params["parallel_tool_calls"] = True
        return request_params

    @staticmethod
    def _reasoning_text(message) -> Optional[str]:
        if message is None:
            return None
        for field in ("reasoning_content", "reasoning"):
            value = getattr(message, field, None)
            if value:
                return value
        extra = getattr(message, "model_extra", None)
        if isinstance(extra, dict):
            for field in ("reasoning_content", "reasoning"):
                value = extra.get(field)
                if value:
                    return value
        return None

    def _parse_response(self, response) -> Response:
        choice = response.choices[0].message
        content = getattr(choice, "content", "") or ""
        reasoning_text = self._reasoning_text(choice)

        usage = response.usage
        prompt_tokens = getattr(usage, "prompt_tokens", 0)
        completion_tokens = getattr(usage, "completion_tokens", 0)
        total_tokens = getattr(usage, "total_tokens", 0)

        completion_details = getattr(usage, "completion_tokens_details", None)
        reasoning_tokens = 0
        if completion_details:
            reasoning_tokens = getattr(completion_details, "reasoning_tokens", 0)

        tool_calls = getattr(choice, "tool_calls", None) or []

        print(
            f"Usage - Prompt: {prompt_tokens}, Completion: {completion_tokens}, "
            f"Total: {total_tokens}, Reasoning: {reasoning_tokens}"
        )

        return Response(
            content=content,
            tool_calls=tool_calls,
            reasoning=reasoning_text,
            model=response.model,
            prompt_tokens=prompt_tokens,
            response_tokens=completion_tokens,
        )

    def generate(
        self,
        messages: List[Dict],
        tools: Optional[List[Dict]] = None,
        tool_choice: str = "auto",
        model_name: str = DEFAULT_XAI_MODEL,
        temperature: float = 0.3,
        response_format: Optional[Dict] = None,
    ) -> Response:
        try:
            client = self._client()
            request_params = self._build_request_params(
                messages,
                tools,
                tool_choice,
                model_name,
                temperature,
                response_format,
            )
            response = client.chat.completions.create(**request_params)
            return self._parse_response(response)
        except ValueError:
            raise
        except Exception as e:
            raise Exception(f"Error in XAIProvider: {type(e).__name__}: {e}") from e

    def stream(
        self,
        messages: List[Dict],
        tools: Optional[List[Dict]] = None,
        tool_choice: str = "auto",
        model_name: str = DEFAULT_XAI_MODEL,
        temperature: float = 0.3,
        response_format: Optional[Dict] = None,
    ) -> Iterator[Response]:
        try:
            client = self._client()
            request_params = self._build_request_params(
                messages,
                tools,
                tool_choice,
                model_name,
                temperature,
                response_format,
            )
            request_params["stream"] = True
            response_stream = client.chat.completions.create(**request_params)

            for chunk in response_stream:
                choices = getattr(chunk, "choices", None) or []
                choice = choices[0].delta if choices else None
                content = getattr(choice, "content", "") or ""
                reasoning_text = self._reasoning_text(choice)
                tool_calls = getattr(choice, "tool_calls", None) or []
                usage = getattr(chunk, "usage", None)

                if content or tool_calls or reasoning_text or usage:
                    prompt_tokens = None
                    response_tokens = None
                    reasoning_tokens = 0

                    if usage:
                        prompt_tokens = getattr(usage, "prompt_tokens", None)
                        response_tokens = getattr(usage, "completion_tokens", None)
                        completion_details = getattr(
                            usage, "completion_tokens_details", None
                        )
                        if completion_details:
                            reasoning_tokens = getattr(
                                completion_details, "reasoning_tokens", 0
                            )
                        if prompt_tokens is not None:
                            total_tokens = getattr(usage, "total_tokens", 0)
                            print(
                                f"Stream Usage - Prompt: {prompt_tokens}, "
                                f"Completion: {response_tokens}, "
                                f"Total: {total_tokens}, Reasoning: {reasoning_tokens}"
                            )

                    yield Response(
                        content=content,
                        tool_calls=tool_calls if tool_calls else None,
                        reasoning=reasoning_text,
                        model=getattr(chunk, "model", None),
                        prompt_tokens=prompt_tokens,
                        response_tokens=response_tokens,
                    )
        except ValueError:
            raise
        except Exception as e:
            raise Exception(f"Error in XAIProvider: {type(e).__name__}: {e}") from e
