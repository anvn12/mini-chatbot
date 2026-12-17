"""HTML cleanup and Markdown normalization for scraped help-center articles."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from bs4 import BeautifulSoup
from markdownify import markdownify

from src.scraper import RawArticle, Scraper

# HTML tags that never contain useful article text.
STRIP_TAGS = {"nav", "header", "footer", "aside", "script", "style", "noscript", "form", "button", "svg", "iframe"}
# Matches class/id tokens like "promo-banner" or "sidebar_ad" without matching words like "loading".
NOISE_RE = re.compile(r"(^|[\s_-])(ad|ads|banner|promo|nav|sidebar|footer)($|[\s_-])", re.I)


@dataclass(frozen=True)
class NormalizedArticle:
    """Cleaned Markdown article ready to save to disk and sync to the vector store.

    Fields:
        id: Article ID from RawArticle.
        slug: Safe filename stem (e.g. "how-to-use-youtube-with-optisigns").
        html_url: Public help-center URL.
        updated_at: ISO timestamp of last update.
        markdown: Full Markdown text (4-line metadata header + cleaned body).
        content_hash: SHA-256 hex digest of `markdown` (used for delta detection).
    """

    id: int
    slug: str
    html_url: str
    updated_at: str
    markdown: str
    content_hash: str


def slugify(text: str, fallback_id: int | None = None) -> str:
    """Convert an article title into a filesystem-safe filename slug.

    Input:
        text: Article title (e.g. "How to Use Trash?").
        fallback_id: Optional ID used if `text` has no alphanumeric chars (e.g. "article-99").
    Output:
        Lowercase hyphen-separated slug capped at 90 characters.
    """
    slug = re.sub(r"[\s_-]+", "-", re.sub(r"[^\w\s-]", "", text.lower().strip())).strip("-")
    return (slug or (f"article-{fallback_id}" if fallback_id is not None else "article"))[:90].rstrip("-")


def html_to_markdown(raw_html: str) -> str:
    """Clean raw article HTML and convert it to normalized Markdown.

    Input:
        raw_html: Raw HTML string from `RawArticle.body`.
    Output:
        Clean Markdown string preserving headings, fenced code blocks, relative links,
        and non-base64 images.
    """
    soup = BeautifulSoup(raw_html or "", "html.parser")
    # 1. Remove non-content tags (nav, footer, scripts, styles, iframes, etc.).
    for tag in soup.find_all(STRIP_TAGS):
        tag.decompose()

    # 2. Remove ad/banner/promo/sidebar containers matched by class or id.
    for tag in list(soup.find_all(True)):
        attrs = " ".join(tag.get("class") or []) + f" {tag.get('id') or ''}"
        if tag.parent is not None and attrs.strip() and NOISE_RE.search(attrs):
            tag.decompose()

    # 3. Drop empty images and huge inline base64 data: blobs; keep normal https:// image links.
    for img in list(soup.find_all("img")):
        src = (img.get("src") or "").strip()
        if not src or src.lower().startswith("data:"):
            img.decompose()

    # 4. Drop empty bookmark anchors like <a name="Section"></a>.
    for a in list(soup.find_all("a")):
        if not (a.get("href") or "").strip() and not a.get_text(strip=True):
            a.decompose()

    # 5. Demote body <h1> to <h2> so the article title stays the only H1 in the file.
    for h1 in soup.find_all("h1"):
        h1.name = "h2"

    # 6. Convert cleaned HTML to ATX Markdown and tidy spaces/blank lines.
    md = markdownify(str(soup), heading_style="ATX", bullets="-")
    md = "\n".join(line.rstrip() for line in md.replace("\xa0", " ").replace("\r\n", "\n").splitlines())
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def normalize_article(raw: RawArticle) -> NormalizedArticle:
    """Wrap one RawArticle with its 4-line metadata header, cleaned Markdown body, and SHA-256 hash.

    Input:
        raw: RawArticle from `Scraper.fetch_articles()`.
    Output:
        NormalizedArticle whose `markdown` starts with:
            # <Title>
            Article ID: <id>
            Article URL: <html_url>
            Last Updated: <updated_at>
    """
    # Create the 4-line metadata header.
    title = re.sub(r"\s+", " ", (raw.title or f"Article {raw.id}")).strip()
    lines = [f"# {title}", f"Article ID: {raw.id}", f"Article URL: {raw.html_url.strip()}"]
    if raw.updated_at.strip():
        lines.append(f"Last Updated: {raw.updated_at.strip()}")
    header = "\n".join(lines)

    # Actual content body
    body = html_to_markdown(raw.body)

    # Combine header and body
    markdown = f"{header}\n\n{body}\n" if body else f"{header}\n"
    
    return NormalizedArticle(
        id=raw.id,
        slug=slugify(title, fallback_id=raw.id),
        html_url=raw.html_url.strip(),
        updated_at=raw.updated_at.strip(),
        markdown=markdown,
        content_hash=hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
    )


def save_articles(articles: Sequence[NormalizedArticle], output_dir: Path = Path("data/articles")) -> list[Path]:
    """Write normalized articles to `<output_dir>/<slug>.md` in UTF-8.

    Input:
        articles: Sequence of NormalizedArticle objects.
        output_dir: Destination directory (created automatically if missing).
    Output:
        list[Path] of written `.md` files (in the same order as `articles`).
        If two articles share the same slug, the second is saved as `<slug>-<id>.md`.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    used, paths = set(), []
    for article in articles:
        slug = f"{article.slug}-{article.id}" if article.slug in used else article.slug
        used.add(slug)
        path = output_dir / f"{slug}.md"
        path.write_text(article.markdown, encoding="utf-8")
        paths.append(path)
    return paths


def main() -> None:
    """Scrape, normalize, save all articles, and preview the first output."""
    articles = [normalize_article(a) for a in Scraper().fetch_articles()]
    paths = save_articles(articles)
    print(f"Saved {len(paths)} Markdown files to {paths[0].parent if paths else 'data/articles'}.")
    if articles:
        print(f"Preview ({paths[0].name}, hash={articles[0].content_hash[:12]}):\n")
        print(articles[0].markdown[:600])


if __name__ == "__main__":
    main()
