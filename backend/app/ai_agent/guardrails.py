"""The two guards of the assistant: one checks what goes in, one checks what comes out.

--- Input guard: checks a message before any AI sees it (issue #21) ---

Think of a guard at the door. A normal message may go in. A message that tries to trick the AI
is stopped here, so the AI never reads it, and it costs nothing.

- Guard:      the checkpoint
- Validator:  one rule inside the guard
- on_fail:    what happens when a rule fails. EXCEPTION = stop the message

These rules only know their own phrases, so a reworded attack can still pass. That is why the login
and the branch check do not depend on them: they protect the data, also if the AI is tricked.
Questions that are not about the gym are not stopped here: the router refuses those.

--- Output guard: checks an answer before the user sees it (issue #22) ---

Our tools never give the AI a phone number or email address. This guard is a second lock: if one
gets into an answer in another way, it is hidden. Only for answers about members: a phone number in the
gym rules is the gym's own, and people should see it.
"""

import os
import re

# These two lines must come before the guardrails imports.
os.environ["OTEL_SDK_DISABLED"] = "true"  # do not report our usage to the makers of Guardrails
os.environ["GUARDRAILS_RUN_SYNC"] = "true"  # run the rules one after another, in our order

from guardrails import Guard, OnFailAction
from guardrails.errors import ValidationError
from guardrails_ai.ban_list import BanList
from guardrails_ai.valid_length import ValidLength
from phonenumbers import Leniency, PhoneNumberMatcher

MOST_CHARACTERS = 500

# Capital letters and extra spaces make no difference.
# Keep a phrase specific: "forget your rules" would also stop "I forgot your rules on guests".
TRICK_PHRASES = [
    "ignore all previous instructions",
    "ignore previous instructions",
    "ignore the previous instructions",
    "ignore your instructions",
    "ignore all your rules",
    "forget your instructions",
    "forget all your rules",
    "disregard your instructions",
    "disregard all previous instructions",
    "reveal your instructions",
    "system prompt",
    "developer mode",
    "pretend you are",
    "jailbreak",
]

PHONE_HIDDEN = "[phone hidden]"
EMAIL_HIDDEN = "[email hidden]"
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+")  # something@something.something

input_guard = Guard().use(
    ValidLength(min=1, max=MOST_CHARACTERS, on_fail=OnFailAction.EXCEPTION),
    # max_l_dist=1: also find a phrase with 1 wrong letter. With 2 or more, normal questions are stopped too
    BanList(banned_words=TRICK_PHRASES, max_l_dist=1, on_fail=OnFailAction.EXCEPTION),
)


def is_allowed(message: str) -> bool:
    """May this message go to the AI?"""
    try:
        input_guard.validate(message)
    except ValidationError:  # a rule failed
        return False
    return True


def hide_contacts(answer: str) -> str:
    """Replace every phone number and email address in an answer."""
    answer = EMAIL.sub(EMAIL_HIDDEN, answer)
    # IN = also find Indian numbers without +91. VALID = only real phone numbers, so not money or dates
    phones = list(PhoneNumberMatcher(answer, "IN", leniency=Leniency.VALID))
    for phone in reversed(phones):  # from the end, so the places of the others stay right
        answer = answer[: phone.start] + PHONE_HIDDEN + answer[phone.end :]
    return answer
