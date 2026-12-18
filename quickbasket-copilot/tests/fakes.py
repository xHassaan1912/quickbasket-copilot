"""Offline fake chat model for unit tests (never accesses the network)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import uuid4

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolCall
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.prompt_values import PromptValue
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import ConfigDict, Field, PrivateAttr


def tool_call_reply(
    name: str,
    args: dict[str, Any],
    call_id: str | None = None,
    content: str = "",
) -> AIMessage:
    """Create a scripted AIMessage requesting a single tool call."""
    return AIMessage(
        content=content,
        tool_calls=[
            ToolCall(
                name=name,
                args=dict(args),
                id=call_id or f"call_{uuid4().hex[:8]}",
            )
        ],
    )


def _normalize_messages(value: Any) -> list[BaseMessage]:
    """Convert a string, PromptValue, or message sequence into a list of BaseMessage."""
    if isinstance(value, PromptValue):
        return list(value.to_messages())
    if isinstance(value, str):
        return [HumanMessage(content=value)]
    if isinstance(value, BaseMessage):
        return [value]
    if isinstance(value, Sequence):
        result: list[BaseMessage] = []
        for item in value:
            if isinstance(item, BaseMessage):
                result.append(item)
            elif isinstance(item, str):
                result.append(HumanMessage(content=item))
            else:
                result.append(HumanMessage(content=str(item)))
        return result
    return [HumanMessage(content=str(value))]


class FakeChatModel(BaseChatModel):
    """Scripted offline chat model compatible with LangChain 1.x create_agent."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    replies: list[str | AIMessage] = Field(default_factory=list)
    structured_replies: list[Any] = Field(default_factory=list)
    calls: list[list[BaseMessage]] = Field(default_factory=list)
    bound_tools: list[Any] = Field(default_factory=list)

    _reply_index: int = PrivateAttr(default=0)
    _structured_index: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        """Return identifier for this fake chat model."""
        return "quickbasket-fake-chat-model"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Record received messages and return the next scripted reply."""
        self.calls.append(list(messages))
        if self._reply_index >= len(self.replies):
            raise IndexError("FakeChatModel has no more scripted replies.")

        scripted = self.replies[self._reply_index]
        self._reply_index += 1

        if isinstance(scripted, AIMessage):
            message = scripted.model_copy(deep=True)
        else:
            message = AIMessage(content=str(scripted))

        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> FakeChatModel:
        """Record bound tools and return self so create_agent can call tools."""
        self.bound_tools = list(tools)
        return self

    def with_structured_output(
        self,
        schema: Any,
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        """Return a Runnable that records calls and yields scripted structured objects."""

        def _invoke_structured(input_value: Any) -> Any:
            self.calls.append(_normalize_messages(input_value))
            if self._structured_index >= len(self.structured_replies):
                raise IndexError("FakeChatModel has no more scripted structured replies.")
            result = self.structured_replies[self._structured_index]
            self._structured_index += 1
            return result

        return RunnableLambda(_invoke_structured)
