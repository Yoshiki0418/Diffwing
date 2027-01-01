"""非対話実行の進捗を 1 行ずつ呼び出し元に渡す。"""

from typing import TextIO

from .events import PublicEvent


def write_jsonl(event: PublicEvent, stdout: TextIO) -> None:
    stdout.write(event.model_dump_json() + "\n")
    stdout.flush()
