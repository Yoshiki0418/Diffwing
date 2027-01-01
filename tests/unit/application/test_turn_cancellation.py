"""取消の受付と終了の順序を、応答処理の待ち合わせで固定する。"""

import asyncio

import pytest

from diffwing.application import (
    AgentService,
    CancelResult,
    StartTurnRequest,
    TurnEvent,
    WorkspaceContext,
)
from diffwing.application.enums import ItemStatus, TurnStatus
from diffwing.application.event_log import EventData, EventLog
from diffwing.providers.mock.fixed import fixed_response

CONTEXT = WorkspaceContext(owner_uid=1001, workspace_id="/repo")


async def test_cancel_before_execution_records_only_turn_events() -> None:
    async def unexpected(_request: StartTurnRequest) -> str:
        pytest.fail("実行前に取り消した依頼で応答処理が呼ばれた")

    service = AgentService(unexpected)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="実行前"), context=CONTEXT)
        assert service.cancel(turn_id) is CancelResult.ACCEPTED
        assert service.cancel(turn_id) is CancelResult.ALREADY_CANCELLING
        start, end = [event async for event in service.watch(turn_id)]

    assert start.type == "turn.started" and end.type == "turn.completed"
    assert start.turn_id == end.turn_id == turn_id
    assert (start.seq, end.seq) == (1, 2)
    assert end.data.status == TurnStatus.CANCELLED
    assert end.data.reason_code == "cancelled" and end.data.error is None


@pytest.mark.parametrize("late_answer", [False, True])
async def test_duplicate_cancel_during_cleanup_preserves_one_terminal(late_answer: bool) -> None:
    entered = asyncio.Event()
    cleaning = asyncio.Event()
    release = asyncio.Event()
    cleaned = asyncio.Event()

    async def respond(_request: StartTurnRequest) -> str:
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cleaning.set()
            await release.wait()
            cleaned.set()
            if late_answer:
                # 中断要求を受けても応答を返すプロバイダーを模擬する。
                return "遅れて届いた回答"
            raise
        pytest.fail("取消後に処理を続行した")

    service = AgentService(respond)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="応答待ち"), context=CONTEXT)
        try:
            await entered.wait()
            stream = service.watch(turn_id)
            start, item = await anext(stream), await anext(stream)
            assert service.cancel(turn_id) is CancelResult.ACCEPTED
            await cleaning.wait()
            assert service.cancel(turn_id) is CancelResult.ALREADY_CANCELLING
        finally:
            release.set()
        result, end = [event async for event in stream]
        assert cleaned.is_set()
        assert service.cancel(turn_id) is CancelResult.ALREADY_COMPLETED
        replay = [event async for event in service.watch(turn_id)]
        assert [event async for event in service.watch(turn_id, after_seq=2)] == [result, end]

    assert replay == [start, item, result, end]
    assert [event.seq for event in replay] == [1, 2, 3, 4]
    assert all(event.turn_id == turn_id for event in replay)
    assert start.type == "turn.started" and item.type == "item.started"
    assert result.type == "item.completed" and result.data.item_id == item.data.item_id
    assert result.data.status == ItemStatus.CANCELLED
    assert result.data.text is None and result.data.phase is None
    assert result.data.sources == () and result.data.error is None
    assert end.type == "turn.completed" and end.data.status == TurnStatus.CANCELLED
    assert end.data.reason_code == "cancelled" and end.data.error is None


async def test_cancel_between_final_answer_and_turn_end_preserves_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = AgentService(fixed_response)
    append = EventLog.append
    attempts: list[CancelResult] = []

    async def cancel_after_answer(log: EventLog, data: EventData) -> TurnEvent:
        event = await append(log, data)
        if event.type == "item.completed":
            attempts.append(service.cancel(event.turn_id))
        return event

    monkeypatch.setattr(EventLog, "append", cancel_after_answer)
    async with asyncio.timeout(3):
        turn_id = await service.start_turn(StartTurnRequest(prompt="回答確定後"), context=CONTEXT)
        _, _, answer, end = [event async for event in service.watch(turn_id)]

    assert attempts == [CancelResult.ALREADY_COMPLETED]
    assert answer.type == "item.completed" and answer.data.status == ItemStatus.SUCCEEDED
    assert end.type == "turn.completed" and end.data.status == TurnStatus.SUCCEEDED


async def test_cancel_targets_only_the_specified_turn_in_a_thread() -> None:
    entered = {"先": asyncio.Event(), "後": asyncio.Event()}
    release = asyncio.Event()

    async def respond(request: StartTurnRequest) -> str:
        entered[request.prompt].set()
        await release.wait()
        return request.prompt

    service = AgentService(respond)
    async with asyncio.timeout(3):
        first = await service.start_turn(
            StartTurnRequest(thread_id="a", prompt="先"), context=CONTEXT
        )
        second = await service.start_turn(
            StartTurnRequest(thread_id="a", prompt="後"), context=CONTEXT
        )
        try:
            for ready in entered.values():
                await ready.wait()
            assert service.cancel(first) is CancelResult.ACCEPTED
            *_, end = [event async for event in service.watch(first)]
            assert end.type == "turn.completed" and end.data.status == TurnStatus.CANCELLED
        finally:
            release.set()
        _, _, answer, end = [event async for event in service.watch(second)]
    assert answer.type == "item.completed" and answer.data.text == "後"
    assert end.type == "turn.completed" and end.data.status == TurnStatus.SUCCEEDED
