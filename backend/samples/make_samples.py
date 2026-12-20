"""Make the 3 sample member files: members.xlsx, members.pdf and members.docx.

Each file has 6 good rows and 4 bad rows, so you can try the import in /docs
and see both kinds. The 3 files use different people, so you can import all
3 into the same branch. All names, phones and emails are made up.

Run it from the backend folder (needs requirements-dev.txt for the PDF):

    python samples/make_samples.py
"""

from datetime import date
from pathlib import Path

import docx
from fpdf import FPDF
from openpyxl import Workbook

HERE = Path(__file__).parent
HEADER = ["Full Name", "Phone", "Email", "Join Date", "Expiry Date", "Plan", "Last Visit"]

GOOD = [
    ("Arjun Mehta", "Monthly", "2026-11-25", "2026-12-25", "2026-12-17"),
    ("Kavya Iyer", "Quarterly", "2026-10-05", "2027-01-05", "2026-12-15"),
    ("Rahul Nair", "Half-yearly", "2026-07-01", "2027-01-01", "2026-11-28"),
    ("Sneha Pillai", "Annual", "2026-02-14", "2027-02-14", "2026-12-18"),
    ("Vikram Rao", "Monthly", "2026-12-01", "2027-01-01", ""),
    ("Divya Menon", "", "2026-09-10", "2026-12-10", "2026-12-01"),
]


def rows(file_number: int, first_name_tag: str) -> list[list]:
    """10 rows for one file. file_number keeps phones and emails different per file."""
    good = []
    for i, (name, plan, join, expiry, last_visit) in enumerate(GOOD):
        name = f"{name} {first_name_tag}"
        phone = f"+91 9{file_number}0000 00{i:02d}"  # e.g. +91 9100000 0003
        email = f"{name.split()[0].lower()}.{file_number}{i}@example.com"
        good.append([name, phone, email, join, expiry, plan, last_visit])

    bad = [
        # 1. no name
        ["", f"9{file_number}00000099", "", "2026-12-01", "2027-01-01", "Monthly", ""],
        # 2. expiry before join
        [f"Meera Das {first_name_tag}", "", "", "2026-12-01", "2026-11-01", "Monthly", ""],
        # 3. phone too short, and a plan that does not exist
        [f"Karthik S {first_name_tag}", "12345", "", "2026-12-01", "2027-01-01", "Gold", ""],
        # 4. same phone as the first good row
        [f"Anil Kumar {first_name_tag}", good[0][1], "", "31/02/2026", "2027-01-01", "Monthly", ""],
    ]
    return good[:3] + bad[:2] + good[3:] + bad[2:]


def as_day_first(value: str) -> str:
    """'2026-12-25' -> '25/12/2026' (the way most people in India type dates)."""
    if len(value) == 10 and value[4] == "-":
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    return value


def make_excel(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Members"
    sheet.append(HEADER)
    for row in rows(1, "(Excel)"):
        # Real Excel dates for good dates, like a person would have typed them
        sheet.append([date.fromisoformat(v) if len(v) == 10 and v[4] == "-" else v for v in row])
    for column in "ABCDEFG":
        sheet.column_dimensions[column].width = 22
    book.save(path)


def make_pdf(path: Path) -> None:
    pdf = FPDF(orientation="landscape")
    pdf.add_page()
    pdf.set_font("Helvetica", size=9)
    with pdf.table() as table:
        for row in [HEADER] + [[as_day_first(v) for v in r] for r in rows(2, "(PDF)")]:
            line = table.row()
            for value in row:
                line.cell(value)
    pdf.output(str(path))


def make_word(path: Path) -> None:
    document = docx.Document()
    document.add_heading("Members", level=1)
    data = [HEADER] + rows(3, "(Word)")  # dates as 2026-12-25
    table = document.add_table(rows=len(data), cols=len(HEADER))
    table.style = "Table Grid"
    for r, row in enumerate(data):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    document.save(path)


if __name__ == "__main__":
    make_excel(HERE / "members.xlsx")
    make_pdf(HERE / "members.pdf")
    make_word(HERE / "members.docx")
    print("Made members.xlsx, members.pdf and members.docx in", HERE)
