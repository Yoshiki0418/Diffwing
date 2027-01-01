"""実行 ID から TurnState を引く。会話の順序や実行制御は扱わない。"""

from .turn_state import TurnState


class TurnNotFoundError(LookupError):
    """この管理先に指定された Turn がない。"""


class TurnRegistry:
    def __init__(self) -> None:
        self._turns: dict[str, TurnState] = {}

    def register_turn(self, state: TurnState) -> None:
        if state.turn_id in self._turns:
            raise ValueError("Turn already registered")
        self._turns[state.turn_id] = state

    def get_turn(self, turn_id: str) -> TurnState:
        try:
            return self._turns[turn_id]
        except KeyError:
            raise TurnNotFoundError("Unknown turn ID") from None

    def remove_turn(self, turn_id: str) -> None:
        """実行中のタスクを見失わないよう、終了後にだけ参照を外す。"""
        state = self.get_turn(turn_id)
        if state.task is not None and not state.task.done():
            raise RuntimeError("Cannot remove a running turn")
        del self._turns[turn_id]
