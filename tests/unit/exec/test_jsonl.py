"""行内の改行をエスケープし、各イベントを直ちに出力する。"""

import json
from io import BytesIO, TextIOWrapper

from diffwing.exec.events import ItemCompletedData, ItemCompletedEvent
from diffwing.exec.jsonl import write_jsonl


def test_utf8_one_line_per_event_flushed_immediately() -> None:
    text = '1 行目\r\n"引用"\n2 行目'
    event = ItemCompletedEvent(
        schema_version="2.0",
        type="item.completed",
        thread_id="h",
        turn_id="t",
        seq=3,
        recorded_at_ms=12,
        data=ItemCompletedData(
            item_id="i",
            item_type="agent_message",
            completed_at_ms=12,
            duration_ms=2,
            status="succeeded",
            phase="final_answer",
            text=text,
            sources=(),
            error=None,
        ),
    )
    buffer = BytesIO()
    with TextIOWrapper(buffer, encoding="utf-8") as stdout:
        write_jsonl(event, stdout)
        # close() や次のイベントを待たずに受け取れる。
        line = buffer.getvalue().decode("utf-8")
        assert line.splitlines(keepends=True) == [line]
        assert line.endswith("\n")
        assert json.loads(line)["data"]["text"] == text
