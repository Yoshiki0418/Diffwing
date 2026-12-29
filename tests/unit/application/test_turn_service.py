"""応答の完了を明示的に制御し、受付と後始末を検査する。"""

import asyncio

import pytest

from diffwing.application import StartTurnRequest, TurnService
from diffwing.application.enums import MessagePhase, TurnStatus
from diffwing.application.event_log import EventData, EventLog
from diffwing.application.events import TurnCompletedEvent
from diffwing.providers.mock.fixed import fixed_response


async def test_start_returns_before_response_and_releases_only_the_finished_task() -> None:
    entered = asyncio.Event()
    release = asyncio.Event()
    calls: list[StartTurnRequest] = []

    async def respond(request: StartTurnRequest) -> str:
        calls.append(request)
        entered.set()
        await release.wait()
        return "回答"

    request = StartTurnRequest(thread_id="thread_1", prompt="調査してください")
    service = TurnService(responder=respond)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(request)
        state = service._turns[turn_id]
        try:
            await entered.wait()
            task = state.task
            assert task is not None and not task.done()
            assert state.status == TurnStatus.IN_PROGRESS
        finally:
            release.set()
        await task
        # 初回の購読が Task 終了より遅くても、先頭から読める。
        assert state.task is None
        assert state.status == TurnStatus.SUCCEEDED
        events = [event async for event in service.watch(turn_id)]

    assert calls == [request]
    assert all(event.thread_id == request.thread_id for event in events)
    start, _, answer, end = events
    assert start.type == "turn.started" and start.data.root_turn_id == turn_id
    assert answer.type == "item.completed" and answer.data.phase == MessagePhase.FINAL_ANSWER
    assert end.type == "turn.completed"
    assert end.data.started_at_ms == start.data.started_at_ms
    assert end.data.usage is None and end.data.time_to_first_token_ms is None
    assert end.data.duration_ms >= 0
    assert end.data.apply_state == "unchanged"


async def test_turn_not_owned_by_this_service_is_unknown() -> None:
    owner = TurnService(responder=fixed_response)
    other = TurnService(responder=fixed_response)
    turn_id = await owner.start_turn(StartTurnRequest(prompt="挨拶"))
    with pytest.raises(KeyError):
        other.watch(turn_id)
    async with asyncio.timeout(3):
        assert len([event async for event in owner.watch(turn_id)]) == 4


async def test_invalid_response_gives_a_single_failed_terminal_event() -> None:
    async def blank(_request: StartTurnRequest) -> str:
        return "  "

    service = TurnService(responder=blank)
    turn_id = await service.start_turn(StartTurnRequest(prompt="挨拶"))
    async with asyncio.timeout(3):
        events = [event async for event in service.watch(turn_id)]
    terminals = [event for event in events if isinstance(event, TurnCompletedEvent)]
    assert len(terminals) == 1
    assert terminals[0].data.status == TurnStatus.FAILED
    assert terminals[0].data.error is not None
    assert terminals[0].data.error.code == "response_failed"


async def test_interrupted_producer_does_not_leave_watchers_waiting() -> None:
    entered = asyncio.Event()

    async def blocked(_request: StartTurnRequest) -> str:
        entered.set()
        await asyncio.Event().wait()
        return "unreachable"

    service = TurnService(responder=blocked)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="中断例"))
        await entered.wait()
        stream = service.watch(turn_id)
        assert (await anext(stream)).seq == 1
        assert (await anext(stream)).seq == 2
        # 内部 Task の停止を模擬する。利用者向けの取消操作とは別の障害。
        task = service._turns[turn_id].task
        assert task is not None
        task.cancel()
        with pytest.raises(RuntimeError, match="incomplete"):
            await anext(stream)
        with pytest.raises(RuntimeError, match="incomplete"):
            await anext(service.watch(turn_id, after_seq=2))


async def test_recording_failure_ends_watch_and_reports_only_error_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken_append(_log: EventLog, _data: EventData) -> None:
        raise OSError("private-error-detail")

    reports: list[dict[str, object]] = []
    monkeypatch.setattr(EventLog, "append", broken_append)
    monkeypatch.setattr(asyncio.get_running_loop(), "call_exception_handler", reports.append)
    service = TurnService(responder=fixed_response)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="記録失敗"))
        with pytest.raises(RuntimeError, match="incomplete"):
            await anext(service.watch(turn_id))

    assert service._turns[turn_id].status == TurnStatus.FAILED
    assert len(reports) == 1
    assert "OSError" in str(reports[0]["message"])
    assert "private-error-detail" not in str(reports)
