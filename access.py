"""The access decision: may a caller with these groups read this passage?

Every search backend goes through this file. ``can_read`` decides for the local
backends. ``azure_security_filter`` writes the same rule as a filter for Azure AI
Search, where the service applies it.

The rule is: a passage is readable when its label and the caller's groups share
at least one group. Anything else fails closed. A passage with no label, an
empty label, or a label that is not a list of names is readable by nobody.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# Letters, digits, dot, underscore and hyphen only. This keeps group names safe
# to place inside a filter string, and it rules out the comma used as separator.
GROUP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


def normalize_groups(groups: Iterable[str]) -> frozenset[str]:
    """Check every group name and return them as a frozenset."""
    if isinstance(groups, (str, bytes)) or not isinstance(groups, Iterable):
        raise ValueError("Groups must be a list of names, not a single string.")
    checked = set()
    for group in groups:
        if not isinstance(group, str) or not GROUP_NAME.fullmatch(group):
            raise ValueError(f"Not a valid group name: {group!r}")
        checked.add(group)
    return frozenset(checked)


def can_read(label: object, caller_groups: frozenset[str]) -> bool:
    """True only when ``label`` is a non-empty list that names a caller group."""
    if not isinstance(label, list) or not label:
        return False
    return any(isinstance(group, str) and group in caller_groups for group in label)


def azure_security_filter(field: str, caller_groups: frozenset[str]) -> str | None:
    """The OData filter that trims Azure AI Search results to the caller's groups.

    This is the ``search.in`` pattern from Microsoft Learn, "Security filters for
    trimming results":
    https://learn.microsoft.com/en-us/azure/search/search-security-trimming-for-azure-search

    Returns None when the caller has no groups. The retriever then returns
    nothing and does not call the service.
    """
    if not FIELD_NAME.fullmatch(field or ""):
        raise ValueError(f"Not a valid index field name: {field!r}")
    groups = sorted(normalize_groups(caller_groups))
    if not groups:
        return None
    return f"{field}/any(g:search.in(g, '{','.join(groups)}', ','))"
