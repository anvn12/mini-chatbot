"""Minimal API scraper for help-center articles (raw data only, in-memory)."""

from __future__ import annotations

from dataclasses import dataclass

import requests

DEFAULT_API_URL = "https://optisignshelp.zendesk.com/api/v2/help_center/en-us/articles.json"
DEFAULT_PER_PAGE = 30


@dataclass(frozen=True)
class RawArticle:
    """Raw article extracted from one JSON item in the API response (HTML untouched).

    Fields:
        id: Unique numeric article ID from the API (used later for delta sync).
        title: Raw article title.
        html_url: Public help-center URL (used for chatbot citations, not the .json API url).
        updated_at: ISO timestamp of last update.
        body: Untouched HTML string of the article content.
    """

    id: int
    title: str
    html_url: str
    updated_at: str
    body: str


class Scraper:
    """Fetches raw help-center articles across all paginated API pages (in-memory only)."""

    def __init__(
        self,
        api_url: str = DEFAULT_API_URL,
        timeout: int = 15,
        session: requests.Session | None = None,
    ) -> None:
        self.api_url = api_url
        self.timeout = timeout
        # Allow injecting a fake session in unit tests; otherwise reuse one HTTP connection pool.
        self.session = session or requests.Session()

    def fetch_articles(self, per_page: int = DEFAULT_PER_PAGE) -> list[RawArticle]:
        """Paginate through the API until `next_page` is None and return all published articles.

        Input:
            per_page: Number of articles requested per HTTP page (default 30).
        Output:
            list[RawArticle] of all non-draft articles with a non-empty HTML body.
        """
        articles: list[RawArticle] = []
        next_url: str | None = self.api_url
        params: dict | None = {"per_page": per_page}

        while next_url:
            response = self.session.get(next_url, params=params, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            # Only send `params` on page 1; `next_page` already embeds ?page=N&per_page=M.
            params = None

            for item in data.get("articles", []):
                body = item.get("body") or ""
                # Skip unpublished drafts and blank placeholder articles.
                if item.get("draft") or not body.strip():
                    continue

                articles.append(
                    RawArticle(
                        id=int(item["id"]),
                        title=(item.get("title") or "").strip(),
                        html_url=(item.get("html_url") or "").strip(),
                        updated_at=(item.get("updated_at") or "").strip(),
                        body=body,
                    )
                )

            # Move to the next page URL, or exit the loop when `next_page` is None.
            next_url = data.get("next_page")

        return articles


def main() -> None:
    """Fetch all articles and print a short summary of the scraped data."""
    articles = Scraper().fetch_articles()
    print(f"Fetched {len(articles)} articles.")
    for article in articles[:5]:
        print(
            f"- [{article.id}] {article.title} | "
            f"updated={article.updated_at} | body={len(article.body)} chars | {article.html_url}"
        )


if __name__ == "__main__":
    main()
