"""Minimal Gemini File Search Store client for programmatic RAG sync."""

import math
import time
from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import errors, types

from src.normalizer import NormalizedArticle

# Gemini WhiteSpaceConfig caps max_tokens_per_chunk at 512.
CHUNK_TOKENS = 500
CHUNK_OVERLAP = 50


@dataclass(frozen=True)
class RemoteDoc:
    """Metadata for a document already stored in the remote Gemini File Search Store.

    Fields:
        name: Full Gemini resource path ("fileSearchStores/<id>/documents/<doc_id>").
        article_id: Original article ID stored in `custom_metadata`.
        content_hash: SHA-256 digest of the version currently indexed remotely.
    """

    name: str
    article_id: int
    content_hash: str


def estimate_chunks(markdown: str) -> int:
    """Estimate how many chunks Gemini creates for `markdown` (API does not return chunk count).

    Input:
        markdown: Normalized Markdown string.
    Output:
        Estimated integer chunk count using ~4 chars/token and (CHUNK_TOKENS, CHUNK_OVERLAP).
    """
    tokens = max(1, len(markdown) // 4)
    if tokens <= CHUNK_TOKENS:
        return 1
    return 1 + math.ceil((tokens - CHUNK_TOKENS) / (CHUNK_TOKENS - CHUNK_OVERLAP))


class VectorStore:
    """Thin wrapper around a single Gemini File Search Store."""

    def __init__(
        self,
        api_key: str,
        store_name: str = "kb-support-store",
        client: genai.Client | None = None,
        poll_interval: float = 2.0,
    ) -> None:
        self.store_name = store_name
        # Allow injecting a mock client in unit tests; otherwise connect with `api_key`.
        self.client = client or genai.Client(api_key=api_key)
        self.poll_interval = poll_interval
        self._store_id: str | None = None  # Cached "fileSearchStores/<id>" for this run.

    def get_or_create_store(self) -> str:
        """Find the store matching `self.store_name`, or create it on first run.

        Output:
            Gemini store resource name (e.g. "fileSearchStores/abc123").
        """
        if self._store_id:
            return self._store_id
        for store in self.client.file_search_stores.list():
            if store.display_name == self.store_name:
                self._store_id = store.name
                return self._store_id
        created = self.client.file_search_stores.create(config={"display_name": self.store_name})
        self._store_id = created.name
        return self._store_id

    def list_docs(self) -> dict[int, RemoteDoc]:
        """List all tracked documents in the store for stateless delta comparison.

        Output:
            dict mapping `article_id -> RemoteDoc(name, article_id, content_hash)`.
            Documents missing `article_id` or `content_hash` metadata are ignored.
        """
        store_id = self.get_or_create_store()
        docs: dict[int, RemoteDoc] = {}
        # SDK auto-paginates when iterating over documents.list().
        for doc in self.client.file_search_stores.documents.list(parent=store_id):
            meta = {m.key: m.string_value for m in (doc.custom_metadata or []) if m.string_value is not None}
            if "article_id" in meta and "content_hash" in meta:
                article_id = int(meta["article_id"])
                docs[article_id] = RemoteDoc(doc.name, article_id, meta["content_hash"])
        return docs

    def upload_doc(self, article: NormalizedArticle, file_path: Path) -> int:
        """Upload one `.md` file for server-side chunking/embedding and wait until indexed.

        Input:
            article: NormalizedArticle providing id, slug, markdown, and content_hash.
            file_path: Local path to the saved `<slug>.md` file to upload.
        Output:
            Estimated number of chunks embedded for logging.
        """
        store_id = self.get_or_create_store()
        config = types.UploadToFileSearchStoreConfig(
            mime_type="text/markdown",
            display_name=f"{article.slug}.md",
            # Google splits and embeds the document server-side using these token bounds.
            chunking_config=types.ChunkingConfig(
                white_space_config=types.WhiteSpaceConfig(
                    max_tokens_per_chunk=CHUNK_TOKENS,
                    max_overlap_tokens=CHUNK_OVERLAP,
                )
            ),
            # Persist identity + hash remotely so future ephemeral runs can detect deltas.
            custom_metadata=[
                types.CustomMetadata(key="article_id", string_value=str(article.id)),
                types.CustomMetadata(key="content_hash", string_value=article.content_hash),
            ],
        )
        op = self._upload_with_retry(store_id, file_path, config)
        # Indexing runs asynchronously on Google's servers; poll until finished.
        while not op.done:
            time.sleep(self.poll_interval)
            op = self.client.operations.get(op)
        if op.error:
            raise RuntimeError(f"Upload failed for {article.slug}: {op.error}")
        return estimate_chunks(article.markdown)

    def _upload_with_retry(
        self, store_id: str, file_path: Path, config: types.UploadToFileSearchStoreConfig
    ):
        """Send upload request with backoff retries on HTTP 429 rate limits (max 3 attempts)."""
        for attempt in range(3):
            try:
                return self.client.file_search_stores.upload_to_file_search_store(
                    file_search_store_name=store_id,
                    file=str(file_path),
                    config=config,
                )
            except errors.APIError as exc:
                if exc.code == 429 and attempt < 2:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise

    def delete_doc(self, doc_name: str) -> None:
        """Force-delete an outdated document and all its indexed chunks from the store.

        Input:
            doc_name: Full Gemini document resource path (`RemoteDoc.name`).
        """
        self.client.file_search_stores.documents.delete(
            name=doc_name,
            config=types.DeleteDocumentConfig(force=True),
        )
