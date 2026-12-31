"""Selection stays within one authorized preservation slot."""
from bilqis_mlx.runtime.bamf_operator.session_parts.weakness_search import select_preservation_row


def test_fresh_match_wins_even_in_a_later_draw():
    old = (1, ({"id": "old"},), "first")
    fresh = (2, ({"id": "fresh"},), "second")
    result = select_preservation_row(iter((old, fresh)), {"old"}, set(), lambda row: True)
    assert result == (*fresh, fresh[1][0])


def test_replay_keeps_original_authority_and_excludes_reserved_or_wrong_class():
    first = (1, ({"id": "reserved"}, {"id": "old"}), "first")
    second = (2, ({"id": "wrong"},), "second")
    def choose(reserved):
        return select_preservation_row(iter((first, second)), {"reserved", "old"},
                                       reserved, lambda row: row["id"] != "wrong")
    assert choose({"reserved"}) == (*first, first[1][1])
    assert choose({"reserved", "old"}) is None
