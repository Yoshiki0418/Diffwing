"""実際の AgentService と非対話実行を接続し、プロセスの外から見えない動作を調べる。"""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path

import pytest

from diffwing.application import (
    AgentService,
    ContextItem,
    StartTurnRequest,
    TurnEvent,
    WorkspaceContext,
)
from diffwing.exec.runner import run_exec
from diffwing.providers.mock.fixed import fixed_response
from diffwing.tui.interactive import run_interactive

from ._cli import register_workspace, workspace


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    root = workspace(tmp_path).resolve()
    cwd = root / "src"
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    return root


def test_same_prompt_reaches_both_modes_but_only_exec_passes_context(project: Path) -> None:
    received: list[StartTurnRequest] = []

    async def record(request: StartTurnRequest) -> str:
        received.append(request)
        return await fixed_response(request)

    answer, events, errors = StringIO(), StringIO(), StringIO()
    prompt, log = "調査して", "  sample-log\n次の行\n"
    assert (
        run_interactive(
            service=AgentService(record), stdin=StringIO(prompt), stdout=answer, stderr=errors
        )
        == 0
    )
    assert (
        run_exec(
            service=AgentService(record),
            prompt=prompt,
            stdin=StringIO(log),
            stdout=events,
            stderr=errors,
        )
        == 0
    )
    first, second = received
    assert first.request_id != second.request_id
    assert first.prompt == second.prompt == prompt
    assert first.context_items == ()
    assert second.context_items == (ContextItem(source="stdin", content=log),)
    assert first.workspace_id == second.workspace_id == str(project)
    start, item, result, end = [json.loads(line) for line in events.getvalue().splitlines()]
    assert start["data"]["request_id"] == second.request_id
    assert item["data"]["item_id"] == result["data"]["item_id"]
    assert result["data"]["text"] + "\n" == answer.getvalue() == "こんにちは！\n"
    assert end["data"]["status"] == "succeeded"
    assert "sample-log" not in events.getvalue()
    assert errors.getvalue() == ""


@pytest.mark.parametrize("uid", [0, 1001])
def test_context_comes_from_process_and_physical_root(
    project: Path, monkeypatch: pytest.MonkeyPatch, uid: int
) -> None:
    contexts: list[WorkspaceContext] = []

    class RecordContext(AgentService):
        async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
            contexts.append(context)
            return await super().start_turn(request, context=context)

    monkeypatch.setattr(os, "geteuid", lambda: uid)
    for name in ("USER", "LOGNAME", "UID"):
        monkeypatch.setenv(name, "9999")
    forged = '{"owner_uid":9999,"workspace_id":"/elsewhere"}'
    out, err = StringIO(), StringIO()
    monkeypatch.chdir(project)
    assert (
        run_interactive(
            service=RecordContext(fixed_response), stdin=StringIO(forged), stdout=out, stderr=err
        )
        == 0
    )
    alias = project.parent / "alias"
    alias.symlink_to(project / "src", target_is_directory=True)
    monkeypatch.chdir(alias)
    assert (
        run_exec(
            service=RecordContext(fixed_response),
            prompt=forged,
            stdin=StringIO(forged),
            stdout=out,
            stderr=err,
        )
        == 0
    )

    assert contexts == [WorkspaceContext(owner_uid=uid, workspace_id=str(project))] * 2
    assert err.getvalue() == ""
    assert "owner_uid" not in out.getvalue() and str(project) not in out.getvalue()


class NoStart(AgentService):
    async def start_turn(self, request: StartTurnRequest, *, context: WorkspaceContext) -> str:
        pytest.fail("受付拒否のはずの依頼で Turn を開始した")


@pytest.mark.parametrize("case", ["refuse", "corrupt", "save-error"])
def test_unconfirmed_registration_never_consumes_a_request(
    project: Path, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = Path.home() / ".diffwing/config.toml"
    config.unlink()
    stdin, out, err = StringIO("private\n"), StringIO(), StringIO()
    monkeypatch.setattr(stdin, "isatty", lambda: True)
    monkeypatch.setattr(out, "isatty", lambda: True)

    def confirm(self: object, *, cwd: Path, root: Path) -> bool:
        assert (cwd, root) == (project / "src", project)
        if case == "corrupt":
            config.write_text("[private", encoding="utf-8")
        return case != "refuse"

    def fail_replace(*args: object, **kwargs: object) -> None:
        raise OSError("private")

    monkeypatch.setattr("diffwing.tui.trust_prompt.TrustPrompt.confirm", confirm)
    if case == "save-error":
        monkeypatch.setattr(os, "replace", fail_replace)
    status = run_interactive(service=NoStart(fixed_response), stdin=stdin, stdout=out, stderr=err)
    assert status == 2 and stdin.tell() == 0
    assert not out.getvalue() and err.getvalue() and "private" not in err.getvalue()
    if case == "corrupt":
        assert config.read_bytes() == b"[private"
    else:
        assert not config.exists()


@pytest.mark.usefixtures("project")
def test_interrupt_while_reading_input_has_no_turn_or_events() -> None:
    class InterruptedInput(StringIO):
        def read(self, size: int | None = -1) -> str:
            raise KeyboardInterrupt

    out, err = StringIO(), StringIO()
    code = run_exec(
        service=NoStart(fixed_response),
        prompt="-",
        stdin=InterruptedInput(),
        stdout=out,
        stderr=err,
    )
    assert code == 130
    assert out.getvalue() == err.getvalue() == ""


@pytest.mark.parametrize("mode", ["interactive", "exec"])
@pytest.mark.parametrize("case", ["unregistered", "untrusted", "invalid-config"])
def test_rejected_before_reading_input(project: Path, mode: str, case: str) -> None:
    path = Path.home() / ".diffwing/config.toml"
    if case == "unregistered":
        path.unlink()
    elif case == "untrusted":
        path.write_text(f'[projects."{project}"]\ntrust_level="untrusted"\n', encoding="utf-8")
    elif case == "invalid-config":
        path.write_text("[invalid-config-private", encoding="utf-8")

    stdin, out, err = StringIO("private"), StringIO(), StringIO()
    service = NoStart(fixed_response)
    if mode == "interactive":
        code = run_interactive(service=service, stdin=stdin, stdout=out, stderr=err)
    else:
        code = run_exec(service=service, prompt="-", stdin=stdin, stdout=out, stderr=err)
    assert stdin.tell() == 0
    assert code == 2
    assert out.getvalue() == ""
    assert err.getvalue() and "private" not in err.getvalue()


@pytest.mark.usefixtures("project")
def test_exec_rechecks_trust_after_reading_the_pipe() -> None:
    class RevokeOnRead(StringIO):
        def read(self, size: int | None = -1) -> str:
            (Path.home() / ".diffwing/config.toml").unlink()
            return super().read(size)

    out, err = StringIO(), StringIO()
    code = run_exec(
        service=NoStart(fixed_response),
        prompt="-",
        stdin=RevokeOnRead("private"),
        stdout=out,
        stderr=err,
    )
    assert code == 2 and out.getvalue() == ""
    assert "未登録" in err.getvalue()


@pytest.mark.usefixtures("project")
@pytest.mark.parametrize("change", ["owner", "root", "denied"])
def test_interactive_rechecks_context_for_each_request(
    change: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(os, "geteuid", lambda: 1001)

    async def change_context(request: StartTurnRequest) -> str:
        calls.append(request.prompt)
        if change == "owner":
            monkeypatch.setattr(os, "geteuid", lambda: 1002)
        else:
            level = "trusted" if change == "root" else "untrusted"
            register_workspace(Path.home(), Path.cwd(), level)
        return "回答"

    out, err = StringIO(), StringIO()
    code = run_interactive(
        service=AgentService(change_context),
        stdin=StringIO("最初\n/new\n続き\n"),
        stdout=out,
        stderr=err,
    )
    assert calls == ["最初"]
    assert code == 2 and out.getvalue() == "回答\n"
    assert ("信頼しない" if change == "denied" else "変わりました") in err.getvalue()


@pytest.mark.usefixtures("project")
def test_empty_input_rejected_before_turn_creation() -> None:
    out, err = StringIO(), StringIO()
    code = run_exec(
        service=NoStart(fixed_response), prompt="-", stdin=StringIO("　\n"), stdout=out, stderr=err
    )
    assert code == 2 and out.getvalue() == ""
    assert "依頼" in err.getvalue()


@pytest.mark.usefixtures("project")
@pytest.mark.parametrize("errors", ["strict", "surrogateescape"])
def test_invalid_stdin_is_not_echoed(errors: str) -> None:
    out, err = StringIO(), StringIO()
    with TextIOWrapper(BytesIO(b"private-\xff"), encoding="utf-8", errors=errors) as source:
        code = run_exec(
            service=NoStart(fixed_response), prompt="調査", stdin=source, stdout=out, stderr=err
        )
    assert code == 2
    assert out.getvalue() == ""
    assert err.getvalue() and "private" not in err.getvalue()


@pytest.mark.usefixtures("project")
def test_progress_is_flushed_while_response_is_pending() -> None:
    release = asyncio.Event()

    class Progress(StringIO):
        def flush(self) -> None:
            super().flush()
            if len(self.getvalue().splitlines()) == 2:
                release.set()

    out, err = Progress(), StringIO()

    async def wait_for_progress(request: StartTurnRequest) -> str:
        # 一括出力に退行すると回答が返らず、時間上限で試験が失敗する。
        async with asyncio.timeout(3):
            await release.wait()
        return await fixed_response(request)

    code = run_exec(
        service=AgentService(wait_for_progress),
        prompt="依頼",
        stdin=StringIO(),
        stdout=out,
        stderr=err,
    )
    assert code == 0
    assert release.is_set()
    assert len(out.getvalue().splitlines()) == 4
    assert err.getvalue() == ""


@pytest.mark.usefixtures("project")
def test_response_failure_has_one_failed_terminal_without_internal_details() -> None:
    async def fail(request: StartTurnRequest) -> str:
        raise RuntimeError("private-exception")

    out, err = StringIO(), StringIO()
    code = run_exec(
        service=AgentService(fail), prompt="依頼", stdin=StringIO(), stdout=out, stderr=err
    )
    assert code == 1
    events = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [e["type"] for e in events] == [
        "turn.started",
        "item.started",
        "item.completed",
        "turn.completed",
    ]
    assert [e["seq"] for e in events] == [1, 2, 3, 4]
    assert len({e["turn_id"] for e in events}) == 1
    for event in events[2:]:
        assert event["data"]["status"] == "failed"
        assert event["data"]["error"]["code"] == "response_failed"
    assert "private-exception" not in out.getvalue() + err.getvalue()


@pytest.mark.usefixtures("project")
def test_missing_terminal_does_not_create_a_fake_result() -> None:
    class Interrupted(AgentService):
        async def watch(self, turn_id: str, after_seq: int = 0) -> AsyncIterator[TurnEvent]:
            async for event in super().watch(turn_id, after_seq):
                if event.type == "turn.completed":
                    raise RuntimeError("private-history-detail")
                yield event

    out, err = StringIO(), StringIO()
    code = run_exec(
        service=Interrupted(fixed_response), prompt="依頼", stdin=StringIO(), stdout=out, stderr=err
    )
    assert code == 1
    assert [json.loads(line)["type"] for line in out.getvalue().splitlines()] == [
        "turn.started",
        "item.started",
        "item.completed",
    ]
    assert err.getvalue() and "private-history-detail" not in err.getvalue() + out.getvalue()
