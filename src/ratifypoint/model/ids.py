"""Record ids: `<kind>-<slug>-<4>`, or `<kind>-<6>` when the title has no latin."""

import hashlib
import re
import secrets
import string
from base64 import urlsafe_b64encode
from collections.abc import Container

ALPHABET = string.digits + string.ascii_lowercase
SLUG_WORDS = 5
SLUG_LIMIT = 40


def new_id(kind: str, title: str, taken: Container[str]) -> str:
    """A new id that is not in `taken`."""
    words = " ".join(title.lower().split()[:SLUG_WORDS])
    slug = re.sub(r"[^a-z0-9]+", "-", words).strip("-")[:SLUG_LIMIT].rstrip("-")
    if slug:
        prefix = f"{kind}-{slug}"
        length = 4
    else:
        prefix = kind
        length = 6
    while True:
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(length))
        record_id = f"{prefix}-{suffix}"
        if record_id not in taken:
            return record_id


def short_id(identity: str) -> str:
    """A stable store-qualified handle for one immutable version ID."""
    store = identity.partition("~")[0]
    digest = hashlib.sha256(identity.encode()).digest()[:9]
    return store + "~r-" + urlsafe_b64encode(digest).decode("ascii")
