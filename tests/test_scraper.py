"""Unit tests for the minimal in-memory Scraper."""

from src.scraper import RawArticle, Scraper


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FakeSession:
    def __init__(self, responses: dict[str, dict]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url: str, params: dict | None = None, timeout: int = 15):
        self.calls.append((url, params))
        return _FakeResponse(self.responses[url])


def test_fetch_articles_paginates_all_pages_with_per_page():
    page1 = "https://example.test/api/articles.json"
    page2 = "https://example.test/api/articles.json?page=2&per_page=30"
    session = _FakeSession(
        {
            page1: {
                "articles": [
                    {
                        "id": 1,
                        "title": "First Article",
                        "html_url": "https://support.example.test/articles/1",
                        "updated_at": "2026-12-11T18:06:45Z",
                        "draft": False,
                        "body": "<h3>Hello</h3><p>World</p>",
                    },
                    {
                        "id": 2,
                        "title": "Draft Article",
                        "html_url": "https://support.example.test/articles/2",
                        "updated_at": "2026-12-11T18:06:45Z",
                        "draft": True,
                        "body": "<p>Hidden</p>",
                    },
                    {
                        "id": 3,
                        "title": "Empty Article",
                        "html_url": "https://support.example.test/articles/3",
                        "updated_at": "2026-12-11T18:06:45Z",
                        "draft": False,
                        "body": "   ",
                    },
                ],
                "next_page": page2,
            },
            page2: {
                "articles": [
                    {
                        "id": 4,
                        "title": "Second Article",
                        "html_url": "https://support.example.test/articles/4",
                        "updated_at": "2026-12-12T10:00:00Z",
                        "draft": False,
                        "body": "<p>Page 2 body</p>",
                    }
                ],
                "next_page": None,
            },
        }
    )

    articles = Scraper(api_url=page1, session=session).fetch_articles(per_page=30)

    assert session.calls == [
        (page1, {"per_page": 30}),
        (page2, None),
    ]
    assert articles == [
        RawArticle(
            id=1,
            title="First Article",
            html_url="https://support.example.test/articles/1",
            updated_at="2026-12-11T18:06:45Z",
            body="<h3>Hello</h3><p>World</p>",
        ),
        RawArticle(
            id=4,
            title="Second Article",
            html_url="https://support.example.test/articles/4",
            updated_at="2026-12-12T10:00:00Z",
            body="<p>Page 2 body</p>",
        ),
    ]
