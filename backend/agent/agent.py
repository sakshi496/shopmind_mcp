"""
backend/agent/agent.py  --  ShopMind AI

The whole "brain" in one small class: a LangChain agent (Gemini + the tools).

    answer = ShopAgent().run(history, "set PRD-001 price to 2499", ctx)

The agent decides which tools to call, reads their results and writes the final
answer. The tools come from the MCP server (see mcp_tools.py) and are loaded for
every request, so they can collect product cards and changes in its ChatContext.
"""

import logging
from dataclasses import dataclass

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langgraph.errors import GraphRecursionError

from backend.agent.mcp_tools import load_tools
from backend.agent.prompts import SYSTEM_PROMPT
from backend.agent.tools import ChatContext
from backend.config import get_settings
from backend.exceptions import (
    AIConfigurationError, AIEmptyResponseError, AIRateLimitError, AIUnavailableError, AppError,
)

logger = logging.getLogger("shopmind.agent")

MAX_STEPS = 12          # model/tool rounds allowed for one message (stops endless loops)


@dataclass
class ChatTurn:
    role: str           # "user" or "assistant"
    content: str


def _build_model() -> BaseChatModel:
    from langchain_google_genai import ChatGoogleGenerativeAI    # imported late: tests never need it

    settings = get_settings()
    if settings.gemini_api_key is None:
        raise AIConfigurationError("GEMINI_API_KEY is not set on the server.")
    options = {
        "model": settings.gemini_chat_model,
        "google_api_key": settings.gemini_api_key.get_secret_value(),
        "max_output_tokens": settings.gemini_max_output_tokens,
        "timeout": settings.gemini_timeout_seconds,
        "max_retries": settings.gemini_max_retries,
    }
    if settings.gemini_temperature is not None:
        options["temperature"] = settings.gemini_temperature
    return ChatGoogleGenerativeAI(**options)


def _translate_error(exc: Exception) -> AppError:
    """Map a Gemini / network failure to one of our clean HTTP errors."""
    text = str(exc).lower()
    if any(word in text for word in ("429", "quota", "resource_exhausted", "rate limit")):
        return AIRateLimitError()
    if any(word in text for word in ("api key", "api_key", "permission_denied", "unauthenticated", "403", "401")):
        return AIConfigurationError("The Gemini API key was not accepted.")
    if "not found" in text and "model" in text:
        return AIConfigurationError("The configured Gemini model was not found. Check GEMINI_CHAT_MODEL.")
    return AIUnavailableError()


class ShopAgent:
    def __init__(self, model: BaseChatModel | None = None):
        self._model = model

    @property
    def model(self) -> BaseChatModel:
        if self._model is None:
            self._model = _build_model()
        return self._model

    def run(self, history: list[ChatTurn], message: str, ctx: ChatContext) -> str:
        messages = [(turn.role, turn.content) for turn in history] + [("user", message)]
        try:
            agent = create_agent(self.model, load_tools(ctx), system_prompt=SYSTEM_PROMPT)
            result = agent.invoke({"messages": messages}, config={"recursion_limit": MAX_STEPS * 2 + 1})
        except GraphRecursionError as exc:
            logger.warning("agent stopped after too many steps")
            raise AIEmptyResponseError("That request needed too many steps. Please ask for one thing at a time.") from exc
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("agent failed")
            raise _translate_error(exc) from exc

        answer = (result["messages"][-1].text or "").strip()
        if not answer:
            raise AIEmptyResponseError()
        return answer
