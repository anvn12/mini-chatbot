"""Unit tests for the delta sync pipeline in main.py."""

from pathlib import Path
from unittest.mock import MagicMock

from main import _select_articles, sync_articles
from src.normalizer import NormalizedArticle
from src.vector_store import RemoteDoc


def _make_article(article_id: int, slug: str, content_hash: str) -> NormalizedArticle:
    return NormalizedArticle(
        id=article_id,
        slug=slug,
        html_url=f"https://support.optisigns.com/hc/en-us/articles/{article_id}",
        updated_at="2026-12-16T00:00:00Z",
        markdown=f"# {slug}\nBody",
        content_hash=content_hash,
    )


def test_sync_articles_handles_added_updated_and_skipped(tmp_path: Path):
    unchanged = _make_article(1, "unchanged", "hash-1")
    modified = _make_article(2, "modified", "hash-2-new")
    new_doc = _make_article(3, "new-doc", "hash-3")

    articles = [unchanged, modified, new_doc]
    paths = [tmp_path / f"{a.slug}.md" for a in articles]
    for article, path in zip(articles, paths):
        path.write_text(article.markdown, encoding="utf-8")

    store = MagicMock()
    store.list_docs.return_value = {
        1: RemoteDoc("fileSearchStores/s1/documents/d1", 1, "hash-1"),
        2: RemoteDoc("fileSearchStores/s1/documents/d2", 2, "hash-2-old"),
    }
    store.upload_doc.side_effect = [2, 3]

    stats = sync_articles(articles, paths, store)

    assert stats == {
        "added": 1,
        "updated": 1,
        "skipped": 1,
        "files_uploaded": 2,
        "chunks_embedded": 5,
    }
    store.delete_doc.assert_called_once_with("fileSearchStores/s1/documents/d2")
    assert [call.args[0].id for call in store.upload_doc.call_args_list] == [2, 3]


def test_select_articles_keeps_youtube_guide_when_capped():
    articles = [
        _make_article(1, "intro", "h1"),
        _make_article(2, "setup", "h2"),
        _make_article(3, "how-to-use-youtube-with-optisigns", "h3"),
    ]
    selected = _select_articles(articles, max_articles=2)
    assert [a.slug for a in selected] == ["intro", "how-to-use-youtube-with-optisigns"]
