# Plan: Help center knowledge base (RAG)

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build `copilot/knowledge.py` using `langchain-text-splitters` (`MarkdownHeaderTextSplitter` followed by `RecursiveCharacterTextSplitter` with `chunk_size=max_chars`, `chunk_overlap=100`) and `langchain-pinecone` (`PineconeVectorStore`) backed by `pinecone` (`ServerlessSpec`, cosine metric, `EMBEDDING_DIM=768` for `gemini-embedding-001`). Never import `langchain-community`. Provide `load_help_pages`, `split_pages`, `build_index`, and `HelpSearch`, plus a `rebuild-index` subcommand in `copilot/cli.py`. Keep all unit tests 100% offline using `fake_embeddings()` and `memory_pinecone()` from `tests/fakes.py`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | new | Load Markdown help pages, split into heading-aware chunks (≤800 chars), rebuild Pinecone index, and run scored semantic search with cutoff and error handling |
| `copilot/cli.py` | changed | Add `rebuild-index` subcommand calling `build_index` with `get_vector_client()`, `get_embeddings()`, and `pinecone_settings()` |
| `tests/test_knowledge.py` | new | 9 offline unit tests covering K1–K8 and `cli rebuild-index` using `fake_embeddings()` and `memory_pinecone()` |

## 3. Data
Each chunk stored in Pinecone is a LangChain `Document` with:
```python
Document(
    page_content="The delivery fee is Rs 150 per order. Delivery is free when the items in your order cost Rs 5,000 or more.",
    metadata={
        "file": "03-delivery-times-and-fees.md",
        "title": "Delivery times and fees",
        "heading": "Delivery fee",
        "source": "Delivery times and fees › Delivery fee",
    },
)
```
Search return shape (`HelpSearch.search(query)`):
```python
{
    "found": True,
    "results": [
        {
            "text": "The delivery fee is Rs 150 per order...",
            "source": "Delivery times and fees › Delivery fee",
            "file": "03-delivery-times-and-fees.md",
            "score": 0.9998,
        }
    ],
    "error": None,
}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | folder path | `list[Document]` sorted by filename, metadata `file` and `title` (`# ` heading) | K1 |
| `split_pages(pages, max_chars=800)` | `list[Document]`, `max_chars` | `list[Document]` split at `## ` headings then ≤ `max_chars` with overlap 100; metadata `file`, `title`, `heading`, `source` | K2 |
| `build_index(client, embeddings, collection="quickbasket-help", folder="data/help", cloud="aws", region="us-east-1")` | Pinecone client, `Embeddings`, index name, folder | Deletes existing index if present, creates cosine index with detected embedding dimension, upserts all chunks, returns `{"pages": int, "chunks": int}` | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket-help", min_score=0.6)` | Pinecone client, `Embeddings`, index name, `min_score` | Search object exposing `.search(query)` | K3, K4, K6, K7, K8 |
| `HelpSearch.search(query)` | query string | `{"found": bool, "results": list[dict], "error": str \| None}` (top 3 best-first, `found=False` below `min_score` or on error) | K6, K7, K8 |
| `_cmd_rebuild_index()` (`copilot/cli.py`) | CLI args (`--folder`, `--collection`) | Prints pages & chunks rebuilt and exits 0 (or prints error and exits 1) | K5 |

## 5. Screens
Terminal CLI command only (`python -m copilot.cli rebuild-index`):
```text
Rebuilt help index 'quickbasket-help': 20 pages, 54 chunks.
```

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1_load_help_pages_reads_20_pages_with_file_and_title` | K1-a | `tests/test_knowledge.py` |
| `test_K2a_split_pages_preserves_headings_and_source_metadata` | K2-a | `tests/test_knowledge.py` |
| `test_K2b_split_pages_enforces_800_char_boundary_with_overlap` | K2-b | `tests/test_knowledge.py` |
| `test_K2c_split_pages_handles_page_without_subheadings` | Edge case | `tests/test_knowledge.py` |
| `test_K3_K4_build_index_creates_cosine_index_and_stores_chunks` | K3-a, K4-a | `tests/test_knowledge.py` |
| `test_K5a_build_index_rebuild_is_idempotent_without_duplicates` | K5-a | `tests/test_knowledge.py` |
| `test_K6_search_returns_top_3_best_first_with_source_file_score` | K6-a | `tests/test_knowledge.py` |
| `test_K7_search_respects_min_score_cutoff_and_empty_query` | K7-a, Edge case | `tests/test_knowledge.py` |
| `test_K8_search_handles_pinecone_or_embedding_error_gracefully` | K8-a | `tests/test_knowledge.py` |
| `test_K5b_cli_rebuild_index_prints_pages_and_chunks` | K5-b | `tests/test_knowledge.py` |

## 7. Risks
- **Pinecone index name rules:** Pinecone Serverless index names allow only lowercase alphanumeric characters and hyphens (`quickbasket-help`, never underscores). Default `collection="quickbasket-help"` and normalize underscores to hyphens only if needed or document clearly.
- **Pinecone index readiness lag on cloud rebuild:** After `create_index` on Pinecone Cloud, poll `describe_index(name).status["ready"]` briefly (with a small bounded sleep when not ready) before upserting; in `memory_pinecone()`, `status["ready"]` is immediately `True` so tests stay instant.
- **`MIN_SCORE` tuning:** Default `0.6` will be empirically checked against `evals/help_cases.jsonl` (E1) and `evals/handover_cases.jsonl` (E2) during Feature 8 and updated here if tuned.
