import pytest

from retrievers import stem, tokenize


@pytest.mark.parametrize(
    "words",
    [
        ["expedite", "expedited", "expediting", "expedites"],
        ["appeal", "appeals", "appealed", "appealing"],
        ["redact", "redacted", "redaction", "redactions"],
        ["exempt", "exemption", "exemptions"],
        ["agency", "agencies"],
        ["process", "processed", "processing", "processes"],
        ["release", "released", "releases", "releasing"],
        ["deny", "denied", "denies"],
        ["notify", "notified"],
        ["stop", "stopped", "stopping"],
    ],
)
def test_forms_of_one_word_share_a_stem(words):
    assert len({stem(w) for w in words}) == 1


@pytest.mark.parametrize(
    "one, other",
    [("policy", "police"), ("record", "recall"), ("state", "staff"), ("fee", "feed")],
)
def test_different_words_stay_apart(one, other):
    assert stem(one) != stem(other)


@pytest.mark.parametrize("word", ["fee", "day", "use", "foia", "status", "process"])
def test_short_and_awkward_words_are_left_alone(word):
    assert stem(word) == word


def test_known_stemmer_misses():
    # A light stemmer does not know irregular forms or related nouns. These stay
    # as tests so the limit is on record.
    assert stem("decide") != stem("decision")
    assert stem("withhold") != stem("withheld")


def test_tokenize_without_stemming_is_the_old_behavior():
    assert tokenize("The expedited requests", stem_words=False) == [
        "expedited",
        "request",
    ]
    assert tokenize("The expedited requests") == ["expedit", "request"]
