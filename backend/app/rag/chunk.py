"""Read the gym rules PDF and cut it into small pieces ("chunks") that we can search.

Start at read_rules(), at the bottom:
1. read_pages          gets the text out of the PDF
2. document_splitter   document chunking: cuts at each heading, so each section is one chunk
3. recursive_splitter  recursive chunking: cuts a section again, only if it is too long
4. find_page           finds the page, so an answer can say "Section 4, page 1"
"""

import io
import re
from dataclasses import dataclass

import pdfplumber
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

# A heading is a short numbered line without a full stop, like "4. Freezing a membership".
HEADING = re.compile(r"^(\d{1,2}\. [A-Z].{0,60}[^.\n])$", re.MULTILINE)
# Lines that only show the page number, like "Gym Rules | Page 1 of 3".
PAGE_NUMBER = re.compile(r"^(.*Page \d+ of \d+|Page \d+|\d+)$", re.MULTILINE)

# Document chunking: cut at the headings. LangChain knows a heading by the "# " in front of it.
document_splitter = MarkdownHeaderTextSplitter([("#", "section")], strip_headers=False)

# Recursive chunking: cut a long section into pieces of up to 500 words, so we do not send too
# much text to the AI. In our test with long sections, 140 words missed more of the right rules,
# and no limit sent twice as much text.
recursive_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=50,  # repeat up to 50 words in the next piece, so related rules stay together
    length_function=lambda text: len(text.split()),  # count words, not letters
    separators=[r"\n(?=\d+\.\d+ )", r"\n", " "],  # cut before a rule ("5.4 ..."), else at a line, else at a word
    is_separator_regex=True,
)


class UnreadableRules(ValueError):
    """The file is not a PDF we can read text from."""


@dataclass
class Chunk:
    text: str
    section: str  # its heading, or "" if it has none
    page: int     # the page it starts on


def read_pages(pdf_file: bytes) -> list[str]:
    """Get the text of each page, without the page numbers."""
    try:
        with pdfplumber.open(io.BytesIO(pdf_file)) as pdf:
            pages = [PAGE_NUMBER.sub("", page.extract_text() or "") for page in pdf.pages]
    except Exception:
        raise UnreadableRules("Could not read this file. Is it really a PDF?") from None
    if not "".join(pages).strip():
        raise UnreadableRules("No text found in this PDF. Is it a scan? Only PDFs with real text can be read")
    return pages


def find_page(pages: list[str], text: str) -> int:
    """The number of the page this text starts on."""
    first_line = text.splitlines()[0]
    for number, page in enumerate(pages, start=1):
        if first_line in page.splitlines():
            return number
    return 1


def read_rules(pdf_file: bytes) -> list[Chunk]:
    """PDF file in, chunks out."""
    pages = read_pages(pdf_file)
    chunks = []
    # A PDF has no "# " in front of its headings, so we add it for the document splitter.
    marked_text = HEADING.sub(r"# \1", "\n".join(pages))

    for section in document_splitter.split_text(marked_text):
        heading = section.metadata.get("section", "")
        section_text = section.page_content.removeprefix("# ")

        for text in recursive_splitter.split_text(section_text):  # a short section stays in one piece
            page = find_page(pages, text)
            if not text.startswith(heading):  # a later piece of a long section: repeat the heading
                text = heading + "\n" + text
            chunks.append(Chunk(text, heading, page))
    return chunks
