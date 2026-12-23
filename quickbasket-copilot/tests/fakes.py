"""Offline fakes (chat model, embeddings, in-memory Pinecone) for unit tests."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import math
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings.fake import DeterministicFakeEmbedding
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


ScriptedChatModel = FakeChatModel


def fake_embeddings(size: int = 64) -> DeterministicFakeEmbedding:
    """Return a deterministic offline fake embedding model (P4)."""
    return DeterministicFakeEmbedding(size=size)


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(dot / (norm_a * norm_b))


def _matches_filter(metadata: dict[str, Any], flt: dict[str, Any] | None) -> bool:
    """Evaluate simple exact-match Pinecone metadata filters."""
    if not flt:
        return True
    for key, expected in flt.items():
        if isinstance(expected, dict) and "$eq" in expected:
            if metadata.get(key) != expected["$eq"]:
                return False
        elif metadata.get(key) != expected:
            return False
    return True


class _ImmediateResult:
    """Synchronous stand-in for Pinecone async_req ApplyResult objects."""

    def __init__(self, value: Any) -> None:
        self._value = value

    def get(self) -> Any:
        """Return the already-computed result."""
        return self._value


class _FakeIndexList(list[SimpleNamespace]):
    """List wrapper matching Pinecone SDK list_indexes().names() helper."""

    def names(self) -> list[str]:
        """Return all index names in this list."""
        return [item.name for item in self]


class FakePineconeIndex:
    """In-memory Pinecone index compatible with PineconeVectorStore."""

    def __init__(self, name: str, dimension: int, metric: str = "cosine") -> None:
        self.name = name
        self.dimension = dimension
        self.metric = metric
        self.config = SimpleNamespace(host=f"memory://{name}", api_key="fake-memory-key")
        self._namespaces: dict[str, dict[str, tuple[list[float], dict[str, Any]]]] = {}

    def upsert(
        self,
        vectors: Iterable[Any],
        namespace: str | None = None,
        async_req: bool = False,
        **kwargs: Any,
    ) -> Any:
        """Store vector tuples or dicts into the specified namespace."""
        ns = namespace or ""
        bucket = self._namespaces.setdefault(ns, {})
        count = 0
        for item in vectors:
            if isinstance(item, dict):
                vec_id = str(item["id"])
                values = [float(v) for v in item["values"]]
                metadata = dict(item.get("metadata") or {})
            else:
                vec_id = str(item[0])
                values = [float(v) for v in item[1]]
                metadata = dict(item[2]) if len(item) > 2 and item[2] is not None else {}
            if len(values) != self.dimension:
                raise ValueError(
                    f"Vector dimension {len(values)} does not match index dimension {self.dimension}."
                )
            bucket[vec_id] = (values, metadata)
            count += 1
        result = {"upserted_count": count}
        return _ImmediateResult(result) if async_req else result

    def query(
        self,
        vector: Sequence[float],
        top_k: int = 3,
        namespace: str | None = None,
        include_metadata: bool = True,
        filter: dict[str, Any] | None = None,  # noqa: A002
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Return the top_k nearest vectors by cosine similarity."""
        ns = namespace or ""
        bucket = self._namespaces.get(ns, {})
        query_vec = [float(v) for v in vector]
        scored: list[tuple[float, str, dict[str, Any]]] = []
        for vec_id, (stored_vec, metadata) in bucket.items():
            if not _matches_filter(metadata, filter):
                continue
            score = _cosine_similarity(query_vec, stored_vec)
            scored.append((score, vec_id, metadata))

        scored.sort(key=lambda entry: entry[0], reverse=True)
        matches: list[dict[str, Any]] = []
        for score, vec_id, metadata in scored[:top_k]:
            match: dict[str, Any] = {"id": vec_id, "score": score}
            if include_metadata:
                match["metadata"] = dict(metadata)
            matches.append(match)
        return {"matches": matches, "namespace": ns}

    def delete(
        self,
        ids: Sequence[str] | None = None,
        delete_all: bool = False,
        namespace: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Delete all vectors or specific vector IDs from a namespace."""
        ns = namespace or ""
        if delete_all:
            self._namespaces.pop(ns, None)
        elif ids is not None:
            bucket = self._namespaces.get(ns, {})
            for vec_id in ids:
                bucket.pop(str(vec_id), None)
        return {}

    def describe_index_stats(self) -> dict[str, Any]:
        """Return namespace counts and total vector count."""
        namespaces = {
            ns: {"vector_count": len(entries)}
            for ns, entries in self._namespaces.items()
        }
        total = sum(len(entries) for entries in self._namespaces.values())
        return {
            "dimension": self.dimension,
            "namespaces": namespaces,
            "total_vector_count": total,
        }


class FakePineconeClient:
    """In-memory Pinecone client fake for offline unit tests (no network calls)."""

    def __init__(self) -> None:
        self._indexes: dict[str, FakePineconeIndex] = {}

    def has_index(self, name: str) -> bool:
        """Return True if an index with this name exists."""
        return name in self._indexes

    def list_indexes(self) -> _FakeIndexList:
        """Return descriptors for all in-memory indexes."""
        return _FakeIndexList(
            SimpleNamespace(
                name=idx.name,
                dimension=idx.dimension,
                metric=idx.metric,
                host=idx.config.host,
                status={"ready": True},
            )
            for idx in self._indexes.values()
        )

    def create_index(
        self,
        name: str,
        dimension: int,
        metric: str = "cosine",
        spec: Any = None,
        **kwargs: Any,
    ) -> None:
        """Create a new in-memory index with the given dimension and metric."""
        if name in self._indexes:
            raise ValueError(f"Index '{name}' already exists.")
        self._indexes[name] = FakePineconeIndex(name=name, dimension=dimension, metric=metric)

    def delete_index(self, name: str) -> None:
        """Delete an in-memory index if it exists."""
        if name not in self._indexes:
            raise KeyError(f"Index '{name}' not found.")
        del self._indexes[name]

    def describe_index(self, name: str) -> SimpleNamespace:
        """Return metadata describing an existing in-memory index."""
        if name not in self._indexes:
            raise KeyError(f"Index '{name}' not found.")
        idx = self._indexes[name]
        return SimpleNamespace(
            name=idx.name,
            dimension=idx.dimension,
            metric=idx.metric,
            host=idx.config.host,
            status={"ready": True},
        )

    def Index(self, name: str | None = None, host: str | None = None) -> FakePineconeIndex:
        """Return the in-memory FakePineconeIndex handle by name or host."""
        if name is not None and name in self._indexes:
            return self._indexes[name]
        if host is not None:
            for idx in self._indexes.values():
                if idx.config.host == host:
                    return idx
        raise KeyError(f"Index '{name or host}' not found.")


def memory_pinecone() -> FakePineconeClient:
    """Create a fresh isolated in-memory Pinecone client for unit tests (P4)."""
    return FakePineconeClient()
