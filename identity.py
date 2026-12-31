"""Who is asking. This is the one seam between the API and a real sign-in.

NOTHING HERE PROVES WHO THE CALLER IS. ``resolve_caller`` below is a stand-in.
It reads a plain request header and looks the name up in a made-up directory.
Anyone who can reach the API can send any name. It exists so the rest of the
code (trimming, audit log, tests) has a caller to work with.

Before real use, replace the body of ``resolve_caller`` with code that:

1. validates a signed token from your identity provider (signature, issuer,
   audience, expiry), and
2. reads the user id and the group claims from that token, or looks the groups
   up in the directory with the validated user id.

Keep the return type. Nothing else in the repo needs to change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from access import normalize_groups

DEMO_HEADER = "X-Demo-User"
DEMO_SOURCE = "demo-header-unverified"

# The group every caller gets, signed in or not. A document is public only when
# its label says so.
EVERYONE = "public"

# Made-up users for the demo and the evaluation. Not real people.
DEMO_DIRECTORY: dict[str, frozenset[str]] = {
    "staff.demo": frozenset({"staff"}),
    "analyst.demo": frozenset({"staff", "foia-office"}),
    "counsel.demo": frozenset({"staff", "legal"}),
    "hr.demo": frozenset({"staff", "hr"}),
}


class IdentityError(Exception):
    """The caller could not be resolved. The API answers 401."""


@dataclass(frozen=True)
class Caller:
    id: str
    groups: frozenset[str]
    source: str  # how the identity was established; written to the audit log


def demo_caller(user: str | None) -> Caller:
    """The demo directory lookup. Also used by ``evaluate.py``."""
    if not user or user == "anonymous":
        return Caller("anonymous", frozenset({EVERYONE}), DEMO_SOURCE)
    if user not in DEMO_DIRECTORY:
        raise IdentityError("Unknown caller.")
    groups = normalize_groups(DEMO_DIRECTORY[user] | {EVERYONE})
    return Caller(user, groups, DEMO_SOURCE)


def resolve_caller(headers: Mapping[str, str]) -> Caller:
    """STAND-IN. Trusts the ``X-Demo-User`` header. Do not use as is."""
    return demo_caller((headers.get(DEMO_HEADER) or "").strip() or None)
