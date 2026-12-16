"""HTML cleanup and Markdown normalization for scraped help-center articles."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from bs4 import BeautifulSoup
from markdownify import markdownify

from src.scraper import RawArticle, Scraper

STRIP_TAGS = {"nav", "header", "footer", "aside", "script", "style", "noscript", "form", "button", "svg", "iframe"}
NOISE_RE = re.compile(r"(^|[\s_-])(ad|ads|banner|promo|nav|sidebar|footer)($|[\s_-])", re.I)


@dataclass(frozen=True)
class NormalizedArticle:
    id: int
    slug: str
    html_url: str
    updated_at: str
    markdown: str
    content_hash: str


def slugify(text: str, fallback_id: int | None = None) -> str:
    """Convert an article title into a filesystem-safe slug."""
    slug = re.sub(r"[\s_-]+", "-", re.sub(r"[^\w\s-]", "", text.lower().strip())).strip("-")
    return (slug or (f"article-{fallback_id}" if fallback_id is not None else "article"))[:90].rstrip("-")


def html_to_markdown(raw_html: str) -> str:
    """Strip non-content HTML and convert to clean Markdown."""
    soup = BeautifulSoup(raw_html or "", "html.parser")
    for tag in soup.find_all(STRIP_TAGS):
        tag.decompose()
    for tag in list(soup.find_all(True)):
        attrs = " ".join(tag.get("class") or []) + f" {tag.get('id') or ''}"
        if tag.parent is not None and attrs.strip() and NOISE_RE.search(attrs):
            tag.decompose()
    for img in list(soup.find_all("img")):
        src = (img.get("src") or "").strip()
        if not src or src.lower().startswith("data:"):
            img.decompose()
    for a in list(soup.find_all("a")):
        if not (a.get("href") or "").strip() and not a.get_text(strip=True):
            a.decompose()
    for h1 in soup.find_all("h1"):
        h1.name = "h2"

    md = markdownify(str(soup), heading_style="ATX", bullets="-")
    md = "\n".join(line.rstrip() for line in md.replace("\xa0", " ").replace("\r\n", "\n").splitlines())
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def normalize_article(raw: RawArticle) -> NormalizedArticle:
    """Normalize a RawArticle into Markdown with metadata header and SHA-256 hash."""
    title = re.sub(r"\s+", " ", (raw.title or f"Article {raw.id}")).strip()
    lines = [f"# {title}", f"Article ID: {raw.id}", f"Article URL: {raw.html_url.strip()}"]
    if raw.updated_at.strip():
        lines.append(f"Last Updated: {raw.updated_at.strip()}")
    header = "\n".join(lines)
    body = html_to_markdown(raw.body)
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
    """Write normalized articles to `<output_dir>/<slug>.md`, resolving slug collisions."""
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
