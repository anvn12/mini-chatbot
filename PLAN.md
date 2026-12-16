# Implementation Plan — OptiBot Mini-Clone (8-Hour Take-Home)

Based on `OptiSigns_-_Fullstack_Intern_Take-Home_Test.pdf`, this plan tracks our locked-in tech stack, minimal 4-module architecture, and execution checklist for the 70-point pass bar (+5 bonus).

---

## 1. Grading Breakdown & Current Progress

| Area | Weight | Status | Approach |
| :--- | :---: | :---: | :--- |
| Scrape & clean quality | 25 pts | Done | Scrape all ~399 English articles via `https://optisignshelp.zendesk.com/api/v2/help_center/en-us/articles.json` (`per_page=30`), clean HTML, convert to Markdown with 4-line header (`# Title`, `Article ID`, `Article URL`, `Last Updated`), SHA-256 hash, and `<slug>.md`. |
| API-based vector-store upload | 20 pts | Next | Upload `.md` files programmatically via `google-genai` File Search Stores with server-side chunking (`500/50`), log embedded files & chunks, and verify `"How do I add a YouTube video?"` in Google AI Studio. |
| Daily job deployment & logs | 15 pts | Pending | Run `main.py` inside Docker (`docker run -e API_KEY=...`), schedule daily via GitHub Actions on a public repo so logs are publicly viewable with `added`, `updated`, `skipped` counts. |
| Code clarity + README (≤ 1 page) | 10 pts | Pending | 4 small modules (~60–90 lines each), `.env.sample` (zero secrets), cryptic GitHub repo name (no `"optisigns"`), concise ≤ 1-page `README.md`. |
| Bonus tests | +5 pts | In progress | `pytest` suite covering scraper (done), normalizer (done), and mocked delta sync (`tests/test_sync.py` pending). |

---

## 2. Locked-In Tech Stack

- Scraping & normalization: `requests`, `beautifulsoup4`, `markdownify` (pure Python, `pip` + `.venv` + `requirements.txt`).
- AI platform & managed vector store: Google Gemini (`google-genai` File Search Stores + Google AI Studio UI).
- Delta state persistence: Stateless remote metadata (`custom_metadata` with `article_id` and `content_hash` stored directly on each document in the File Search Store — zero external DB or state files).
- Chunking strategy: Native server-side chunking via Gemini `ChunkingConfig(white_space_config=WhiteSpaceConfig(max_tokens_per_chunk=500, max_overlap_tokens=50))` — no LangChain or LlamaIndex. Chunk counts logged via a 3-line deterministic char-based estimator (`~4 chars/token`).
- Container runtime: `Dockerfile` on `python:3.12-slim` (guaranteed prebuilt wheels) with `ENTRYPOINT ["python", "main.py"]`.
- Daily scheduler & public logs: GitHub Actions (`.github/workflows/daily-sync.yml`, `schedule: cron` + `workflow_dispatch`), building and running `Dockerfile` with `API_KEY` from repository secrets.

---

## 3. Minimal Architecture (4 Modules Total)

No separate `config.py`, `chunker.py`, or multi-provider adapter layer — every module owns one clear job.

> Important: Name the GitHub repository something cryptic (e.g., `kb-delta-sync` or `help-vector-pipeline`) — **do NOT include `"optisigns"`** in the repository name.

```text
<cryptic-repo-name>/
├── main.py                              # [PENDING ~50 lines] Env -> scrape -> normalize -> delta sync -> log -> exit 0
├── src/
│   ├── scraper.py                       # [DONE     81 lines] Scraper + RawArticle (in-memory, per_page=30, all pages)
│   ├── normalizer.py                    # [DONE     89 lines] slugify, html_to_markdown, normalize_article, save_articles
│   └── vector_store.py                  # [PENDING ~65 lines] Gemini File Search Store client (get_or_create, list, upload, delete)
├── tests/
│   ├── test_scraper.py                  # [DONE] Pagination, per_page param, draft/empty filtering
│   ├── test_normalizer.py               # [DONE] Noise stripping, headings/links/code, 4-line header, hash, collisions
│   └── test_sync.py                     # [PENDING ~45 lines] Mocked delta sync (added, updated + delete, skipped)
├── .github/workflows/daily-sync.yml     # [PENDING ~25 lines] Daily cron + manual trigger running Dockerfile
├── docs/assistant_screenshot.png        # [PENDING] Google AI Studio screenshot answering YouTube question
├── Dockerfile                           # [PENDING ~12 lines] python:3.12-slim, ENTRYPOINT ["python", "main.py"]
├── requirements.txt
├── .env.sample
├── .gitignore
└── README.md                            # Concise (≤ 1 page)
```

### End-to-End Runtime Flow

```text
main.py (Docker ENTRYPOINT)
  ├─► Scraper().fetch_articles()             [in-memory RawArticle list]
  ├─► normalize_article() + save_articles()  [clean Markdown + SHA-256 hash + data/articles/<slug>.md]
  ├─► VectorStore.list_docs()                [remote {article_id: RemoteDoc(name, article_id, content_hash)}]
  └─► Delta sync loop                        [added -> upload | updated -> delete+upload | skipped -> noop]
        └─► Log: added=X updated=Y skipped=Z | files_uploaded=N chunks_embedded=M -> exit 0
```

---

## 4. Concrete Module Design (Phases 2–4)

### `src/vector_store.py` (~65 lines)
- `RemoteDoc(name: str, article_id: int, content_hash: str)` (frozen dataclass).
- `VectorStore(api_key: str, store_name: str = "kb-support-store")`:
  - `get_or_create_store() -> str`: iterates `client.file_search_stores.list()`, reuses store matching `display_name == store_name`, or creates one.
  - `list_docs() -> dict[int, RemoteDoc]`: iterates `client.file_search_stores.documents.list(parent=store_id)` and extracts `article_id` and `content_hash` from `doc.custom_metadata`.
  - `upload_doc(article: NormalizedArticle, file_path: Path) -> int`: calls `client.file_search_stores.upload_to_file_search_store(...)` with `display_name=f"{article.slug}.md"`, `ChunkingConfig(max_tokens_per_chunk=500, max_overlap_tokens=50)`, and `custom_metadata` (`article_id`, `content_hash`), polls `client.operations.get(op)` until `done`, and returns estimated chunk count.
  - `delete_doc(doc_name: str) -> None`: calls `client.file_search_stores.documents.delete(name=doc_name, config=DeleteDocumentConfig(force=True))`.

### `main.py` (~50 lines)
- Env vars (read via `os.environ`):
  - `API_KEY` (required; falls back to `GEMINI_API_KEY`).
  - `VECTOR_STORE_NAME` (default `"kb-support-store"`).
  - `MAX_ARTICLES` (optional int cap).
- Orchestrates scrape → normalize → save → remote delta sync (`added` / `updated` / `skipped`) → prints summary counts (`added`, `updated`, `skipped`, `files_uploaded`, `chunks_embedded`) → exits `0`.

### `Dockerfile` & `.github/workflows/daily-sync.yml`
- `Dockerfile`: `python:3.12-slim`, `pip install --no-cache-dir -r requirements.txt`, copy `src/` and `main.py`, `ENTRYPOINT ["python", "main.py"]`.
- `daily-sync.yml`: triggers on `schedule: cron: "0 2 * * *"` and `workflow_dispatch`; runs `docker build` + `docker run --rm -e API_KEY=${{ secrets.API_KEY }} ...`.

---

## 5. Execution Checklist

### Phase 0: Warm-Up & Accounts (~30 min)
- [ ] Sign up for a free `optisigns.com` trial and test OptiBot.
- [ ] Create a free Gemini API key at `aistudio.google.com`.

### Phase 1: Scrape ⇒ Markdown (~1.5 hrs) — 25 pts
- [x] `src/scraper.py` + `tests/test_scraper.py`: `Scraper.fetch_articles(per_page=30)` fetches all 399 articles in memory (`RawArticle`).
- [x] `src/normalizer.py` + `tests/test_normalizer.py`: `slugify`, `html_to_markdown`, `normalize_article` (4-line header + SHA-256 hash), `save_articles`. All 7 tests passing.

### Phase 2: Gemini Vector Store Upload & Assistant (~2 hrs) — 20 pts
- [ ] Add `google-genai` to `requirements.txt` and install in `.venv`.
- [ ] Implement `src/vector_store.py` (~65 lines).
- [ ] Configure the Assistant in Google AI Studio with the verbatim system prompt:
  ```text
  You are OptiBot, the customer-support bot for OptiSigns.com.
  • Tone: helpful, factual, concise.
  • Only answer using the uploaded docs.
  • Max 5 bullet points; else link to the doc.
  • Cite up to 3 "Article URL:" lines per reply.
  ```
- [ ] Attach the API-populated File Search Store, ask `"How do I add a YouTube video?"`, verify ≤ 5 concise bullets + `Article URL:` citations, and save screenshot to `docs/assistant_screenshot.png`.

### Phase 3: Delta Sync Pipeline & Dockerization (~1.5 hrs) — 15 pts
- [ ] Implement `main.py` (~50 lines), `.env.sample`, and `Dockerfile`.
- [ ] Verify two back-to-back runs locally:
  - Run 1: `docker run --rm -e API_KEY=... <image>` → `added>0, updated=0, skipped=0`, exits `0`.
  - Run 2: same command → `added=0, updated=0, skipped=all`, exits `0`.

### Phase 4: Daily GitHub Actions Job & Public Logs (~1 hr) — 15 pts
- [ ] Push to a cryptically named public GitHub repo (no `"optisigns"`, `.env` gitignored).
- [ ] Add `API_KEY` to GitHub repository Secrets and commit `.github/workflows/daily-sync.yml`.
- [ ] Trigger a manual `workflow_dispatch` run, verify exit `0` and `added/updated/skipped` logs, and capture the public Actions run URL.

### Phase 5: Bonus Tests & Concise README (~1 hr) — 10 pts + 5 bonus
- [ ] Add `tests/test_sync.py` testing `added`, `updated` (delete + upload), and `skipped` with a mocked `VectorStore`.
- [ ] Write `README.md` (≤ 1 page): setup, local + Docker run commands, chunking strategy (`500/50`), public GitHub Actions log link, and embedded assistant screenshot.
- [ ] Final check: no secrets in git history, cryptic repo name, `pytest` green, Docker exits `0`.

---

## 6. Remaining Detail to Confirm Before Coding Phase 2

- `MAX_ARTICLES` default on Run 1: upload all 399 articles (with simple backoff on Gemini free-tier 429s) or default to `50` (≥ 30, faster on free tier, ensuring the YouTube article is included)?
