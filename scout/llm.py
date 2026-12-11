from typing import List, Optional, Type

from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from .config import Settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def make_chat_model(model: str, settings: Settings) -> ChatOpenAI:
    return ChatOpenAI(
        model=model,
        api_key=settings.openrouter_api_key,
        base_url=OPENROUTER_BASE_URL,
        temperature=0,
        timeout=90,
        max_retries=2,
        default_headers={"X-Title": "Talent Market Scout"},
    )


class OpenRouterLLM:
    def __init__(self, settings: Settings) -> None:
        self.primary = make_chat_model(settings.model, settings)
        self.fallback: Optional[ChatOpenAI] = (
            make_chat_model(settings.fallback_model, settings) if settings.fallback_model else None
        )

    def structured(self, schema: Type[BaseModel]) -> Runnable:
        def build(model: ChatOpenAI) -> Runnable:
            return model.with_structured_output(schema, method="function_calling").with_retry(
                stop_after_attempt=2
            )

        runnable = build(self.primary)
        return runnable.with_fallbacks([build(self.fallback)]) if self.fallback else runnable

    def with_tools(self, tools: List[BaseTool]) -> Runnable:
        runnable = self.primary.bind_tools(tools)
        return runnable.with_fallbacks([self.fallback.bind_tools(tools)]) if self.fallback else runnable
