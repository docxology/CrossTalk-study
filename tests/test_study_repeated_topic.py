"""Verify phrase detection respects omitted token boundaries."""

from crosstalk.study_repeated_topic import hit_families, masks, phrase_index
from crosstalk.study_repetition import RepeatedPassage, tokens


def test_mask_can_remove_a_hit_and_cannot_join_words() -> None:
    words = tokens("software quality assurance and software static architecture")
    phrases = phrase_index(
        {"assurance": [tokens("quality assurance")], "design": [tokens("software architecture")]}
    )
    assert hit_families(words, phrases) == {"assurance"}
    assert hit_families(words, phrases, {1, 6}) == set()


def test_later_page_mask_merges_overlapping_extents() -> None:
    candidates = (
        RepeatedPassage(1, 5, 1, 11, 36, "a"),
        RepeatedPassage(2, 5, 2, 23, 64, "b"),
        RepeatedPassage(2, 6, 2, 11, 36, "c"),
    )
    assert masks(candidates, 64) == {5: set(range(23, 87))}
    assert masks(candidates, 32)[5] == set(range(11, 87))
