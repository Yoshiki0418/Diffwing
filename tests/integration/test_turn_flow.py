"""公開 API から依頼の受付、回答、終了通知と履歴の再読を検証する。"""

import asyncio

from diffwing.application import AgentService, StartTurnRequest, WorkspaceContext
from diffwing.providers.mock.fixed import fixed_response

CONTEXT = WorkspaceContext(owner_uid=1001, workspace_id="/repo")


async def test_fixed_response_and_replay_from_cursor() -> None:
    service = AgentService(responder=fixed_response)
    request = StartTurnRequest(request_id="req_a", prompt="挨拶してください")

    async with asyncio.timeout(5):
        turn_id = await service.start_turn(request, context=CONTEXT)
        events = [event async for event in service.watch(turn_id)]
        remaining = [event async for event in service.watch(turn_id, after_seq=2)]
        exhausted = [event async for event in service.watch(turn_id, after_seq=4)]

    assert [event.seq for event in events] == [1, 2, 3, 4]
    assert all(event.turn_id == turn_id for event in events)
    assert len({event.thread_id for event in events}) == 1
    start, item, answer, end = events
    assert start.type == "turn.started" and start.data.request_id == request.request_id
    assert item.type == "item.started"
    assert answer.type == "item.completed" and answer.data.item_id == item.data.item_id
    assert answer.data.status == "succeeded"
    assert answer.data.text == "こんにちは！"
    assert end.type == "turn.completed" and end.data.status == "succeeded"
    assert remaining == events[2:]
    assert exhausted == []


async def test_continuing_and_starting_threads_keep_turn_histories_separate() -> None:
    service = AgentService(responder=fixed_response)
    async with asyncio.timeout(5):
        first_id = await service.start_turn(
            StartTurnRequest(request_id="req_a", prompt="最初"), context=CONTEXT
        )
        first = [event async for event in service.watch(first_id)]
        thread_id = first[0].thread_id
        # 同じ所有者と作業場所を再び解決した場合も同じ会話を継続できる。
        second_id = await service.start_turn(
            StartTurnRequest(request_id="req_b", prompt="続き", thread_id=thread_id),
            context=WorkspaceContext(owner_uid=1001, workspace_id="/repo"),
        )
        second = [event async for event in service.watch(second_id)]
        third_id = await service.start_turn(
            StartTurnRequest(request_id="req_c", prompt="別の話題"), context=CONTEXT
        )
        third = [event async for event in service.watch(third_id)]
        replay = [event async for event in service.watch(first_id)]

    assert len({first_id, second_id, third_id}) == 3
    assert third[0].thread_id != thread_id
    for events, turn_id, thread, request_id in [
        (first, first_id, thread_id, "req_a"),
        (second, second_id, thread_id, "req_b"),
        (third, third_id, third[0].thread_id, "req_c"),
    ]:
        assert [event.seq for event in events] == [1, 2, 3, 4]
        assert all(event.turn_id == turn_id and event.thread_id == thread for event in events)
        start = events[0]
        assert start.type == "turn.started" and start.data.request_id == request_id
    assert replay == first


async def test_failure_reaches_live_and_late_watchers_without_exception_text() -> None:
    release = asyncio.Event()

    async def fail(_request: StartTurnRequest) -> str:
        await release.wait()
        raise RuntimeError("private-error-detail")

    service = AgentService(responder=fail)
    async with asyncio.timeout(5):
        turn_id = await service.start_turn(
            StartTurnRequest(request_id="req_a", prompt="失敗例"), context=CONTEXT
        )
        stream = service.watch(turn_id)
        # 先頭の 2 件を受け取った時点で失敗を発生させる。
        try:
            start, item = await anext(stream), await anext(stream)
        finally:
            release.set()
        failure, end = [event async for event in stream]
        replay = [event async for event in service.watch(turn_id)]

    assert start.type == "turn.started"
    assert item.type == "item.started"
    assert failure.type == "item.completed" and failure.data.item_id == item.data.item_id
    assert failure.data.status == "failed"
    assert end.type == "turn.completed" and end.data.status == "failed"
    assert replay == [start, item, failure, end]
    assert all("private-error-detail" not in event.model_dump_json() for event in replay)


async def test_interleaved_turns_keep_separate_histories() -> None:
    first_running = asyncio.Event()
    release_first = asyncio.Event()

    async def respond(request: StartTurnRequest) -> str:
        if request.request_id == "req_a":
            first_running.set()
            await release_first.wait()
        return request.prompt

    service = AgentService(responder=respond)
    a = StartTurnRequest(request_id="req_a", prompt="先に開始")
    b = StartTurnRequest(request_id="req_b", prompt="先に終了")
    async with asyncio.timeout(5):
        first_id = await service.start_turn(a, context=CONTEXT)
        try:
            await first_running.wait()
            second_id = await service.start_turn(b, context=CONTEXT)
            second = [event async for event in service.watch(second_id)]
        finally:
            release_first.set()
        first = [event async for event in service.watch(first_id)]

    assert first_id != second_id
    for events, turn_id, request in [(first, first_id, a), (second, second_id, b)]:
        assert [event.seq for event in events] == [1, 2, 3, 4]
        assert all(event.turn_id == turn_id for event in events)
        start, _, answer, _ = events
        assert start.type == "turn.started" and start.data.request_id == request.request_id
        assert answer.type == "item.completed" and answer.data.text == request.prompt
