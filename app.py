"""Minimal CLI to query OptiBot via the Gemini File Search Store (`kb-support-store`).

Usage:
    python app.py "How do I add a YouTube video?"
"""

import os
import sys

from google.genai import types

from main import _load_dotenv
from src.vector_store import VectorStore

# Verbatim system prompt required by the take-home test.
SYSTEM_PROMPT = (
    "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
    "• Tone: helpful, factual, concise.\n"
    "• Only answer using the uploaded docs.\n"
    "• Max 5 bullet points; else link to the doc.\n"
    '• Cite up to 3 "Article URL:" lines per reply.'
)


def ask_bot(question: str, store: VectorStore, model: str) -> str:
    """Query Gemini grounded strictly on the remote File Search Store.

    Input:
        question: User support question (e.g. "How do I add a YouTube video?").
        store: VectorStore connected to the API-populated Gemini File Search Store.
        model: Gemini model ID (e.g. "gemini-3.8-flash").
    Output:
        Concise grounded answer text with cited "Article URL:" lines.
    """
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[store.get_or_create_store()]))],
    )
    resp = store.client.models.generate_content(model=model, contents=question, config=config)
    return (resp.text or "No answer found in the uploaded docs.").strip()


def main(argv: list[str] | None = None) -> int:
    """Read the question from CLI args, query OptiBot, and print the answer."""
    args = sys.argv[1:] if argv is None else argv
    question = " ".join(args).strip()
    if not question:
        print('Usage: python app.py "How do I add a YouTube video?"', file=sys.stderr)
        return 1

    _load_dotenv()
    api_key = os.environ.get("API_KEY")
    if not api_key:
        print("Error: set API_KEY in .env before running app.py.", file=sys.stderr)
        return 1

    store_name = os.environ.get("VECTOR_STORE_NAME", "kb-support-store")
    model = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    store = VectorStore(api_key=api_key, store_name=store_name)

    print(ask_bot(question, store, model))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
