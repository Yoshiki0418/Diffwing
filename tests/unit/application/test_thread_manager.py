import pytest

from diffwing.application import WorkspaceContext
from diffwing.application.thread_manager import ThreadManager

CONTEXT = WorkspaceContext(owner_uid=1001, workspace_id="/repo")


def test_failed_registration_keeps_the_previous_turns_and_other_threads() -> None:
    threads = ThreadManager()
    with threads.link_turn("turn_1", thread_id=None, context=CONTEXT) as first:
        assert first.turn_ids == ["turn_1"]
    with threads.link_turn("turn_2", thread_id=None, context=CONTEXT) as second:
        assert second.turn_ids == ["turn_2"]

    with (
        pytest.raises(RuntimeError, match="registration failed"),
        threads.link_turn("turn_3", thread_id=first.thread_id, context=CONTEXT),
    ):
        raise RuntimeError("registration failed")

    assert first.thread_id != second.thread_id
    assert threads.get_thread(first.thread_id).turn_ids == ["turn_1"]
    assert threads.get_thread(second.thread_id).turn_ids == ["turn_2"]


def test_rollback_preserves_a_later_successful_registration() -> None:
    threads = ThreadManager()
    with (
        pytest.raises(RuntimeError, match="registration failed"),
        threads.link_turn("rejected", thread_id="same", context=CONTEXT),
    ):
        with threads.link_turn("accepted", thread_id="same", context=CONTEXT) as thread:
            assert thread.turn_ids == ["rejected", "accepted"]
        raise RuntimeError("registration failed")

    assert threads.get_thread("same").turn_ids == ["accepted"]
