"""Setup verification tests for S1 to S7 (offline, never calls the real model)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain.messages import AIMessage, HumanMessage, ToolMessage
from langchain.tools import tool
from pydantic import BaseModel

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_S7a_data_files_load() -> None:
    """Data files exist and contain 25 orders, 20 products, and non-empty policies."""
    orders = json.loads((DATA_DIR / "orders.json").read_text(encoding="utf-8"))
    products = json.loads((DATA_DIR / "products.json").read_text(encoding="utf-8"))
    policies = (DATA_DIR / "policies.md").read_text(encoding="utf-8")

    assert len(orders) == 25
    assert len(products) == 20
    assert len(policies.strip()) > 0


def test_S7b_fake_model_works_inside_agent_with_tool() -> None:
    """FakeChatModel executes a scripted tool call inside create_agent and records calls."""
    from tests.fakes import FakeChatModel, tool_call_reply

    @tool
    def lookup_item(code: str) -> str:
        """Return a fixed description for a test item code."""
        return f"Item {code}: Basmati Rice 5kg"

    fake_model = FakeChatModel(
        replies=[
            tool_call_reply("lookup_item", {"code": "G-201"}),
            "Found G-201: Basmati Rice 5kg.",
        ]
    )
    agent = create_agent(model=fake_model, tools=[lookup_item])

    result = agent.invoke({"messages": [HumanMessage(content="Check item G-201")]})
    messages = result["messages"]

    tool_messages = [m for m in messages if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    assert "Basmati Rice 5kg" in str(tool_messages[0].content)

    assert isinstance(messages[-1], AIMessage)
    assert "Basmati Rice 5kg" in str(messages[-1].content)

    assert len(fake_model.calls) == 2
    assert any(isinstance(m, ToolMessage) for m in fake_model.calls[1])


def test_S6_fake_model_supports_structured_output() -> None:
    """FakeChatModel returns scripted Pydantic objects via with_structured_output."""
    from tests.fakes import FakeChatModel

    class SampleTriage(BaseModel):
        category: str
        priority: str

    scripted = SampleTriage(category="refund", priority="high")
    fake_model = FakeChatModel(structured_replies=[scripted])
    structured_runnable = fake_model.with_structured_output(SampleTriage)

    output = structured_runnable.invoke([HumanMessage(content="My milk arrived spoiled")])

    assert output == scripted
    assert len(fake_model.calls) == 1


def test_S7c_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """store_today() and get_model() read environment settings without calling the network."""
    import copilot.config as config

    monkeypatch.setenv("STORE_TODAY", "2026-12-25")
    assert config.store_today() == "2026-12-25"

    captured: dict[str, Any] = {}

    def fake_init_chat_model(model: str, **kwargs: Any) -> dict[str, Any]:
        captured["model"] = model
        captured["kwargs"] = kwargs
        return {"model": model, "kwargs": kwargs}

    monkeypatch.setattr(config, "init_chat_model", fake_init_chat_model)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-only-fake-key")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    created = config.get_model()

    assert created["model"] == "google_genai:gemini-3.1-flash-lite"
    assert "temperature" not in captured["kwargs"]
    assert captured["kwargs"]["max_retries"] >= 1
    assert captured["kwargs"]["rate_limiter"] is not None
    assert captured["kwargs"]["rate_limiter"].requests_per_second == pytest.approx(0.1)


def test_S4_get_model_stops_clearly_when_key_or_model_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_model() raises a clear ValueError when GOOGLE_API_KEY or MODEL is missing."""
    import copilot.config as config

    monkeypatch.setattr(config, "_load_env", lambda: None)

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "should-be-ignored")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        config.get_model()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-only-fake-key")
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(ValueError, match="MODEL"):
        config.get_model()


def test_S4_rate_limiter_allows_initial_burst_without_cold_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rate limiter keeps REQUESTS_PER_MINUTE while pre-warming a small burst for tool turns."""
    import copilot.config as config

    captured: dict[str, Any] = {}

    def fake_init_chat_model(model: str, **kwargs: Any) -> dict[str, Any]:
        captured["kwargs"] = kwargs
        return {"model": model}

    monkeypatch.setattr(config, "init_chat_model", fake_init_chat_model)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-only-fake-key")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    config.get_model()

    limiter = captured["kwargs"]["rate_limiter"]
    assert limiter.requests_per_second == pytest.approx(0.1)
    assert limiter.acquire(blocking=False) is True
    assert limiter.acquire(blocking=False) is True
    assert limiter.acquire(blocking=False) is True
    assert limiter.acquire(blocking=False) is False


def test_P1_phase2_data_files_load_25_customers_and_20_help_pages() -> None:
    """P1: Phase 2 client files exist: 25 customers, 20 help pages, and 3 eval files."""
    customers = json.loads((DATA_DIR / "customers.json").read_text(encoding="utf-8"))
    help_pages = sorted((DATA_DIR / "help").glob("*.md"))
    evals_dir = DATA_DIR.parent / "evals"

    assert len(customers) == 25
    assert customers[0]["customer_id"] == "C-101"
    assert len(help_pages) == 20
    assert len((evals_dir / "help_cases.jsonl").read_text(encoding="utf-8").splitlines()) == 20
    assert len((evals_dir / "handover_cases.jsonl").read_text(encoding="utf-8").splitlines()) == 10
    assert len((evals_dir / "attacks_phase2.jsonl").read_text(encoding="utf-8").splitlines()) == 10


def test_P3a_get_embeddings_reads_settings_without_task_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P3: get_embeddings() configures gemini-embedding-001 with output_dimensionality and no task_type."""
    import copilot.config as config

    monkeypatch.setattr(config, "_load_env", lambda: None)
    captured: dict[str, Any] = {}

    def fake_google_embeddings(**kwargs: Any) -> dict[str, Any]:
        captured["kwargs"] = kwargs
        return {"embeddings": kwargs}

    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", fake_google_embeddings)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-only-fake-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    result = config.get_embeddings()

    assert result["embeddings"]["model"] == "gemini-embedding-001"
    assert result["embeddings"]["output_dimensionality"] == 768
    assert result["embeddings"]["google_api_key"] == "test-only-fake-key"
    assert "task_type" not in captured["kwargs"]

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        config.get_embeddings()


def test_P3b_get_vector_client_uses_pinecone_key_and_fails_clearly_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P3: get_vector_client() returns a Pinecone client and raises ValueError when key is missing."""
    import copilot.config as config

    monkeypatch.setattr(config, "_load_env", lambda: None)
    captured: dict[str, Any] = {}

    def fake_pinecone(**kwargs: Any) -> dict[str, Any]:
        captured["kwargs"] = kwargs
        return {"pinecone": kwargs}

    monkeypatch.setattr(config, "Pinecone", fake_pinecone)
    monkeypatch.delenv("PINECONE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="PINECONE_API_KEY"):
        config.get_vector_client()

    monkeypatch.setenv("PINECONE_API_KEY", "pcsk-fake-unit-test-key")
    client = config.get_vector_client()
    assert client["pinecone"]["api_key"] == "pcsk-fake-unit-test-key"


def test_P4a_fake_embeddings_and_memory_pinecone_roundtrip_offline() -> None:
    """P4: ScriptedChatModel, fake_embeddings(), and memory_pinecone() work offline with PineconeVectorStore."""
    from langchain_core.documents import Document
    from langchain_pinecone import PineconeVectorStore

    from tests.fakes import FakeChatModel, ScriptedChatModel, fake_embeddings, memory_pinecone

    assert ScriptedChatModel is FakeChatModel

    embeddings = fake_embeddings()
    vec1 = embeddings.embed_query("How much is delivery?")
    vec2 = embeddings.embed_query("How much is delivery?")
    assert len(vec1) == 64
    assert vec1 == vec2

    client = memory_pinecone()
    client.create_index(name="quickbasket-help", dimension=64, metric="cosine")
    assert client.has_index("quickbasket-help") is True

    store = PineconeVectorStore(index=client.Index("quickbasket-help"), embedding=embeddings)
    store.add_documents(
        [
            Document(
                page_content="Delivery fee is Rs 150 flat across Karachi.",
                metadata={"file": "03-delivery-times-and-fees.md", "source": "Delivery › Fees"},
            ),
            Document(
                page_content="Fresh items have a 1 day refund window.",
                metadata={"file": "08-refund-time-limits.md", "source": "Refunds › Fresh"},
            ),
        ]
    )

    hits = store.similarity_search_with_score("Delivery fee is Rs 150 flat across Karachi.", k=2)
    assert len(hits) == 2
    top_doc, top_score = hits[0]
    assert top_doc.metadata["file"] == "03-delivery-times-and-fees.md"
    assert top_score == pytest.approx(1.0, abs=1e-4)
