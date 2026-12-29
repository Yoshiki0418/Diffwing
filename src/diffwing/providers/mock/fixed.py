"""外部通信や端末出力を行わず、常に同じ回答を返す。"""

from diffwing.application.requests import StartTurnRequest


async def fixed_response(request: StartTurnRequest) -> str:
    return "こんにちは！"
