from collections.abc import AsyncIterator
from io import BytesIO, StringIO, TextIOWrapper

import pytest

from diffwing.application import AgentService, StartTurnRequest, TurnEvent, WorkspaceContext
from diffwing.application.agent_service import Responder
from diffwing.providers.mock.fixed import fixed_response
from diffwing.tui.interactive import run_interactive


@pytest.fixture(autouse=True)
def trusted_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    # 端末操作の試験は実際の利用者設定から切り離す。判定は結合試験で確認する。
    context = WorkspaceContext(owner_uid=1001, workspace_id="/repo")
    monkeypatch.setattr(
        "diffwing.tui.interactive.resolve_workspace_context", lambda *a, **kw: context
    )


class Terminal(StringIO):
    def isatty(self) -> bool:
        return True


class RecordingService(AgentService):
    def __init__(self, responder: Responder) -> None:
        super().__init__(responder)
        self.thread_ids: list[str] = []

    async def watch(self, turn_id: str, after_seq: int = 0) -> AsyncIterator[TurnEvent]:
        async for event in super().watch(turn_id, after_seq):
            if event.type == "turn.started":
                self.thread_ids.append(event.thread_id)
            yield event


def test_terminal_prompts_again_after_answer_and_exits_on_eof() -> None:
    stdout, stderr = Terminal(), StringIO()
    status = run_interactive(
        service=AgentService(fixed_response),
        stdin=Terminal("挨拶してください\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    assert stdout.getvalue() == (
        "Diffwing  固定応答モード  /new で新しい会話  /exit で終了\n> こんにちは！\n> \n"
    )
    assert stderr.getvalue() == ""


def test_interrupt_between_turns_does_not_end_the_conversation() -> None:
    class InterruptedInput(Terminal):
        def readline(self, size: int = -1) -> str:
            line = super().readline(size)
            if line == "中断\n":
                raise KeyboardInterrupt
            return line

    service = RecordingService(fixed_response)
    stdout = Terminal()
    status = run_interactive(
        service=service,
        stdin=InterruptedInput("最初\n中断\n次\n/exit\n"),
        stdout=stdout,
        stderr=StringIO(),
    )
    first, second = service.thread_ids
    assert status == 0 and first == second
    assert stdout.getvalue().count("こんにちは！") == 2
    assert "[Y/n]" not in stdout.getvalue()


def test_only_requests_start_turns_and_indentation_is_preserved() -> None:
    prompts: list[str] = []

    async def respond(request: StartTurnRequest) -> str:
        prompts.append(request.prompt)
        return f"回答{len(prompts)}"

    stdout, stderr = StringIO(), StringIO()
    status = run_interactive(
        service=AgentService(respond),
        stdin=Terminal("\n \t\n    return 1  \r\n次の依頼\n /exit \n終了後\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    assert prompts == ["    return 1  ", "次の依頼"]
    assert stdout.getvalue() == "回答1\n回答2\n"
    assert stderr.getvalue() == ""


def test_consecutive_requests_share_a_thread_until_new() -> None:
    service = RecordingService(fixed_response)
    stdout, stderr = StringIO(), StringIO()
    status = run_interactive(
        service=service,
        stdin=StringIO("1件目\n\n2件目\n /new \n/new\n3件目\n/exit\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    first, second, third = service.thread_ids
    assert first == second != third
    assert stdout.getvalue() == "こんにちは！\n" * 3
    assert stderr.getvalue() == ""


def test_interrupt_keeps_the_thread_and_does_not_consume_piped_requests() -> None:
    prompts: list[str] = []

    class CancelFirstTurn(RecordingService):
        async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
            turn_id = await super().start_turn(request, context=context)
            if not self.thread_ids:
                self.cancel(turn_id)
            return turn_id

    async def respond(request: StartTurnRequest) -> str:
        prompts.append(request.prompt)
        return "回答"

    service = CancelFirstTurn(respond)
    stdout, stderr = StringIO(), StringIO()
    status = run_interactive(
        service=service,
        stdin=StringIO("取り消す依頼\n次の依頼\n/exit\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    first, second = service.thread_ids
    assert first == second
    assert prompts == ["次の依頼"]
    assert stdout.getvalue() == "処理を中断しました。\n回答\n"
    assert stderr.getvalue() == ""


@pytest.mark.parametrize("errors", ["strict", "surrogateescape"])
def test_invalid_input_is_rejected_before_start(errors: str) -> None:
    class NoStart(AgentService):
        async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
            pytest.fail("不正な入力で実行を開始した")

    stdout, stderr = StringIO(), StringIO()
    with TextIOWrapper(BytesIO(b"private-\xff\n"), encoding="utf-8", errors=errors) as stdin:
        status = run_interactive(
            service=NoStart(fixed_response),
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
        )

    assert status == 2
    assert stdout.getvalue() == ""
    assert "読み取れませんでした" in stderr.getvalue()
    assert "private" not in stderr.getvalue()


def test_failed_turn_reports_one_error_without_details() -> None:
    async def fail(request: StartTurnRequest) -> str:
        raise RuntimeError("private-error-detail")

    stdout, stderr = StringIO(), StringIO()
    status = run_interactive(
        service=AgentService(fail),
        stdin=StringIO("依頼\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 1
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == "回答を取得できませんでした。\n"


def test_answer_is_not_printed_if_turn_completion_is_lost() -> None:
    class BrokenStream(AgentService):
        async def watch(self, turn_id: str, after_seq: int = 0) -> AsyncIterator[TurnEvent]:
            async for event in super().watch(turn_id, after_seq):
                if event.type == "turn.completed":
                    raise RuntimeError("Turn history is incomplete")
                yield event

    stdout, stderr = StringIO(), StringIO()
    status = run_interactive(
        service=BrokenStream(fixed_response),
        stdin=StringIO("依頼\n"),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 1
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == "回答を取得できませんでした。\n"
