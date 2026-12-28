"""The output guard: checks an answer before the user sees it (issue #22).

Our tools never give the AI a phone number or email address. This guard is a second lock: if one
gets into an answer in another way, it is hidden. Only for answers about members: a phone number in the
gym rules is the gym's own, and people should see it.
"""

import re

from phonenumbers import Leniency, PhoneNumberMatcher

PHONE_HIDDEN = "[phone hidden]"
EMAIL_HIDDEN = "[email hidden]"
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+")  # something@something.something


def hide_contacts(answer: str) -> str:
    """Replace every phone number and email address in an answer."""
    answer = EMAIL.sub(EMAIL_HIDDEN, answer)
    # IN = also find Indian numbers without +91. VALID = only real phone numbers, so not money or dates
    phones = list(PhoneNumberMatcher(answer, "IN", leniency=Leniency.VALID))
    for phone in reversed(phones):  # from the end, so the places of the others stay right
        answer = answer[: phone.start] + PHONE_HIDDEN + answer[phone.end :]
    return answer
