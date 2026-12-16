"""Unit tests for HTML cleanup, Markdown normalization, and file saving."""

from pathlib import Path

from src.normalizer import html_to_markdown, normalize_article, save_articles, slugify
from src.scraper import RawArticle


def test_strips_nav_ads_scripts_and_iframes():
    html = """
    <nav><a href="/home">Home</a></nav>
    <div class="promo-banner">Buy now!</div>
    <aside id="sidebar-ad">Ad text</aside>
    <script>alert('xss')</script>
    <style>.foo { color: red; }</style>
    <iframe src="https://ads.example.com/tracker"></iframe>
    <h2>Overview</h2>
    <p>OptiSigns lets you manage digital signage screens.</p>
    <footer>Copyright 2026</footer>
    """
    md = html_to_markdown(html)
    for noise in ("Home", "Buy now!", "Ad text", "alert", "Copyright", "ads.example.com"):
        assert noise not in md
    assert "## Overview" in md
    assert "OptiSigns lets you manage digital signage screens." in md


def test_preserves_headings_relative_links_and_code_blocks():
    html = """
    <h1>Section Heading</h1>
    <h3>Sub Step</h3>
    <p>Jump to <a href="#WhatYoullNeed">What You'll Need</a> or read the
    <a href="/hc/en-us/articles/12345-getting-started">Getting Started Guide</a>
    and run <code>optisigns --check</code>.</p>
    <pre><code class="language-json">{\n  "screen": "lobby-1"\n}</code></pre>
    """
    md = html_to_markdown(html)
    assert "## Section Heading" in md
    assert "### Sub Step" in md
    assert "[What You'll Need](#WhatYoullNeed)" in md
    assert "[Getting Started Guide](/hc/en-us/articles/12345-getting-started)" in md
    assert "`optisigns --check`" in md
    assert '```\n{\n  "screen": "lobby-1"\n}\n```' in md


def test_drops_base64_images_and_keeps_normal_images():
    html = """
    <p><img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==" alt="inline" /></p>
    <p><img src="https://support.optisigns.com/hc/article_attachments/1.png" alt="Dashboard" /></p>
    """
    md = html_to_markdown(html)
    assert "data:image" not in md
    assert "![Dashboard](https://support.optisigns.com/hc/article_attachments/1.png)" in md


def test_drops_empty_anchor_paragraphs():
    html = """
    <p><a name="WhatYoullNeed"></a></p>
    <h2>What You'll Need</h2>
    <p>Files in Trash still count toward storage.</p>
    """
    md = html_to_markdown(html)
    assert "<a name" not in md
    assert "## What You'll Need" in md
    assert "Files in Trash still count toward storage." in md


def test_normalize_article_builds_header_slug_and_hash():
    raw = RawArticle(
        id=58353855836307,
        title="How to Use Trash to Restore Deleted Content",
        html_url="https://support.optisigns.com/hc/en-us/articles/58353855836307",
        updated_at="2026-12-11T18:06:45Z",
        body="<p>Content you delete goes to Trash for 30 days.</p>",
    )
    article = normalize_article(raw)
    assert article.slug == "how-to-use-trash-to-restore-deleted-content"
    assert article.markdown.startswith(
        "# How to Use Trash to Restore Deleted Content\n"
        "Article ID: 58353855836307\n"
        "Article URL: https://support.optisigns.com/hc/en-us/articles/58353855836307\n"
        "Last Updated: 2026-12-11T18:06:45Z\n\n"
        "Content you delete goes to Trash for 30 days."
    )
    assert len(article.content_hash) == 64
    assert article.content_hash == normalize_article(raw).content_hash


def test_slug_fallback_and_save_articles_handles_collisions(tmp_path: Path):
    assert slugify("   !!!   ", fallback_id=99) == "article-99"
    fallback = normalize_article(
        RawArticle(
            id=99,
            title="   !!!   ",
            html_url="https://support.optisigns.com/hc/en-us/articles/99",
            updated_at="2026-12-01T00:00:00Z",
            body="<p>Body</p>",
        )
    )
    assert fallback.slug == "article-99"

    first = normalize_article(
        RawArticle(
            id=1,
            title="FAQ",
            html_url="https://support.optisigns.com/hc/en-us/articles/1",
            updated_at="2026-12-01T00:00:00Z",
            body="<p>First FAQ</p>",
        )
    )
    second = normalize_article(
        RawArticle(
            id=2,
            title="FAQ",
            html_url="https://support.optisigns.com/hc/en-us/articles/2",
            updated_at="2026-12-01T00:00:00Z",
            body="<p>Second FAQ</p>",
        )
    )
    paths = save_articles([first, second], tmp_path)
    assert [p.name for p in paths] == ["faq.md", "faq-2.md"]
    assert "First FAQ" in paths[0].read_text(encoding="utf-8")
    assert "Second FAQ" in paths[1].read_text(encoding="utf-8")
