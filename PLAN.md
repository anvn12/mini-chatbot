# Implementation Plan — OptiBot Mini-Clone (8-Hour Take-Home)

Based on `OptiSigns_-_Fullstack_Intern_Take-Home_Test.pdf`, this plan breaks the build into focused phases aligned to the 70-point pass bar (+5 bonus) within the ~8-hour timebox.

---

## 1. Grading Breakdown & Strategy

| Area | Weight | Strategy to Maximize Score |
| :--- | :---: | :--- |
| Scrape & clean quality | 25 pts | Fetch all English articles (~399) via `https://optisignshelp.zendesk.com/api/v2/help_center/en-us/articles.json` (`per_page=30`, following `next_page` to `None`), strip nav/ads/script clutter with BeautifulSoup, convert to clean Markdown preserving headings, code blocks, and relative links, and prepend canonical `Article URL:` metadata. |
| API-based vector-store upload | 20 pts | Programmatically create/reuse a remote Vector Store / File Search Store, upload `.md` files with explicit chunking config, log exact file + chunk counts, and verify `"How do I add a YouTube video?"` in the playground UI with citations. |
| Daily job deployment & logs | 15 pts | Wrap scrape → delta-detect → upload into `main.py`, containerize with `Dockerfile`, run daily on a cloud platform (e.g., Render Cron Job, Railway Cron, Fly.io, or DigitalOcean), and publish a viewable link to job logs/artifacts showing `added`, `updated`, `skipped` counts. |
| Code clarity + README (≤ 1 page) | 10 pts | Clean modular Python package, `.env.sample` (zero hardcoded secrets), cryptic GitHub repo name (no `"optisigns"`), concise ≤ 1-page README with setup, local/Docker run commands, chunking rationale, logs link, and assistant screenshot. |
| Bonus tests | +5 pts | Fast `pytest` suite covering scraper pagination, HTML→Markdown conversion (headings, code blocks, relative links, noise removal), SHA-256 delta detection (`added`/`updated`/`skipped`), and mocked vector-store sync. |

---

## 2. Key Architectural Decisions

### A. AI Platform
1. Google Gemini (`google-genai` + File Search Stores)
   - Uses `client.file_search_stores` to create a managed vector store and `upload_to_file_search_store` with explicit `chunking_config` (`max_tokens_per_chunk`, `max_overlap_tokens`) and `custom_metadata`.
   - Attach the File Search Store directly inside Google AI Studio for the sanity-check screenshot.

### B. Stateless Delta Detection (Crucial for Cloud Cron Jobs)
Cloud cron containers start with a fresh filesystem each day, so relying only on a local JSON state file breaks delta detection in production.

Recommended pattern (zero external DB required): store each article's identity and content fingerprint (`article_id` + `sha256` hash of normalized Markdown + `updated_at`) directly on the remote store object (via `custom_metadata` in Gemini or file `attributes` / structured filename `<id>__<hash8>__<slug>.md` in OpenAI), with an optional local `.state/manifest.json` cache for local runs.

On every run of `main.py`:
1. Fetch remote store inventory → map `{article_id: (remote_file_id, stored_hash)}`.
2. Scrape raw articles in memory → normalize to Markdown → compute `sha256(markdown)`.
3. Compare:
   - New (`added`): `article_id` not in remote map → upload to store.
   - Modified (`updated`): `article_id` exists but `sha256` differs → delete old remote file, upload new version.
   - Unchanged (`skipped`): `article_id` exists and `sha256` matches → skip upload.
4. Log summary: `added=X, updated=Y, skipped=Z`, plus total files and estimated/reported chunk counts.

### C. Daily Hosting & Public Log Visibility
- Render Cron Job or Railway Cron Service (deploys directly from Dockerfile, runs daily on cron `0 2 * * *`).
- Because some cloud dashboards keep logs behind login, also consider publishing the last run log / JSON summary artifact (e.g., via a lightweight public status endpoint, GitHub Actions workflow run log / artifact if mirrored, or a public log URL from your chosen host) so reviewers can inspect the logs without hitting an auth wall.

---

## 3. Target Repository Layout

> Important: Name the GitHub repository something cryptic (e.g., `kb-delta-sync` or `help-vector-pipeline`) — **do NOT include `"optisigns"`** in the repository name.

```text
mini-chatbot/
├── main.py                  # CLI entrypoint: scrape -> normalize -> delta detect -> upload -> exit 0
├── src/
│   ├── config.py            # Env var loading (supports API_KEY + provider-specific vars)
│   ├── scraper.py           # Minimal API scraper (Scraper, RawArticle, in-memory, per_page=30)
│   ├── normalizer.py        # HTML cleanup (BeautifulSoup), Markdown conversion, save <slug>.md
│   ├── chunker.py           # Chunk sizing/counting utility for transparent chunk logging
│   └── vector_store.py      # Provider adapter (list remote docs, upload, delete, poll)
├── tests/
│   ├── test_scraper.py      # Pagination via next_page, per_page param, draft/empty filtering
│   ├── test_normalizer.py   # Headings, code blocks, relative links, nav/ad stripping
│   └── test_sync.py         # Delta detection (added/updated/skipped) with mocked API
├── docs/
│   └── assistant_screenshot.png
├── Dockerfile               # Entrypoint runs `python main.py` once and exits 0
├── requirements.txt
├── .env.sample              # Template with no real keys
├── .gitignore
└── README.md                # Concise (≤ 1 page)
```

---

## 4. 8-Hour Timeboxed Execution Plan

### Phase 1: Scraper & Markdown Normalizer (~1.5 hrs) — *25 pts*
Strict separation of concerns: `src/scraper.py` only fetches raw data in memory (`RawArticle`), while `src/normalizer.py` cleans HTML, converts to Markdown, and writes `data/articles/<slug>.md`.

- [x] **Step 1 — Scrape-only client (`src/scraper.py`, `tests/test_scraper.py`)**:
  - `Scraper.fetch_articles(per_page=30)` paginates `https://optisignshelp.zendesk.com/api/v2/help_center/en-us/articles.json` via `next_page` until `None`, returning all non-draft, non-empty `RawArticle(id, title, html_url, updated_at, body)` items in memory (verified: 399 articles).
- [ ] **Step 2 — Markdown normalizer (`src/normalizer.py`)**:
  - Consume `RawArticle` inputs, strip `<nav>`, `<footer>`, `<script>`, `<style>`, ads/promo banners, and base64 images via BeautifulSoup.
  - Convert to clean Markdown (`markdownify` with custom rules) preserving headings, fenced code blocks (` ``` `), inline code, and relative links (`/hc/...`).
  - Prepend plain metadata header to each `<slug>.md` file so the assistant always sees the exact citation URL:
    ```markdown
    # <Article Title>

    Article URL: <https://support.optisigns.com/hc/en-us/articles/...>
    Last Updated: <updated_at>

    ---
    <clean markdown body>
    ```
  - Compute SHA-256 `content_hash` and save `<slug>.md` to `data/articles/`.
- [ ] **Step 3 — Verify normalizer output & tests (`tests/test_normalizer.py`)**:
  - Inspect 3–5 generated `.md` files (including the YouTube guide) and confirm `pytest` passes.

### Phase 2: Programmatic Vector Store Upload & Assistant (~2 hrs) — *20 pts*
1. Build `src/vector_store.py` + `src/chunker.py`:
   - Programmatically create or reuse a named Vector Store / File Search Store via API (zero manual UI upload).
   - Configure explicit chunking (e.g., 800 tokens per chunk, 150–200 token overlap, or section-aware chunking for short/medium help articles so step-by-step guides stay intact).
   - Compute/report total files embedded and chunks embedded in structured logs.
2. Configure the Assistant in Google AI Studio or OpenAI Playground (Responses):
   - Paste the exact verbatim system prompt from the PDF:
     ```text
     You are OptiBot, the customer-support bot for OptiSigns.com.
     • Tone: helpful, factual, concise.
     • Only answer using the uploaded docs.
     • Max 5 bullet points; else link to the doc.
     • Cite up to 3 "Article URL:" lines per reply.
     ```
   - Attach your API-populated store.
3. Run sanity check: ask `"How do I add a YouTube video?"`, verify ≤ 5 concise bullets and accurate `Article URL:` citations, and save the screenshot to `docs/assistant_screenshot.png`.

### Phase 3: Delta Sync Pipeline & Dockerization (~1.5 hrs) — *15 pts*
1. Build `main.py` orchestrating:
   - Re-scrape raw articles → normalize → compute `sha256` content hash.
   - Compare against remote store state → upload only `added` and `updated` articles (deleting stale versions of updated articles), skip unchanged.
   - Emit clean structured log summary: `Run complete: added=X updated=Y skipped=Z | files_uploaded=N chunks_embedded=M`.
   - Exit with code `0` on success, non-zero on fatal error.
2. Ensure `src/config.py` accepts `-e API_KEY=...` (as required by the Dockerfile spec) as well as provider-specific env vars, plus optional `VECTOR_STORE_ID` / `VECTOR_STORE_NAME`.
3. Write a slim `Dockerfile` (`python:3.12-slim`) where `ENTRYPOINT ["python", "main.py"]`.
4. Verify locally twice back-to-back:
   - Run 1: `docker run --rm -e API_KEY=... <image>` → uploads initial set (`added=30+, updated=0, skipped=0`), exits `0`.
   - Run 2: same command immediately after → `added=0, updated=0, skipped=30+`, exits `0`.

### Phase 4: Daily Cloud Deployment & Logs (~1 hr) — *15 pts*
1. Push repository to GitHub under a cryptic name (clean commit history, `.env` gitignored).
2. Deploy the Dockerized job as a daily scheduled job (e.g., Render Cron Job, Railway Cron, Fly.io, or DigitalOcean App Platform Job) with `API_KEY` configured as a secret env var.
3. Trigger a manual test run on the cloud platform and verify:
   - Container runs once and exits `0`.
   - Logs show `added`, `updated`, `skipped` counts.
   - Capture the link to the daily job logs / last-run artifact for the README.

### Phase 5: Bonus Tests & Concise README (~1.5 hrs) — *10 pts + 5 bonus*
1. Expand `pytest` unit tests (`tests/test_sync.py`):
   - Test delta detection (`added`, `updated`, `skipped` transitions and stale-file deletion) and chunk-count logging with mocked API calls.
2. Write `README.md` strictly ≤ 1 page containing:
   - Setup & environment variables (`.env.sample`).
   - How to run locally (`python main.py`) and via Docker (`docker run -e API_KEY=...`).
   - Brief chunking strategy explanation (why token size + overlap fits help-center articles).
   - Link to daily job logs / last run artifact.
   - Embedded screenshot of the assistant answering `"How do I add a YouTube video?"` with cited `Article URL:` lines.
3. Final pre-submission check: no secrets in git history, repo name has no `"optisigns"`, `pytest` passes, Docker command exits `0`.

---

## 5. Open Decisions Before Next Phases

1. AI Provider: Google Gemini (`aistudio.google.com` — free tier, File Search Store) or OpenAI (`platform.openai.com` — Vector Stores + Responses API)?
2. Cloud Platform for Daily Cron: Which host do you already have an account on (e.g., Render, Railway, DigitalOcean, Fly.io, AWS/GCP)?
