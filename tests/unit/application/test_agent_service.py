"""応答の完了を明示的に制御し、受付と後始末を検査する。"""

import asyncio
import inspect
from types import CoroutineType

import pytest

from diffwing.application import (
    AgentService,
    CancelResult,
    StartTurnRequest,
    TurnNotFoundError,
    WorkspaceContext,
)
from diffwing.application.enums import MessagePhase, TurnStatus
from diffwing.application.event_log import EventData, EventLog
from diffwing.application.events import TurnCompletedEvent
from diffwing.application.thread_manager import ThreadManager
from diffwing.application.turn_registry import TurnRegistry
from diffwing.providers.mock.fixed import fixed_response

CONTEXT = WorkspaceContext(owner_uid=1001, workspace_id="/repo")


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
    threads = ThreadManager()
    turns = TurnRegistry()
    service = AgentService(responder=respond, thread_manager=threads, turn_registry=turns)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(request, context=CONTEXT)
        state = turns.get_turn(turn_id)
        try:
            await entered.wait()
            task = state.task
            assert task is not None and not task.done()
            assert state.status == TurnStatus.IN_PROGRESS
            assert threads.get_thread("thread_1").turn_ids == [turn_id]
            with pytest.raises(RuntimeError, match="running"):
                turns.remove_turn(turn_id)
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
    owner = AgentService(responder=fixed_response)
    other = AgentService(responder=fixed_response)
    turn_id = await owner.start_turn(StartTurnRequest(prompt="挨拶"), context=CONTEXT)
    with pytest.raises(TurnNotFoundError):
        other.watch(turn_id)
    with pytest.raises(TurnNotFoundError):
        other.cancel(turn_id)
    async with asyncio.timeout(3):
        assert len([event async for event in owner.watch(turn_id)]) == 4


async def test_thread_keeps_ids_in_start_order_even_when_second_finishes_first() -> None:
    release = asyncio.Event()

    async def respond(request: StartTurnRequest) -> str:
        if request.prompt == "先":
            await release.wait()
        return request.prompt

    threads = ThreadManager()
    turns = TurnRegistry()
    service = AgentService(respond, thread_manager=threads, turn_registry=turns)
    async with asyncio.timeout(3):
        first = await service.start_turn(
            StartTurnRequest(prompt="先", thread_id="a"), context=CONTEXT
        )
        try:
            second = await service.start_turn(
                StartTurnRequest(prompt="後", thread_id="a"), context=CONTEXT
            )
            history = [event async for event in service.watch(second)]
            assert len(history) == 4
            assert service.cancel(second) is CancelResult.ALREADY_COMPLETED
            assert [event async for event in service.watch(second)] == history
            assert turns.get_turn(first).status == TurnStatus.IN_PROGRESS
        finally:
            release.set()
        assert len([event async for event in service.watch(first)]) == 4

    assert threads.get_thread("a").turn_ids == [first, second]
    turns.remove_turn(first)
    with pytest.raises(TurnNotFoundError):
        service.watch(first)
    assert threads.get_thread("a").turn_ids == [first, second]
    assert turns.get_turn(second).status == TurnStatus.SUCCEEDED


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(WorkspaceContext(owner_uid=1002, workspace_id="/repo"), id="other-owner"),
        pytest.param(WorkspaceContext(owner_uid=1001, workspace_id="/elsewhere"), id="other-root"),
    ],
)
async def test_thread_cannot_be_reused_outside_its_context(other: WorkspaceContext) -> None:
    threads = ThreadManager()
    service = AgentService(fixed_response, thread_manager=threads)
    first = StartTurnRequest(prompt="依頼", thread_id="a", workspace_id=CONTEXT.workspace_id)
    turn_id = await service.start_turn(first, context=CONTEXT)
    async with asyncio.timeout(3):
        assert len([event async for event in service.watch(turn_id)]) == 4

    # 依頼に作業場所がなくても、受付側の所有者と作業場所の組で照合する。
    with pytest.raises(ValueError, match="owner|workspace"):
        await service.start_turn(StartTurnRequest(prompt="続き", thread_id="a"), context=other)
    thread = threads.get_thread("a")
    assert thread.context == CONTEXT
    assert thread.turn_ids == [turn_id]


async def test_request_workspace_cannot_override_context_even_for_a_new_thread() -> None:
    threads = ThreadManager()
    service = AgentService(fixed_response, thread_manager=threads)
    request = StartTurnRequest(prompt="依頼", thread_id="a", workspace_id="/elsewhere")
    with pytest.raises(ValueError, match="workspace"):
        await service.start_turn(request, context=CONTEXT)
    with pytest.raises(KeyError):
        threads.get_thread("a")


async def test_task_creation_failure_rolls_back_the_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    threads = ThreadManager()
    turns = TurnRegistry()
    service = AgentService(fixed_response, thread_manager=threads, turn_registry=turns)
    request = StartTurnRequest(prompt="依頼", thread_id="a")
    rejected: list[str] = []

    def reject_task(_coroutine: object, *, name: str) -> None:
        rejected.append(name)
        raise RuntimeError("task rejected")

    with monkeypatch.context() as patch:
        patch.setattr(asyncio, "create_task", reject_task)
        with pytest.raises(RuntimeError, match="task rejected"):
            await service.start_turn(request, context=CONTEXT)
    with pytest.raises(KeyError):
        threads.get_thread("a")
    with pytest.raises(TurnNotFoundError):
        turns.get_turn(rejected[0])

    turn_id = await service.start_turn(request, context=CONTEXT)
    async with asyncio.timeout(3):
        assert len([event async for event in service.watch(turn_id)]) == 4
    assert threads.get_thread("a").turn_ids == [turn_id]


async def test_response_task_creation_failure_closes_coroutine_and_ends_watch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_task = asyncio.create_task
    rejected: list[CoroutineType] = []
    reports: list[dict[str, object]] = []

    def reject_response(coroutine: CoroutineType) -> None:
        # 履歴の欠落を通知する abort 用の Task は通常どおり作成する。
        monkeypatch.setattr(asyncio, "create_task", create_task)
        rejected.append(coroutine)
        raise RuntimeError("response task rejected")

    turns = TurnRegistry()
    service = AgentService(fixed_response, turn_registry=turns)
    monkeypatch.setattr(asyncio.get_running_loop(), "call_exception_handler", reports.append)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="応答開始失敗"), context=CONTEXT)
        monkeypatch.setattr(asyncio, "create_task", reject_response)
        stream = service.watch(turn_id)
        assert (await anext(stream)).type == "turn.started"
        assert (await anext(stream)).type == "item.started"
        with pytest.raises(RuntimeError, match="incomplete"):
            await anext(stream)

    (response,) = rejected
    assert inspect.getcoroutinestate(response) == inspect.CORO_CLOSED
    assert turns.get_turn(turn_id).status == TurnStatus.FAILED
    assert len(reports) == 1 and "RuntimeError" in str(reports[0]["message"])


async def test_invalid_response_gives_a_single_failed_terminal_event() -> None:
    async def blank(_request: StartTurnRequest) -> str:
        return "  "

    service = AgentService(responder=blank)
    turn_id = await service.start_turn(StartTurnRequest(prompt="挨拶"), context=CONTEXT)
    async with asyncio.timeout(3):
        events = [event async for event in service.watch(turn_id)]
    terminals = [event for event in events if isinstance(event, TurnCompletedEvent)]
    assert len(terminals) == 1
    assert terminals[0].data.status == TurnStatus.FAILED
    assert terminals[0].data.error is not None
    assert terminals[0].data.error.code == "response_failed"
    assert service.cancel(turn_id) is CancelResult.ALREADY_COMPLETED


async def test_interrupted_producer_does_not_leave_watchers_waiting() -> None:
    entered = asyncio.Event()

    async def blocked(_request: StartTurnRequest) -> str:
        entered.set()
        await asyncio.Event().wait()
        return "unreachable"

    turns = TurnRegistry()
    service = AgentService(responder=blocked, turn_registry=turns)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="中断例"), context=CONTEXT)
        await entered.wait()
        stream = service.watch(turn_id)
        assert (await anext(stream)).seq == 1
        assert (await anext(stream)).seq == 2
        # 内部 Task の停止を模擬する。利用者向けの取消操作とは別の障害。
        task = turns.get_turn(turn_id).task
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
    turns = TurnRegistry()
    service = AgentService(responder=fixed_response, turn_registry=turns)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="記録失敗"), context=CONTEXT)
        with pytest.raises(RuntimeError, match="incomplete"):
            await anext(service.watch(turn_id))

    assert turns.get_turn(turn_id).status == TurnStatus.FAILED
    assert len(reports) == 1
    assert "OSError" in str(reports[0]["message"])
    assert "private-error-detail" not in str(reports)
