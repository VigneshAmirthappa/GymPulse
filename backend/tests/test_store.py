"""Gym rules (issue #12), step 3: save the chunks in ChromaDB and search them by meaning."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.config import settings
from app.rag import store
from app.rag.chunk import Chunk, read_rules
from app.rag.store import AINotAvailable, get_collection, save_chunks, search_rules

REAL_MAKE_EMBEDDINGS = store.make_embeddings  # conftest.py swaps it for a pretend one in every test
SAMPLE_PDF = (Path(__file__).parent.parent / "samples" / "gym_rules.pdf").read_bytes()


def test_every_chunk_is_saved_with_its_section_and_page():
    chunks = read_rules(SAMPLE_PDF)
    save_chunks(chunks)
    saved = get_collection().get()
    assert sorted(saved["documents"]) == sorted(chunk.text for chunk in chunks)
    assert {"section": "4. Freezing a membership", "page": 1} in saved["metadatas"]


@pytest.mark.parametrize("question, section", [
    ("How does freezing a membership work?", "4. Freezing a membership"),
    ("Is there a refund for medical reasons?", "5. Cancellation and refunds"),
    ("Can I bring a guest for a trial visit?", "8. Guests and trial visits"),
    ("What shoes should I wear?", "9. Clothing and hygiene"),
    ("Is the gym open on Sunday?", "1. Opening hours"),
])
def test_the_right_section_is_in_the_top_5(question, section):
    save_chunks(read_rules(SAMPLE_PDF))
    results = search_rules(question)
    assert len(results) == 5
    assert section in [result["section"] for result in results]


def test_the_best_match_comes_first():
    save_chunks(read_rules(SAMPLE_PDF))
    scores = [result["score"] for result in search_rules("What shoes should I wear?")]
    assert scores == sorted(scores, reverse=True)


def test_new_rules_replace_the_old_ones():
    save_chunks(read_rules(SAMPLE_PDF))
    save_chunks([Chunk("1. Pets\n1.1 Dogs are welcome.", "1. Pets", 1)])
    results = search_rules("Can I freeze my membership?")
    assert [result["section"] for result in results] == ["1. Pets"]


def test_search_finds_nothing_before_any_rules_are_saved():
    assert search_rules("Is the gym open on Sunday?") == []


def test_many_first_searches_at_the_same_moment(tmp_path):
    # In a new Python program, because the crash only happened the first time ChromaDB is opened.
    code = f"""
from concurrent.futures import ThreadPoolExecutor
from app.config import settings
settings.chroma_path = {str(tmp_path / "new")!r}
from app.rag.store import get_collection
with ThreadPoolExecutor(8) as threads:
    list(threads.map(lambda number: get_collection(), range(8)))
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_old_rules_stay_if_the_ai_is_not_available(monkeypatch):
    save_chunks([Chunk("1. Pets\n1.1 Dogs are welcome.", "1. Pets", 1)])

    def broken(texts):
        raise AINotAvailable("no internet")

    monkeypatch.setattr(store, "make_embeddings", broken)
    with pytest.raises(AINotAvailable):
        save_chunks(read_rules(SAMPLE_PDF))
    assert get_collection().count() == 1


def test_without_a_key_there_are_no_embeddings(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "")
    with pytest.raises(AINotAvailable, match="LLM_API_KEY"):
        REAL_MAKE_EMBEDDINGS(["Dogs are welcome."])
