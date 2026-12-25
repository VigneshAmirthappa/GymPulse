"""Ask the real AI some sample questions and check its answers and the sections it cites (issue #13).

The normal tests use a pretend AI, because the real one costs a little money and needs a key.
Upload samples/gym_rules.pdf first, then run:

    docker compose exec api python -m app.rag.check_answers
"""

from app.rag.answer import NoRules, RuleAnswer, answer_question
from app.rag.store import AINotAvailable

# Each question, the number of the section that answers it, and a word the answer must have.
# None = not in the rules.
QUESTIONS = [
    ("Can I pause my plan while I travel?", 4, "freez"),
    ("I have a monthly plan. Can I freeze it?", 4, "no"),
    ("Can I get my money back if I am sick?", 5, "doctor"),
    ("My doctor says I cannot exercise for 2 weeks. Can I get a refund?", 5, "60"),
    ("Can I bring a friend with me?", 8, "guest"),
    ("What shoes should I wear?", 9, "sports shoes"),
    ("Is the gym open at 3 pm on Sunday?", 1, "no"),
    ("Can I give my membership to my brother?", 6, "500"),
    ("Can I take photos in the gym?", 13, "yourself"),
    ("Is there a late fee if I renew late?", 3, "no"),
    ("Can my 14 year old son join?", 2, "16"),
    ("How much does a personal locker cost?", 11, "200"),
    ("Is there a swimming pool?", None, ""),
    ("Do you have yoga classes?", None, ""),
    ("What is the capital of France?", None, ""),
]


def is_correct(result: RuleAnswer, section_number: int | None, word: str) -> bool:
    """Was the right section cited, and is the word in the answer? Or: was it rightly "not in the rules"?"""
    if section_number is None:
        return not result.found
    cited = any(source.section.startswith(f"{section_number}. ") for source in result.sources)
    return cited and word in result.answer.lower()


def main() -> None:
    correct = 0
    for question, section_number, word in QUESTIONS:
        try:
            result = answer_question(question)
        except (AINotAvailable, NoRules) as error:
            raise SystemExit(str(error)) from None
        ok = is_correct(result, section_number, word)
        correct += ok
        print(f"{'OK   ' if ok else 'WRONG'} {question}\n      {result.answer}\n")
        for source in result.sources:
            print(f"      > page {source.page}: {source.text}")
        print()
    print(f"{correct} of {len(QUESTIONS)} correct")


if __name__ == "__main__":
    main()
