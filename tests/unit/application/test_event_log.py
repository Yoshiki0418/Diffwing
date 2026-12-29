"""Turn ごとの履歴を、購読開始のタイミングにかかわらず順に取得できることを確認する。"""

import asyncio

import pytest

from diffwing.application.enums import ItemStatus, TurnStatus
from diffwing.application.event_log import EventLog
from diffwing.application.events import (
    ItemCompletedData,
    ItemStartedData,
    TurnCompletedData,
    TurnStartedData,
)

PAYLOADS = (
    TurnStartedData(request_id="r", root_turn_id="t", started_at_ms=1),
    ItemStartedData(item_id="i", started_at_ms=1),
    ItemCompletedData(
        item_id="i", status=ItemStatus.SUCCEEDED, text="ok", completed_at_ms=2, duration_ms=1
    ),
    TurnCompletedData(
        status=TurnStatus.SUCCEEDED,
        reason_code="completed",
        started_at_ms=1,
        completed_at_ms=2,
        duration_ms=1,
    ),
)


async def test_each_append_wakes_all_waiting_readers() -> None:
    log = EventLog(thread_id="h", turn_id="t")
    progress: asyncio.Queue[int] = asyncio.Queue()

    async def read() -> list[int]:
        seen: list[int] = []
        progress.put_nowait(0)
        async for event in log.watch():
            seen.append(event.seq)
            progress.put_nowait(event.seq)
        return seen

    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
        readers = [group.create_task(read()) for _ in range(2)]
        for _ in readers:
            assert await progress.get() == 0
        for seq, data in enumerate(PAYLOADS, start=1):
            event = await log.append(data)
            assert (event.thread_id, event.turn_id, event.seq) == ("h", "t", seq)
            # 次の通知で片方の購読者が偶然起きてしまう前に、両者の受信を確認する。
            for _ in readers:
                assert await progress.get() == seq

    for reader in readers:
        assert reader.result() == [1, 2, 3, 4]


async def test_paused_reader_does_not_block_appends() -> None:
    log = EventLog(thread_id="h", turn_id="t")
    async with asyncio.timeout(2):
        await log.append(PAYLOADS[0])
        reader = log.watch()
        assert (await anext(reader)).seq == 1
        # 読み手が次のイベントを要求するまでの間も、書き手が進めること。
        for data in PAYLOADS[1:]:
            await log.append(data)
        assert [event.seq async for event in reader] == [2, 3, 4]


async def test_closed_log_replays_only_unread_events_and_rejects_writes() -> None:
    log = EventLog(thread_id="h", turn_id="t")
    async with asyncio.timeout(2):
        events = [await log.append(data) for data in PAYLOADS]
        for data in (PAYLOADS[1], PAYLOADS[-1]):
            with pytest.raises(RuntimeError):
                await log.append(data)
        for after_seq in (0, 2, 4):
            replay = [event async for event in log.watch(after_seq=after_seq)]
            assert replay == events[after_seq:]


@pytest.mark.parametrize("after_seq", [-1, 2, True])
async def test_rejects_cursor_outside_current_history(after_seq: int) -> None:
    log = EventLog(thread_id="h", turn_id="t")
    async with asyncio.timeout(2):
        await log.append(PAYLOADS[0])
        with pytest.raises(ValueError):
            await anext(log.watch(after_seq=after_seq))


async def test_invalid_transitions_do_not_consume_a_number() -> None:
    log = EventLog(thread_id="h", turn_id="t")
    start, item, answer, end = PAYLOADS
    assert log.status == TurnStatus.PENDING
    with pytest.raises(ValueError):
        await log.append(item)
    await log.append(start)
    assert log.status == TurnStatus.IN_PROGRESS
    for invalid in (start, answer):
        with pytest.raises(ValueError):
            await log.append(invalid)
    assert (await log.append(item)).seq == 2
    for invalid in (end, item, answer.model_copy(update={"item_id": "other"})):
        with pytest.raises(ValueError):
            await log.append(invalid)
    assert (await log.append(answer)).seq == 3
    assert (await log.append(end)).seq == 4
    assert log.status == TurnStatus.SUCCEEDED
