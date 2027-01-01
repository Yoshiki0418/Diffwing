"""固定応答の待機中に SIGINT を起こす。製品側に試験用の遅延やオプションを持たせない。"""

import asyncio
import signal

from diffwing import application
from diffwing.application import StartTurnRequest, WorkspaceContext
from diffwing.cli.main import main
from diffwing.providers.mock import fixed

original = fixed.fixed_response


class InterruptAtStart(application.AgentService):
    async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
        turn_id = await super().start_turn(request, context=context)
        if request.prompt == "early":
            signal.raise_signal(signal.SIGINT)
        return turn_id


async def interruptible(request: StartTurnRequest) -> str:
    if request.prompt != "wait":
        return await original(request)

    # 親から SIGUSR1 を受けると、確認への返事を待たずに正常終了できる。
    release = asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGUSR1, release.set)
    try:
        signal.raise_signal(signal.SIGINT)
        await release.wait()
        return "処理が完了しました"
    except asyncio.CancelledError:
        # 後処理中の再取消と、遅れて成功を返すプロバイダーを模擬する。
        signal.raise_signal(signal.SIGINT)
        return "遅れた回答"
    finally:
        loop.remove_signal_handler(signal.SIGUSR1)


if __name__ == "__main__":
    application.AgentService = InterruptAtStart
    fixed.fixed_response = interruptible
    main()
