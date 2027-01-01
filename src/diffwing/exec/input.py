"""依頼引数と標準入力を1件の実行依頼にまとめる。"""

from typing import TextIO

from diffwing.application import ContextItem, StartTurnRequest


def resolve_input(prompt: str | None, stdin: TextIO, *, workspace_id: str) -> StartTurnRequest:
    # 端末には入力を求めない。パイプは改行や字下げを含めて EOF までを1件とする。
    piped = "" if stdin.isatty() else stdin.read()
    items: tuple[ContextItem, ...] = ()
    if prompt is None or prompt == "-":
        prompt = piped
    elif piped:
        items = (ContextItem(source="stdin", content=piped),)

    return StartTurnRequest(workspace_id=workspace_id, prompt=prompt, context_items=items)
