"""端末から依頼を1行ずつ受け取り、完了した回答を表示する。"""

import asyncio
from contextlib import ExitStack
from typing import TextIO

from pydantic import ValidationError

from diffwing.application import AgentService, StartTurnRequest, WorkspaceContext
from diffwing.application.enums import MessagePhase, TurnStatus
from diffwing.cli.interrupt import on_interrupt
from diffwing.cli.workspace import resolve_workspace_context

from .interrupt import InterruptPrompt
from .trust_prompt import TrustPrompt


async def _run_turn(
    service: AgentService,
    request: StartTurnRequest,
    context: WorkspaceContext,
    stdin: TextIO,
    stdout: TextIO,
) -> tuple[str, str] | None:
    """次の入力に引き継ぐ会話 ID と、回答または中断の通知を返す。"""
    answer = None
    result = None
    with ExitStack() as cleanup:
        bind = cleanup.enter_context(on_interrupt())
        turn_id = await service.start_turn(request, context=context)
        prompt = InterruptPrompt(stdin, stdout, lambda: service.cancel(turn_id))
        cleanup.callback(prompt.close)
        bind(prompt.interrupt)
        # 確認中も購読を続け、Application が先に確定した結果だけを表示する。
        try:
            async for event in service.watch(turn_id):
                if event.type == "item.completed" and event.data.phase == MessagePhase.FINAL_ANSWER:
                    answer = event.data.text
                elif event.type == "turn.completed":
                    if event.data.status == TurnStatus.CANCELLED:
                        result = (event.thread_id, "処理を中断しました。")
                    elif event.data.status == TurnStatus.SUCCEEDED and answer is not None:
                        result = (event.thread_id, answer)
        except RuntimeError:
            # 終端を記録できなかった場合も例外本文を表示しない。
            return None
    return result


def run_interactive(
    *,
    service: AgentService,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """同じ会話で1行ずつ処理する。/new の次の依頼から新しい会話に切り替える。"""
    terminal = stdin.isatty() and stdout.isatty()
    confirm = TrustPrompt(stdin, stdout).confirm if terminal else None
    context = resolve_workspace_context(stderr, confirm=confirm)
    if context is None:
        return 2
    thread_id = None
    if terminal:
        print("Diffwing  固定応答モード  /new で新しい会話  /exit で終了", file=stdout)

    # 同期的に入力を待つのは Turn の合間だけ。実行と購読には同じループを使う。
    with asyncio.Runner() as runner:
        while True:
            if terminal:
                print("> ", end="", file=stdout, flush=True)
            try:
                line = stdin.readline()
            except KeyboardInterrupt:
                # 回答が先に終わっていたら、実行済みの Turn や会話を取り消さない。
                if not terminal:
                    return 130
                print(file=stdout)
                continue
            except UnicodeDecodeError:
                print("標準入力を文字列として読み取れませんでした。", file=stderr)
                return 2
            if line == "":
                if terminal:
                    print(file=stdout)
                return 0
            command = line.strip()
            if not command:
                continue
            if command == "/exit":
                return 0
            if command == "/new":
                thread_id = None
                continue

            # コマンド判定に使った strip 済みの文字列ではコードの字下げが失われる。
            try:
                request = StartTurnRequest(
                    thread_id=thread_id,
                    workspace_id=context.workspace_id,
                    prompt=line.rstrip("\r\n"),
                )
            except ValidationError:
                print("依頼文を読み取れませんでした。", file=stderr)
                return 2
            if resolve_workspace_context(stderr, expected=context) is None:
                return 2
            result = runner.run(_run_turn(service, request, context, stdin, stdout))
            if result is None:
                print("回答を取得できませんでした。", file=stderr)
                return 1
            thread_id, answer = result
            print(answer, file=stdout, flush=True)
