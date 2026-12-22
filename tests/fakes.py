"""
tests/fakes.py  --  a fake Gemini for the chatbot tests.

ScriptedModel plays the part of the model. You give it the replies it should
produce, in order. A reply is either text (the final answer) or a tool call
(the model asking the agent to run a tool). The REAL agent, the REAL tools and
the REAL database do everything else, so these tests exercise the same code the
chatbot runs in production, without calling (or paying for) Gemini.

    fakes.script(tool_call("update_product", identifier="PRD-001", price=999), say("Done."))
"""

import uuid
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field


def say(text: str) -> AIMessage:
    """The model writes its final answer."""
    return AIMessage(content=text)


def tool_call(name: str, **args: Any) -> AIMessage:
    """The model asks for one tool to be run."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": uuid.uuid4().hex[:12]}])


class ScriptedModel(BaseChatModel):
    script: list[Any] = Field(default_factory=list)        # replies still to give
    calls: list[Any] = Field(default_factory=list)         # what the agent sent the model, one list per call
    error: Exception | None = None                         # set it to make every call fail

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def bind_tools(self, tools, **kwargs):                  # the agent binds its tools; a fake needs no schema
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls.append(list(messages))
        if self.error is not None:
            raise self.error
        if not self.script:
            raise AssertionError("ScriptedModel ran out of replies: the agent asked the model more often than the test expected")
        return ChatResult(generations=[ChatGeneration(message=self.script.pop(0))])

    # ----------------------------------------------------------- inspection helpers
    @property
    def last_messages(self) -> list[Any]:
        return self.calls[-1]

    def tool_results(self) -> list[str]:
        """Text of every tool result the model has been shown so far."""
        seen = []
        for message in self.last_messages:
            if message.type == "tool":
                seen.append(message.text)
        return seen
