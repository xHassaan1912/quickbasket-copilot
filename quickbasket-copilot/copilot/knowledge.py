"""Help center RAG knowledge base backed by Pinecone and LangChain text splitters."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_pinecone import PineconeVectorStore
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from pinecone import ServerlessSpec

DEFAULT_HELP_FOLDER = "data/help"
DEFAULT_COLLECTION = "quickbasket-help"
DEFAULT_MAX_CHARS = 800
DEFAULT_CHUNK_OVERLAP = 100
DEFAULT_MIN_SCORE = 0.6
DEFAULT_TOP_K = 3
_INDEX_READY_TIMEOUT_S = 60.0


def _resolve_help_folder(folder: str | Path) -> Path:
    """Resolve the help center directory without mutating files on disk."""
    path = Path(folder)
    if path.exists():
        return path
    if str(folder) == DEFAULT_HELP_FOLDER:
        fallback = Path(__file__).resolve().parent.parent / "data" / "help"
        if fallback.exists():
            return fallback
    return path


def _extract_markdown_title(text: str, fallback: str) -> str:
    """Extract the first top-level Markdown heading ('# Title') or fall back to filename."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("## "):
            title = stripped[2:].strip()
            if title:
                return title
    return fallback


def load_help_pages(folder: str | Path = DEFAULT_HELP_FOLDER) -> list[Document]:
    """Load all Markdown help pages from folder as LangChain Documents (K1)."""
    resolved = _resolve_help_folder(folder)
    if not resolved.exists():
        raise FileNotFoundError(f"Help folder not found: {resolved}")

    pages: list[Document] = []
    for md_path in sorted(resolved.glob("*.md")):
        content = md_path.read_text(encoding="utf-8").strip()
        title = _extract_markdown_title(content, fallback=md_path.stem)
        pages.append(
            Document(
                page_content=content,
                metadata={
                    "file": md_path.name,
                    "title": title,
                },
            )
        )
    return pages


def split_pages(pages: list[Document], max_chars: int = DEFAULT_MAX_CHARS) -> list[Document]:
    """Split help pages at '##' headings, then enforce max_chars with overlap (K2)."""
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[("#", "doc_title"), ("##", "heading")],
        strip_headers=True,
    )
    overlap = min(DEFAULT_CHUNK_OVERLAP, max(0, max_chars // 4))
    char_splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=overlap,
    )

    chunks: list[Document] = []
    for page in pages:
        file_name = str(page.metadata.get("file", ""))
        title = str(page.metadata.get("title", "")).strip() or _extract_markdown_title(
            page.page_content, fallback=file_name
        )

        sections = header_splitter.split_text(page.page_content)
        if not sections:
            body = page.page_content.strip()
            if body:
                sections = [Document(page_content=body, metadata={})]

        for section in sections:
            body = section.page_content.strip()
            if not body:
                continue
            heading = str(section.metadata.get("heading", "")).strip() or "Overview"
            source = f"{title} › {heading}"

            sub_texts = [body] if len(body) <= max_chars else char_splitter.split_text(body)
            for sub_text in sub_texts:
                cleaned = sub_text.strip()
                if not cleaned:
                    continue
                chunks.append(
                    Document(
                        page_content=cleaned,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": source,
                        },
                    )
                )
    return chunks


def _is_index_ready(description: Any) -> bool:
    """Return True when a Pinecone index description reports ready status."""
    status = getattr(description, "status", None)
    if isinstance(status, dict):
        return bool(status.get("ready", True))
    ready_attr = getattr(status, "ready", None)
    if ready_attr is not None:
        return bool(ready_attr)
    return True


def _wait_for_index_ready(client: Any, index_name: str) -> None:
    """Poll Pinecone describe_index briefly until the newly created index is ready."""
    if not hasattr(client, "describe_index"):
        return
    deadline = time.monotonic() + _INDEX_READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if _is_index_ready(client.describe_index(index_name)):
            return
        time.sleep(1.0)


def build_index(
    client: Any,
    embeddings: Embeddings,
    collection: str = DEFAULT_COLLECTION,
    folder: str | Path = DEFAULT_HELP_FOLDER,
    cloud: str = "aws",
    region: str = "us-east-1",
) -> dict[str, int]:
    """Delete and recreate the Pinecone help index and store every help chunk (K3-K5)."""
    pages = load_help_pages(folder)
    chunks = split_pages(pages, max_chars=DEFAULT_MAX_CHARS)

    probe_dim = len(embeddings.embed_query("QuickBasket help center index probe"))

    if client.has_index(collection):
        client.delete_index(collection)
        deadline = time.monotonic() + _INDEX_READY_TIMEOUT_S
        while client.has_index(collection) and time.monotonic() < deadline:
            time.sleep(1.0)

    client.create_index(
        name=collection,
        dimension=probe_dim,
        metric="cosine",
        spec=ServerlessSpec(cloud=cloud, region=region),
    )
    _wait_for_index_ready(client, collection)

    if chunks:
        index = client.Index(collection)
        vector_store = PineconeVectorStore(index=index, embedding=embeddings)
        ids = [f"{chunk.metadata.get('file', 'help')}::{idx}" for idx, chunk in enumerate(chunks)]
        vector_store.add_documents(chunks, ids=ids, async_req=False)

    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Semantic search over the Pinecone help center index with score cutoff (K6-K8)."""

    def __init__(
        self,
        client: Any,
        embeddings: Embeddings,
        collection: str = DEFAULT_COLLECTION,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> None:
        """Bind this search instance to a Pinecone client, embeddings, index, and min_score."""
        self._client = client
        self._embeddings = embeddings
        self._collection = collection
        self._min_score = float(min_score)

    def search(self, query: str) -> dict[str, Any]:
        """Return up to 3 matching help chunks best-first, or found=False below min_score."""
        if not isinstance(query, str) or not query.strip():
            return {"found": False, "results": [], "error": None}

        try:
            index = self._client.Index(self._collection)
            vector_store = PineconeVectorStore(index=index, embedding=self._embeddings)
            raw_hits = vector_store.similarity_search_with_score(
                query.strip(),
                k=DEFAULT_TOP_K,
            )
        except Exception as exc:  # noqa: BLE001
            return {
                "found": False,
                "results": [],
                "error": f"Help center search unavailable: {exc}",
            }

        sorted_hits = sorted(raw_hits, key=lambda pair: float(pair[1]), reverse=True)
        if not sorted_hits or float(sorted_hits[0][1]) < self._min_score:
            return {"found": False, "results": [], "error": None}

        results: list[dict[str, Any]] = []
        for doc, score in sorted_hits[:DEFAULT_TOP_K]:
            results.append(
                {
                    "text": doc.page_content,
                    "source": str(doc.metadata.get("source", "")),
                    "file": str(doc.metadata.get("file", "")),
                    "score": round(float(score), 4),
                }
            )
        return {"found": True, "results": results, "error": None}
