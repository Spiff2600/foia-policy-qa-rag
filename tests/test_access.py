"""The access decision and the caller seam, tested on their own."""

import pytest

from access import azure_security_filter, can_read, normalize_groups
from identity import DEMO_HEADER, IdentityError, resolve_caller


def test_one_shared_group_is_enough():
    assert can_read(["hr", "legal"], frozenset({"public", "legal"}))
    assert not can_read(["hr", "legal"], frozenset({"public", "staff"}))


@pytest.mark.parametrize("label", [None, [], "public", {"public": True}, [1], [None]])
def test_missing_empty_or_malformed_label_is_unreadable(label):
    assert not can_read(label, frozenset({"public", "p", "u"}))


def test_caller_with_no_groups_reads_nothing():
    assert not can_read(["public"], frozenset())


@pytest.mark.parametrize("bad", ["two words", "a,b", "it's", "x')", "", "-lead", 7])
def test_group_names_are_checked(bad):
    with pytest.raises(ValueError):
        normalize_groups([bad])


def test_a_bare_string_is_not_a_group_list():
    with pytest.raises(ValueError):
        normalize_groups("public")


def test_azure_filter_follows_the_documented_shape():
    built = azure_security_filter("group_ids", frozenset({"staff", "legal"}))
    assert built == "group_ids/any(g:search.in(g, 'legal,staff', ','))"


def test_azure_filter_for_no_groups_is_none():
    assert azure_security_filter("group_ids", frozenset()) is None


@pytest.mark.parametrize("field", ["group ids", "g/any(x)", "", "1st"])
def test_azure_filter_rejects_an_unsafe_field_name(field):
    with pytest.raises(ValueError):
        azure_security_filter(field, frozenset({"staff"}))


def test_azure_filter_rejects_an_unsafe_group():
    with pytest.raises(ValueError):
        azure_security_filter("group_ids", frozenset({"x') or (1 eq 1"}))


def test_no_header_means_anonymous_with_public_only():
    caller = resolve_caller({})
    assert (caller.id, caller.groups) == ("anonymous", frozenset({"public"}))


def test_demo_user_gets_the_directory_groups_and_public():
    caller = resolve_caller({DEMO_HEADER: "counsel.demo"})
    assert caller.groups == frozenset({"public", "staff", "legal"})
    assert "unverified" in caller.source


def test_unknown_demo_user_is_rejected():
    with pytest.raises(IdentityError):
        resolve_caller({DEMO_HEADER: "nobody.here"})


def test_a_caller_cannot_name_their_own_groups():
    caller = resolve_caller({DEMO_HEADER: "staff.demo", "X-Demo-Groups": "legal,hr"})
    assert caller.groups == frozenset({"public", "staff"})
