"""Google sign-in, for the live site only. On your own computer this is off.

On Google Cloud a guard called IAP (Identity-Aware Proxy) stands in front of the app:
1. A visitor opens the link, and IAP asks them to sign in with Google.
2. IAP adds a signed note to every request: "this is asha@example.com".
3. We check the signature here, so nobody can write such a note themselves.

There are no new accounts. The owner uses the admin account, and everyone else
uses the account of one demo manager (see google_account).
"""

import jwt

from app.config import settings

NOTE_HEADER = "X-Goog-IAP-JWT-Assertion"  # where IAP puts the note
SIGNED_BY = "https://cloud.google.com/iap"

# Google's public keys: they can check a signature, but not make one. PyJWT downloads and keeps them.
google_keys = jwt.PyJWKClient("https://www.gstatic.com/iap/verify/public_key-jwk")


def is_on() -> bool:
    return bool(settings.iap_audience)


def email_from_note(note: str) -> str:
    """Check the note and return the visitor's email. Raises jwt.PyJWTError if anything is wrong."""
    claims = jwt.decode(
        note,
        google_keys.get_signing_key_from_jwt(note).key,
        algorithms=["ES256"],
        audience=settings.iap_audience,  # a note for another app is refused
        issuer=SIGNED_BY,
        leeway=30,  # seconds: two clocks are never exactly equal
        options={"require": ["exp", "iat", "aud", "iss", "email"]},
    )
    return claims["email"]


def google_account(email: str) -> str:
    """Which GymPulse account this visitor uses."""
    owner = settings.owner_email.strip().lower()
    is_owner = owner != "" and email.strip().lower() == owner  # no owner set: nobody becomes the admin
    return settings.admin_account if is_owner else settings.visitor_account
