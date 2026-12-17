"""Unit tests for the Gemini File Search Store wrapper."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.normalizer import NormalizedArticle
from src.vector_store import RemoteDoc, VectorStore, estimate_chunks


def _sample_article(body: str = "hello " * 400) -> NormalizedArticle:
    return NormalizedArticle(
        id=42,
        slug="how-to-youtube",
        html_url="https://support.optisigns.com/hc/en-us/articles/42",
        updated_at="2026-12-16T00:00:00Z",
        markdown=body,
        content_hash="abc123",
    )


def test_get_or_create_store_reuses_existing_or_creates_new():
    client = MagicMock()
    client.file_search_stores.list.return_value = [
        SimpleNamespace(name="fileSearchStores/existing", display_name="kb-support-store")
    ]
    store = VectorStore(api_key="test", client=client)
    assert store.get_or_create_store() == "fileSearchStores/existing"
    client.file_search_stores.create.assert_not_called()

    client2 = MagicMock()
    client2.file_search_stores.list.return_value = []
    client2.file_search_stores.create.return_value = SimpleNamespace(name="fileSearchStores/new")
    store2 = VectorStore(api_key="test", client=client2)
    assert store2.get_or_create_store() == "fileSearchStores/new"
    client2.file_search_stores.create.assert_called_once_with(config={"display_name": "kb-support-store"})


def test_list_docs_parses_metadata_and_skips_untracked():
    client = MagicMock()
    client.file_search_stores.list.return_value = [
        SimpleNamespace(name="fileSearchStores/s1", display_name="kb-support-store")
    ]
    client.file_search_stores.documents.list.return_value = [
        SimpleNamespace(
            name="fileSearchStores/s1/documents/d1",
            custom_metadata=[
                SimpleNamespace(key="article_id", string_value="42"),
                SimpleNamespace(key="content_hash", string_value="abc123"),
            ],
        ),
        SimpleNamespace(name="fileSearchStores/s1/documents/stray", custom_metadata=[]),
    ]
    docs = VectorStore(api_key="test", client=client).list_docs()
    assert docs == {42: RemoteDoc("fileSearchStores/s1/documents/d1", 42, "abc123")}


def test_upload_doc_polls_until_done_and_raises_on_error(tmp_path: Path):
    md_file = tmp_path / "how-to-youtube.md"
    article = _sample_article()
    md_file.write_text(article.markdown, encoding="utf-8")

    client = MagicMock()
    client.file_search_stores.list.return_value = [
        SimpleNamespace(name="fileSearchStores/s1", display_name="kb-support-store")
    ]
    client.file_search_stores.upload_to_file_search_store.return_value = SimpleNamespace(done=False, error=None)
    client.operations.get.return_value = SimpleNamespace(done=True, error=None)

    store = VectorStore(api_key="test", client=client, poll_interval=0)
    chunks = store.upload_doc(article, md_file)

    assert chunks == estimate_chunks(article.markdown)
    assert chunks >= 2
    client.operations.get.assert_called_once()
    call_kwargs = client.file_search_stores.upload_to_file_search_store.call_args.kwargs
    assert call_kwargs["file_search_store_name"] == "fileSearchStores/s1"
    assert call_kwargs["config"].chunking_config.white_space_config.max_tokens_per_chunk == 500
    assert {m.key: m.string_value for m in call_kwargs["config"].custom_metadata} == {
        "article_id": "42",
        "content_hash": "abc123",
    }

    client.file_search_stores.upload_to_file_search_store.return_value = SimpleNamespace(done=True, error="boom")
    with pytest.raises(RuntimeError, match="how-to-youtube"):
        store.upload_doc(article, md_file)


def test_delete_doc_forces_delete():
    client = MagicMock()
    VectorStore(api_key="test", client=client).delete_doc("fileSearchStores/s1/documents/d1")
    call_kwargs = client.file_search_stores.documents.delete.call_args.kwargs
    assert call_kwargs["name"] == "fileSearchStores/s1/documents/d1"
    assert call_kwargs["config"].force is True
