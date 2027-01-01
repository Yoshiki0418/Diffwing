"""端末での確認を挟まず、信頼済みの作業場所で1件だけ実行する。"""

import asyncio
from contextlib import suppress
from typing import TextIO

from pydantic import ValidationError

from diffwing.application import AgentService, StartTurnRequest, WorkspaceContext
from diffwing.application.enums import TurnStatus
from diffwing.cli.interrupt import on_interrupt
from diffwing.cli.workspace import resolve_workspace_context

from .input import resolve_input
from .jsonl import write_jsonl
from .mapper import map_event


async def _stream_turn(
    service: AgentService, request: StartTurnRequest, context: WorkspaceContext, stdout: TextIO
) -> int:
    with on_interrupt() as bind:
        turn_id = await service.start_turn(request, context=context)

        def cancel() -> None:
            service.cancel(turn_id)

        bind(cancel)
        async for event in service.watch(turn_id):
            write_jsonl(map_event(event), stdout)
            # 取消要求と正常終了が競合しても、記録された終端だけで決める。
            if event.type == "turn.completed":
                if event.data.status == TurnStatus.CANCELLED:
                    return 130
                return 0 if event.data.status == TurnStatus.SUCCEEDED else 1
    raise RuntimeError("Missing turn.completed")


def run_exec(
    *,
    service: AgentService,
    prompt: str | None,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    context = resolve_workspace_context(stderr)
    if context is None:
        return 2

    try:
        request = resolve_input(prompt, stdin, workspace_id=context.workspace_id)
    except KeyboardInterrupt:
        # パイプからの入力待ちではまだ Turn がなく、JSONL に終端を補わない。
        return 130
    except (OSError, UnicodeError, ValidationError):
        print("空白以外の文字を含む依頼を UTF-8 で指定してください。", file=stderr)
        return 2

    if resolve_workspace_context(stderr, expected=context) is None:
        return 2
    try:
        return asyncio.run(_stream_turn(service, request, context, stdout))
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, OSError):
            # 終了時の再フラッシュで同じエラーが発生し、終了コードが変わるのを防ぐ。
            with suppress(OSError):
                stdout.close()
        # 記録できなかった終端を補わず、例外に含まれた入力も再表示しない。
        print("実行結果を最後まで出力できませんでした。", file=stderr)
        return 1
