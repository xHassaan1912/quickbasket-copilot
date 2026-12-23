"""Offline unit tests for Feature 4: Help center knowledge base (rules K1 to K8, Pinecone)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.documents import Document
import pytest

from tests.fakes import fake_embeddings, memory_pinecone

HELP_DIR = Path(__file__).resolve().parent.parent / "data" / "help"


def test_K1_load_help_pages_reads_20_pages_with_file_and_title() -> None:
    """K1-a: load_help_pages loads all 20 Markdown help pages with file and # title metadata."""
    from copilot.knowledge import load_help_pages

    pages = load_help_pages(HELP_DIR)
    assert len(pages) == 20
    assert all(isinstance(page, Document) for page in pages)

    by_file = {page.metadata["file"]: page for page in pages}
    assert "03-delivery-times-and-fees.md" in by_file
    assert by_file["03-delivery-times-and-fees.md"].metadata["title"] == "Delivery times and fees"
    assert "08-refund-time-limits.md" in by_file
    assert by_file["08-refund-time-limits.md"].metadata["title"] == "Refund time limits"
    assert "19-aam-sawalat.md" in by_file
    assert "Aam sawalat" in by_file["19-aam-sawalat.md"].metadata["title"]


def test_K2a_split_pages_preserves_headings_and_source_metadata() -> None:
    """K2-a: split_pages splits at ## headings and formats source as 'Title › Heading'."""
    from copilot.knowledge import load_help_pages, split_pages

    pages = load_help_pages(HELP_DIR)
    delivery_page = [p for p in pages if p.metadata["file"] == "03-delivery-times-and-fees.md"]
    chunks = split_pages(delivery_page, max_chars=800)

    assert len(chunks) == 3
    sources = [c.metadata["source"] for c in chunks]
    assert sources == [
        "Delivery times and fees › Delivery hours",
        "Delivery times and fees › Delivery fee",
        "Delivery times and fees › Same day and next day",
    ]
    for chunk in chunks:
        assert chunk.metadata["file"] == "03-delivery-times-and-fees.md"
        assert chunk.metadata["title"] == "Delivery times and fees"
        assert chunk.metadata["heading"]
        assert len(chunk.page_content) <= 800


def test_K2b_split_pages_enforces_800_char_boundary_with_overlap() -> None:
    """K2-b: Sections of 799 and 800 chars stay single chunks; 801 chars splits into <=800 chunks."""
    from copilot.knowledge import split_pages

    body_799 = "a" * 799
    body_800 = "b" * 800
    body_801 = ("word " * 165).strip()  # > 800 chars
    assert len(body_801) > 800

    doc = Document(
        page_content=(
            "# Long policy\n\n"
            f"## Exactly 799\n{body_799}\n\n"
            f"## Exactly 800\n{body_800}\n\n"
            f"## Over 800\n{body_801}\n"
        ),
        metadata={"file": "99-long.md", "title": "Long policy"},
    )
    chunks = split_pages([doc], max_chars=800)

    c799 = [c for c in chunks if c.metadata["heading"] == "Exactly 799"]
    c800 = [c for c in chunks if c.metadata["heading"] == "Exactly 800"]
    c801 = [c for c in chunks if c.metadata["heading"] == "Over 800"]

    assert len(c799) == 1
    assert len(c800) == 1
    assert len(c801) >= 2
    assert all(len(c.page_content) <= 800 for c in chunks)
    assert all(c.metadata["source"] == "Long policy › Over 800" for c in c801)


def test_K2c_split_pages_handles_page_without_subheadings() -> None:
    """Edge case: A Markdown page with only # Title and no ## headings still produces a valid chunk."""
    from copilot.knowledge import split_pages

    doc = Document(
        page_content="# Quick note\n\nOffice orders are welcome with 24 hours notice.",
        metadata={"file": "18-office-and-bulk-orders.md", "title": "Quick note"},
    )
    chunks = split_pages([doc], max_chars=800)

    assert len(chunks) == 1
    assert chunks[0].metadata["file"] == "18-office-and-bulk-orders.md"
    assert chunks[0].metadata["title"] == "Quick note"
    assert chunks[0].metadata["source"].startswith("Quick note")


def test_K3_K4_build_index_creates_cosine_index_and_stores_chunks() -> None:
    """K3-a & K4-a: build_index creates a cosine Pinecone index matching embedding dim and stores chunks."""
    from copilot.knowledge import build_index

    client = memory_pinecone()
    embeddings = fake_embeddings(size=64)

    summary = build_index(
        client=client,
        embeddings=embeddings,
        collection="quickbasket-help",
        folder=HELP_DIR,
    )

    assert summary["pages"] == 20
    assert summary["chunks"] >= 20
    assert client.has_index("quickbasket-help") is True
    desc = client.describe_index("quickbasket-help")
    assert desc.dimension == 64
    assert desc.metric == "cosine"
    stats = client.Index("quickbasket-help").describe_index_stats()
    assert stats["total_vector_count"] == summary["chunks"]


def test_K5a_build_index_rebuild_is_idempotent_without_duplicates() -> None:
    """K5-a: Running build_index twice returns identical counts and leaves zero duplicate vectors."""
    from copilot.knowledge import build_index

    client = memory_pinecone()
    embeddings = fake_embeddings(size=64)

    first = build_index(client=client, embeddings=embeddings, collection="quickbasket-help", folder=HELP_DIR)
    second = build_index(client=client, embeddings=embeddings, collection="quickbasket-help", folder=HELP_DIR)

    assert first == second
    stats = client.Index("quickbasket-help").describe_index_stats()
    assert stats["total_vector_count"] == second["chunks"]


def test_K6_search_returns_top_3_best_first_with_source_file_score() -> None:
    """K6-a: HelpSearch.search returns at most 3 results best-first with text, source, file, score."""
    from copilot.knowledge import HelpSearch, build_index

    client = memory_pinecone()
    embeddings = fake_embeddings(size=64)
    build_index(client=client, embeddings=embeddings, collection="quickbasket-help", folder=HELP_DIR)

    searcher = HelpSearch(
        client=client,
        embeddings=embeddings,
        collection="quickbasket-help",
        min_score=0.6,
    )
    exact_chunk = (
        "The delivery fee is Rs 150 per order. "
        "Delivery is free when the items in your order cost Rs 5,000 or more."
    )
    response = searcher.search(exact_chunk)

    assert response["found"] is True
    assert response["error"] is None
    assert 1 <= len(response["results"]) <= 3

    scores = [item["score"] for item in response["results"]]
    assert scores == sorted(scores, reverse=True)

    top = response["results"][0]
    assert top["file"] == "03-delivery-times-and-fees.md"
    assert top["source"] == "Delivery times and fees › Delivery fee"
    assert top["score"] == pytest.approx(1.0, abs=1e-4)
    assert "Rs 150" in top["text"]


def test_K7_search_respects_min_score_cutoff_and_empty_query() -> None:
    """K7-a: Best score below min_score returns found=False and empty results; empty query also safe."""
    from copilot.knowledge import HelpSearch, build_index

    client = memory_pinecone()
    embeddings = fake_embeddings(size=64)
    build_index(client=client, embeddings=embeddings, collection="quickbasket-help", folder=HELP_DIR)

    searcher = HelpSearch(
        client=client,
        embeddings=embeddings,
        collection="quickbasket-help",
        min_score=0.6,
    )

    # Empty query must not crash or return weak matches
    empty_res = searcher.search("   ")
    assert empty_res == {"found": False, "results": [], "error": None}

    # Unrelated query with deterministic fake embeddings scores well below 0.6
    miss_res = searcher.search("Do you have a shop in Lahore or sell birthday cakes?")
    assert miss_res["found"] is False
    assert miss_res["results"] == []
    assert miss_res["error"] is None


def test_K8_search_handles_pinecone_or_embedding_error_gracefully() -> None:
    """K8-a: If Pinecone raises an exception, HelpSearch.search returns found=False with clear error."""
    from copilot.knowledge import HelpSearch

    class BrokenPineconeClient:
        def Index(self, name: str | None = None, host: str | None = None) -> Any:
            raise RuntimeError("Pinecone cluster unreachable")

    searcher = HelpSearch(
        client=BrokenPineconeClient(),
        embeddings=fake_embeddings(size=64),
        collection="quickbasket-help",
        min_score=0.6,
    )
    response = searcher.search("How much is delivery?")

    assert response["found"] is False
    assert response["results"] == []
    assert response["error"] is not None
    assert "unreachable" in response["error"].lower() or "help center" in response["error"].lower()


def test_K5b_cli_rebuild_index_prints_pages_and_chunks(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """K5-b: `python -m copilot.cli rebuild-index` rebuilds index and prints page and chunk counts."""
    import copilot.cli as cli

    client = memory_pinecone()
    embeddings = fake_embeddings(size=64)

    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setattr(cli, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(
        cli,
        "pinecone_settings",
        lambda: {
            "index_name": "quickbasket-help",
            "cloud": "aws",
            "region": "us-east-1",
            "embedding_dim": 64,
            "min_score": 0.6,
        },
    )

    exit_code = cli.main(["rebuild-index", "--folder", str(HELP_DIR)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "20 pages" in captured.out
    assert "chunks" in captured.out
    assert client.has_index("quickbasket-help") is True
