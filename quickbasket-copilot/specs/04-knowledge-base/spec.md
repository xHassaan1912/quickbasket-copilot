# Spec: Help center knowledge base (RAG)

- Feature: 04 Help center knowledge base
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers ask policy and FAQ questions (delivery fees, refund time limits, payment methods, kettle care, Roman Urdu FAQs) that live across 20 help center pages. Rather than pasting every page into every AI prompt, the knowledge base splits help pages into structured chunks, indexes their semantic embeddings in a Pinecone vector index, and retrieves only the top matching chunks with clear source citations—or returns "not found" when nothing is relevant.

## 2. User stories
- As a customer, I want my policy questions (in English or Roman Urdu) to be answered from the official help center with exact source citations like `Refund time limits › Fresh items`, so that I can trust the answer.
- As a customer asking something outside the help center (like "Do you have a shop in Lahore?"), I want the search to report "not found" instead of returning an unrelated page, so the assistant never guesses.
- As a QuickBasket developer, I want a single idempotent rebuild command that recreates the help index cleanly from the 20 help pages, so updating help content never leaves stale or duplicate chunks.

## 3. Rules
- **K1 (Single source of truth):** The 20 Markdown pages in the help center folder are the only source for help-center indexing. Each page has a main title (`# ` heading) and one or more sections.
- **K2 (Heading-aware chunking & 800-character limit):** Each help page is split at section headings (`## `) first. Any section longer than 800 characters is split further into chunks of at most 800 characters with a small overlap. Every chunk keeps its page file name, page title, section heading, and formatted source (`Title › Heading`).
- **K3 (Consistent embeddings):** Every indexed chunk and every search query is embedded with the same configured embedding model and vector dimension (768 dimensions for Gemini embeddings).
- **K4 (Pinecone vector index):** Chunks and their embeddings are stored in the configured Pinecone cosine index (with an isolated in-memory fake index used in offline unit tests).
- **K5 (Idempotent rebuild):** Running the rebuild command deletes/clears the existing index, recreates it with the exact embedding dimension, indexes all chunks from the help pages, and reports the number of pages and chunks. Running it twice produces the exact same page and chunk counts with no duplicates.
- **K6 (Top-3 search results with sources and scores):** Searching the help center returns at most 3 matching chunks ordered best-first, each containing its text, formatted source (`Title › Heading`), page file name, and similarity score.
- **K7 (Score cutoff / "not found"):** If even the highest-scoring chunk falls below the configured minimum score cutoff (`MIN_SCORE`), the search returns `found = false` and an empty result list instead of returning weak matches.
- **K8 (Graceful failure):** If the vector database or embedding service fails or cannot be reached, searching returns `found = false`, an empty result list, and a clear error message without crashing.

## 4. Acceptance criteria
- **K1-a:** Given the 20 help center pages (including `03-delivery-times-and-fees.md` titled `Delivery times and fees` and `08-refund-time-limits.md` titled `Refund time limits`), when loading the help pages, then 20 pages are returned, each with its file name and main title metadata.
- **K2-a:** Given `03-delivery-times-and-fees.md` with sections `Delivery hours`, `Delivery fee`, and `Same day and next day`, when splitting the page, then 3 chunks are produced with sources `Delivery times and fees › Delivery hours`, `Delivery times and fees › Delivery fee`, and `Delivery times and fees › Same day and next day`.
- **K2-b:** Given synthetic sections of length 799, 800, and 801 characters, when splitting with a maximum of 800 characters, then the 799- and 800-character sections stay single chunks while the 801-character section is split into multiple chunks each at most 800 characters long, preserving page file, title, heading, and source metadata on every chunk.
- **K3-a / K4-a:** Given the 20 help pages, an embedding model, and a Pinecone vector client, when building the index, then a cosine index matching the embedding dimension is created and populated with all chunks.
- **K5-a:** Given an already populated help index, when rebuilding the index a second time, then the returned page count (20) and chunk count are identical both times and the total stored vector count equals the single-build chunk count (no duplicates).
- **K6-a:** Given an indexed help center, when searching for the exact text of `Delivery times and fees › Delivery fee` ("The delivery fee is Rs 150 per order. Delivery is free when the items in your order cost Rs 5,000 or more."), then `found` is true, at most 3 results are returned sorted best-first, and the top result has file `03-delivery-times-and-fees.md`, source `Delivery times and fees › Delivery fee`, and a score near 1.0.
- **K7-a:** Given an indexed help center with `MIN_SCORE = 0.6`, when a query's best similarity score is 0.59 (below cutoff), then `found` is false and `results` is empty; when the best score is 0.60 or above (at or above cutoff), then `found` is true and only results meeting the cutoff (or ranked best-first up to 3) are returned.
- **K8-a:** Given a vector index or embedding call that raises a connection or runtime error, when searching, then no exception escapes and the result has `found = false`, `results = []`, and a non-empty `error` string.
- **K5-b:** Given the terminal rebuild command, when invoked, then it rebuilds the help index and prints the number of pages and chunks indexed.

## 5. Edge cases
- **Empty or whitespace-only search query:** Searching with `""` or `"   "` does not crash or return unrelated pages; it returns `found = false`, `results = []`, `error = None`.
- **Help page with no `## ` subheadings (only `# Title` and body text):** The chunk retains the page title as its heading/source (e.g., `Title › Overview` or `Title`) instead of dropping the page or leaving empty metadata.
- **Rebuilding when the index does not yet exist vs already exists:** First-time build creates the index cleanly; subsequent rebuilds delete/clear and recreate it without failing on "index already exists" or leaving duplicate vectors.
- **Untrusted text inside help pages (like `20-customer-reviews.md`):** Chunks are indexed purely as plain text data without executing or interpreting embedded text.

## 6. Not included
- Keyword / BM25 hybrid search (Phase 2 bonus)
- Uploading or editing help center pages through the web UI
- Agent prompts or tool wiring (covered in Feature 5)

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Which vector database should store the help center embeddings? | Use Pinecone (serverless cosine index, 768 dimensions with `gemini-embedding-001`) instead of Qdrant, with an offline in-memory Pinecone fake for unit tests. |
| What should the initial `MIN_SCORE` cutoff be? | Start at `0.6` (configurable via `.env`), and tune it once Feature 8 runs the 20-question `E1` eval. |

## 8. Change log
- v1 (2026-12-23): First version covering Feature 4 rules K1 to K8 with Pinecone vector search.
