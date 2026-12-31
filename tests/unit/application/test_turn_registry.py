import pytest

from diffwing.application.turn_registry import TurnRegistry
from diffwing.application.turn_state import TurnState


def test_duplicate_turn_id_cannot_replace_another_threads_state() -> None:
    turns = TurnRegistry()
    original = TurnState(thread_id="a", turn_id="turn_1")
    turns.register_turn(original)

    with pytest.raises(ValueError, match="already registered"):
        turns.register_turn(TurnState(thread_id="b", turn_id="turn_1"))
    assert turns.get_turn("turn_1") is original
