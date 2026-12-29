"""1 Turn の追記専用履歴。購読者ごとに独立した既読位置を持つ。"""

import asyncio
from collections.abc import AsyncIterator
from time import time_ns
from typing import TypedDict, assert_never

from .enums import TurnStatus
from .events import (
    ItemCompletedData,
    ItemCompletedEvent,
    ItemStartedData,
    ItemStartedEvent,
    TurnCompletedData,
    TurnCompletedEvent,
    TurnEvent,
    TurnStartedData,
    TurnStartedEvent,
)

type EventData = TurnStartedData | ItemStartedData | ItemCompletedData | TurnCompletedData


class _Header(TypedDict):
    thread_id: str
    turn_id: str
    seq: int
    recorded_at_ms: int


class EventLog:
    def __init__(self, *, thread_id: str, turn_id: str) -> None:
        self._thread_id = thread_id
        self._turn_id = turn_id
        self._events: list[TurnEvent] = []
        self._condition = asyncio.Condition()
        self._broken = False

    @property
    def _last(self) -> TurnEvent | None:
        return self._events[-1] if self._events else None

    @property
    def status(self) -> TurnStatus:
        """履歴と別に終了フラグを更新すると、終了通知と状態が食い違い得る。"""
        if self._broken:
            return TurnStatus.FAILED
        last = self._last
        if last is None:
            return TurnStatus.PENDING
        if last.type == "turn.completed":
            return last.data.status
        return TurnStatus.IN_PROGRESS

    async def append(self, data: EventData) -> TurnEvent:
        async with self._condition:
            if self._broken:
                raise RuntimeError("Turn history is incomplete")
            self._check_transition(data)
            event = self._make_event(data)
            self._events.append(event)
            self._condition.notify_all()
            return event

    async def abort(self) -> None:
        """記録処理自体が壊れた場合も、終端を待つ購読者を取り残さない。"""
        async with self._condition:
            if not isinstance(self._last, TurnCompletedEvent):
                self._broken = True
                self._condition.notify_all()

    def _check_transition(self, data: EventData) -> None:
        # 現段階では同じ Turn の Item は順に実行する。
        match self._last, data:
            case TurnCompletedEvent(), _:
                raise RuntimeError("Turn already completed")
            case None, TurnStartedData():
                return
            case (None, _) | (_, TurnStartedData()):
                raise ValueError("A turn must start exactly once")
            case ItemStartedEvent() as start, ItemCompletedData() as end:
                if start.data.item_id != end.item_id:
                    raise ValueError("Item ID does not match the active item")
            case ItemStartedEvent(), _:
                raise ValueError("Complete the active item first")
            case _, ItemCompletedData():
                raise ValueError("No active item")

    def _make_event(self, data: EventData) -> TurnEvent:
        header = _Header(
            thread_id=self._thread_id,
            turn_id=self._turn_id,
            seq=len(self._events) + 1,
            recorded_at_ms=time_ns() // 1_000_000,
        )
        match data:
            case TurnStartedData():
                return TurnStartedEvent(**header, data=data)
            case ItemStartedData():
                return ItemStartedEvent(**header, data=data)
            case ItemCompletedData():
                return ItemCompletedEvent(**header, data=data)
            case TurnCompletedData():
                return TurnCompletedEvent(**header, data=data)
            case _:
                assert_never(data)

    async def watch(self, after_seq: int = 0) -> AsyncIterator[TurnEvent]:
        """既読番号の次から再生し、履歴の末尾に追いついたら新着を待つ。"""
        if type(after_seq) is not int or not 0 <= after_seq <= len(self._events):
            raise ValueError("after_seq is outside this turn's history")

        cursor = after_seq

        def ready() -> bool:
            return (
                cursor < len(self._events)
                or self._broken
                or isinstance(self._last, TurnCompletedEvent)
            )

        while True:
            async with self._condition:
                await self._condition.wait_for(ready)
                if cursor == len(self._events):
                    if self._broken:
                        raise RuntimeError("Turn history is incomplete")
                    return
                # seq は 1 始まりなので、既読番号は次に読むリストの添字と一致する。
                event = self._events[cursor]
                cursor = event.seq
            # 購読者の処理中も別の Task から追記できるよう、ロックを解放してから渡す。
            yield event
