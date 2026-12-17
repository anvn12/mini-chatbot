# Vector Store Sync Flow (`src/vector_store.py`)

How our Gemini File Search Store wrapper handles programmatic upload and stateless daily delta sync from start to end.

## 1. End-to-End Lifecycle

```text
Start run
  │
  ▼
1. get_or_create_store()
   Look up store by display_name ("kb-support-store"):
   - First run: create it -> "fileSearchStores/<store_id>"
   - Later runs: reuse the exact same store ID
  │
  ▼
2. list_docs()
   Read all documents in the store and extract custom_metadata:
   -> { article_id: RemoteDoc(name, article_id, content_hash) }
  │
  ▼
3. Delta comparison (for each NormalizedArticle)
   - article.id not in remote map           -> ADDED:   upload_doc(article, file_path)
   - article.id in map, hash differs        -> UPDATED: delete_doc(old.name) -> upload_doc(article, file_path)
   - article.id in map, hash matches        -> SKIPPED: no API upload
  │
  ▼
4. Inside upload_doc()
   - Sends data/articles/<slug>.md to Google with:
       • mime_type="text/markdown"
       • chunking_config: max_tokens_per_chunk=500, max_overlap_tokens=50
       • custom_metadata: article_id, content_hash
   - Retries up to 3 times on HTTP 429 rate limits
   - Polls client.operations.get(op) until op.done == True
   - Returns estimate_chunks(article.markdown) for logging
```

## 2. Example: Day 1 vs. Day 2

- Day 1 (empty store):
  - `get_or_create_store()` creates `kb-support-store`.
  - `list_docs()` returns `{}`.
  - Every article is uploaded, chunked (`500/50`), embedded, and tagged with `article_id` + `content_hash`.
- Day 2 (1 article edited, all others unchanged):
  - `get_or_create_store()` reuses `kb-support-store`.
  - `list_docs()` returns all previously uploaded articles + their hashes.
  - Unchanged articles are skipped (`0` uploads).
  - The 1 edited article has its old document deleted via `delete_doc(force=True)` and the new version uploaded via `upload_doc()`.

## 3. Query Time (Google AI Studio)

When a user asks a question in Google AI Studio with `kb-support-store` attached under File Search:
1. Gemini embeds the user's question.
2. Searches the indexed chunks in `kb-support-store` by vector similarity.
3. Passes the top chunks + OptiBot system prompt to the model, which replies concisely and cites `Article URL:` from each `.md` header.
