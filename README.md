# Mini Chatbot

Automated pipeline that scrapes help-center articles, normalizes HTML to clean Markdown, syncs only new/updated deltas to a Google Gemini File Search Store via API, and answers support questions with cited article URL links.

## Assistant Screenshot

Sample question: `How do I add a YouTube video?`

Screenshot:
![Assistant answering "How do I add a YouTube video?"](docs/assistant_screenshot.png)

## Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1  |  macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy `.env.sample` to `.env` and add your key:
   ```env
   API_KEY=your-gemini-api-key
   VECTOR_STORE_NAME=kb-support-store
   MAX_ARTICLES=50 # remove this line if you want to sync all articles
   ```

## How to Run Locally

- **Sync knowledge base (scrape → Markdown → delta upload):**
  ```bash
  python main.py
  ```
- **Run in Docker:**
  ```bash
  docker build -t kb-sync .
  docker run --rm -e API_KEY="your-gemini-api-key" kb-sync
  # or
  docker run --rm --env-file .env kb-sync
  ```
- **Ask the assistant:**
  ```bash
  python app.py "<your question>"
  ```
- **Run unit tests:**
  ```bash
  pytest -v
  ```

## Daily Job Logs

Scheduled daily at `02:00 UTC` via [.github/workflows/daily-sync.yml](.github/workflows/daily-sync.yml) (builds and runs `Dockerfile`):

- **Public Job Logs:** [GitHub Actions — Daily KB Sync](https://github.com/anvn12/mini-chatbot/actions/workflows/daily-sync.yml)

## Chunking & Delta Sync Strategy

- **Chunking (`500` tokens / `50` overlap):** Uses Gemini's native server-side `WhiteSpaceConfig` (`max_tokens_per_chunk=500`, `max_overlap_tokens=50`). `500` stays safely under Gemini's 512-token cap while keeping multi-step help sections intact; 10% overlap preserves boundary context without inflating embedding count. Embedded file and chunk counts are logged on every run.
- **Stateless Delta Sync:** Each uploaded document stores `article_id` and a SHA-256 `content_hash` in Gemini `custom_metadata`. Daily ephemeral runs compare fresh hashes against the remote store, uploading new docs (`added`), deleting + re-uploading modified docs (`updated`), and skipping unchanged docs (`skipped`).
