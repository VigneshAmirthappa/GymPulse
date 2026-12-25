"""Gym rules (issue #12), step 2: read the PDF and cut it into chunks."""

import re
from collections import Counter
from pathlib import Path

import pytest
from fpdf import FPDF

from app.rag.chunk import UnreadableRules, read_pages, read_rules

SAMPLE_PDF = (Path(__file__).parent.parent / "samples" / "gym_rules.pdf").read_bytes()


@pytest.fixture(scope="module")
def chunks():
    return read_rules(SAMPLE_PDF)


def make_pdf(*pages):
    """A small PDF: each page is a list of lines."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=11)
    for lines in pages:
        pdf.add_page()
        for line in lines:
            pdf.multi_cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


# --- The sample rule book ----------------------------------------------------------


def test_every_section_is_one_chunk(chunks):
    chunks_per_section = Counter(chunk.section for chunk in chunks if chunk.section)
    assert len(chunks_per_section) == 14
    assert set(chunks_per_section.values()) == {1}  # no section is over 500 words


def test_no_text_is_lost(chunks):
    all_text = "\n".join(chunk.text for chunk in chunks)
    for page in read_pages(SAMPLE_PDF):
        for line in page.splitlines():
            assert line in all_text


def test_every_chunk_starts_with_its_heading_and_no_rule_is_cut_in_half(chunks):
    for chunk in chunks[1:]:  # the first chunk is the title of the rule book
        heading, first_rule, *_ = chunk.text.splitlines()
        assert heading == chunk.section
        assert re.match(r"\d+\.\d+ ", first_rule)  # e.g. "4.1 Freezing pauses ..."
        assert chunk.text.endswith(".")


def test_chunks_have_no_page_numbers(chunks):
    for chunk in chunks:
        assert "Page " not in chunk.text


def test_pages_are_right(chunks):
    pages = {chunk.section: chunk.page for chunk in chunks}
    assert pages["4. Freezing a membership"] == 1
    assert pages["7. Personal training"] == 2
    assert pages["12. Health and safety"] == 3


# --- A section over 500 words ------------------------------------------------------


def test_a_long_section_is_cut_again_between_its_rules():
    # 60 rules of 13 words each = 780 words
    rules = [f"1.{i} Guests must sign the form and stay with the member all day." for i in range(1, 61)]
    chunks = read_rules(make_pdf(["1. Guests", *rules]))
    assert len(chunks) == 2

    rules_per_chunk = []
    for chunk in chunks:
        heading, *lines = chunk.text.splitlines()
        assert heading == chunk.section == "1. Guests"  # the heading is repeated on each piece
        assert len(chunk.text.split()) <= 510  # 500 words, plus the heading
        assert set(lines) <= set(rules)  # no rule is cut in half
        rules_per_chunk.append(set(lines))

    first, second = rules_per_chunk
    assert first | second == set(rules)  # no rule is lost
    assert first & second  # the pieces overlap


# --- Other PDFs --------------------------------------------------------------------


def test_a_section_can_go_on_to_the_next_page():
    pdf = make_pdf(["1. Guests", "1.1 Guests must sign", "Page 1"], ["the health form.", "Page 2"])
    [chunk] = read_rules(pdf)
    assert chunk.section == "1. Guests" and chunk.page == 1
    assert chunk.text.split() == "1. Guests 1.1 Guests must sign the health form.".split()


def test_a_contents_page_does_not_confuse_the_page_numbers():
    contents = ["1. Guests 2", "2. Lockers 2"]
    rules_page = ["1. Guests", "1.1 Sign the form.", "2. Lockers", "2.1 Lockers are free."]
    pages = {chunk.section: chunk.page for chunk in read_rules(make_pdf(contents, rules_page))}
    assert pages["1. Guests"] == 2 and pages["2. Lockers"] == 2


def test_a_list_of_short_rules_is_not_lost():
    pdf = make_pdf(["1. Wear clean shoes", "2. Bring a towel"], ["3. Be kind"])
    chunks = read_rules(pdf)
    assert [(chunk.text, chunk.page) for chunk in chunks] == [
        ("1. Wear clean shoes", 1), ("2. Bring a towel", 1), ("3. Be kind", 2)]


def test_a_numbered_sentence_is_not_a_heading():
    [chunk] = read_rules(make_pdf(["1. Wear clean shoes.", "2. Bring a towel."]))
    assert chunk.section == ""


def test_a_pdf_without_headings_is_cut_by_size():
    sentences = [f"Rule number {i} says that members should be kind to each other." for i in range(60)]
    chunks = read_rules(make_pdf([" ".join(sentences)]))
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.section == ""
        assert len(chunk.text.split()) <= 510


@pytest.mark.parametrize("pdf_file", [b"not a pdf", b"", make_pdf([]), make_pdf(["Page 1 of 1"])])
def test_files_without_readable_text_are_refused(pdf_file):
    with pytest.raises(UnreadableRules):
        read_rules(pdf_file)
