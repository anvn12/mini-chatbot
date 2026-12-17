"""Daily pipeline entrypoint: scrape -> normalize -> delta sync to Gemini File Search Store."""

import os
import sys
from pathlib import Path
from typing import Sequence

from src.normalizer import NormalizedArticle, normalize_article, save_articles
from src.scraper import Scraper
from src.vector_store import VectorStore


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Load KEY=VALUE pairs from a local `.env` file without overriding existing env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _select_articles(articles: list[NormalizedArticle], max_articles: int | None) -> list[NormalizedArticle]:
    """Optionally cap article count while ensuring the YouTube guide stays included."""
    if max_articles is None or len(articles) <= max_articles:
        return articles
    selected = list(articles[:max_articles])
    if any("youtube" in a.slug for a in selected):
        return selected
    yt = next((a for a in articles[max_articles:] if "youtube" in a.slug), None)
    if yt is not None and selected:
        selected[-1] = yt
    return selected


def sync_articles(
    articles: Sequence[NormalizedArticle],
    paths: Sequence[Path],
    store: VectorStore,
) -> dict[str, int]:
    """Compare normalized articles against remote store metadata and upload only the delta.

    Input:
        articles: NormalizedArticle objects to sync.
        paths: Matching local `<slug>.md` file paths (same order as `articles`).
        store: VectorStore client connected to the target Gemini File Search Store.
    Output:
        Summary dict with `added`, `updated`, `skipped`, `files_uploaded`, `chunks_embedded`.
    """
    remote = store.list_docs()

    total = len(articles)
    print(f"Remote store '{getattr(store, 'store_name', 'store')}' has {len(remote)} tracked docs.", flush=True)
    
    added = updated = skipped = chunks = 0

    for idx, (article, path) in enumerate(zip(articles, paths), start=1):
        existing = remote.get(article.id)
        if existing is None:
            n_chunks = store.upload_doc(article, path)
            chunks += n_chunks
            added += 1
            print(f"[{idx}/{total}] ADD  {article.slug} ({n_chunks} chunks)", flush=True)
        elif existing.content_hash != article.content_hash:
            # Remove stale chunks before uploading the updated revision.
            store.delete_doc(existing.name)
            n_chunks = store.upload_doc(article, path)
            chunks += n_chunks
            updated += 1
            print(f"[{idx}/{total}] UPD  {article.slug} ({n_chunks} chunks)", flush=True)
        else:
            skipped += 1

    return {
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "files_uploaded": added + updated,
        "chunks_embedded": chunks,
    }


def main() -> int:
    """Run scrape -> normalize -> delta sync once and exit 0 on success."""
    _load_dotenv()
    api_key = os.environ.get("API_KEY")
    if not api_key:
        print("Error: set API_KEY before running main.py.", file=sys.stderr)
        return 1

    store_name = os.environ.get("VECTOR_STORE_NAME", "kb-support-store")
    max_env = os.environ.get("MAX_ARTICLES", "").strip()
    max_articles = int(max_env) if max_env else None

    print("Scraping articles...", flush=True)
    raw = Scraper().fetch_articles()
    articles = _select_articles([normalize_article(a) for a in raw], max_articles)
    paths = save_articles(articles)
    print(f"Scraped & normalized {len(articles)} articles.", flush=True)

    store = VectorStore(api_key=api_key, store_name=store_name)
    stats = sync_articles(articles, paths, store)
    print(
        f"Sync complete: added={stats['added']} updated={stats['updated']} skipped={stats['skipped']} | "
        f"files_uploaded={stats['files_uploaded']} chunks_embedded={stats['chunks_embedded']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
