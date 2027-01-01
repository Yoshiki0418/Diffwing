"""端末での確認を挟まず、信頼済みの作業場所で1件だけ実行する。"""

import asyncio
from contextlib import suppress
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from diffwing.application import AgentService, StartTurnRequest
from diffwing.application.enums import TurnStatus
from diffwing.cli.interrupt import on_interrupt
from diffwing.config import load_config
from diffwing.workspace import TrustLevel, WorkspaceResolver

from .input import resolve_input
from .jsonl import write_jsonl
from .mapper import map_event


async def _stream_turn(service: AgentService, request: StartTurnRequest, stdout: TextIO) -> int:
    with on_interrupt() as bind:
        turn_id = await service.start_turn(request)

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
    try:
        config = load_config(Path.home() / ".diffwing" / "config.toml")
        workspace = WorkspaceResolver(config).resolve(Path.cwd())
    except (OSError, ValueError, RuntimeError):
        print("作業場所または ~/.diffwing/config.toml を確認できませんでした。", file=stderr)
        return 2
    if workspace.trust_level is not TrustLevel.TRUSTED:
        if workspace.trust_level is TrustLevel.UNTRUSTED:
            print("この作業場所は信頼しない設定です。", file=stderr)
        else:
            print("作業場所が未登録です。~/.diffwing/config.toml を確認してください。", file=stderr)
        return 2

    try:
        request = resolve_input(prompt, stdin, workspace_id=str(workspace.root))
    except KeyboardInterrupt:
        # パイプからの入力待ちではまだ Turn がなく、JSONL に終端を補わない。
        return 130
    except (OSError, UnicodeError, ValidationError):
        print("空白以外の文字を含む依頼を UTF-8 で指定してください。", file=stderr)
        return 2

    try:
        return asyncio.run(_stream_turn(service, request, stdout))
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, OSError):
            # 終了時の再フラッシュで同じエラーが発生し、終了コードが変わるのを防ぐ。
            with suppress(OSError):
                stdout.close()
        # 記録できなかった終端を補わず、例外に含まれた入力も再表示しない。
        print("実行結果を最後まで出力できませんでした。", file=stderr)
        return 1
