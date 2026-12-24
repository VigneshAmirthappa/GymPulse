"""Gym rules (issue #12), step 3: save the chunks in ChromaDB and search them by meaning."""

from pathlib import Path

import pytest

from app.rag.chunk import Chunk, read_rules
from app.rag.store import get_collection, save_chunks, search_rules

SAMPLE_PDF = (Path(__file__).parent.parent / "samples" / "gym_rules.pdf").read_bytes()


def test_every_chunk_is_saved_with_its_section_and_page():
    chunks = read_rules(SAMPLE_PDF)
    save_chunks(chunks)
    saved = get_collection().get()
    assert sorted(saved["documents"]) == sorted(chunk.text for chunk in chunks)
    assert {"section": "4. Freezing a membership", "page": 1} in saved["metadatas"]


@pytest.mark.parametrize("question, section", [
    ("Can I pause my plan while I travel?", "4. Freezing a membership"),
    ("Can I get my money back if I am sick?", "5. Cancellation and refunds"),
    ("Can I bring a friend with me?", "8. Guests and trial visits"),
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
