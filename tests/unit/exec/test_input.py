from io import StringIO

import pytest
from pydantic import ValidationError

from diffwing.application import ContextItem
from diffwing.exec.input import resolve_input


class Terminal(StringIO):
    def isatty(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> str:
        pytest.fail("非対話モードで端末の入力待ちが発生した")


@pytest.mark.parametrize("prompt", [None, "-"])
def test_piped_prompt_is_a_single_request(prompt: str | None) -> None:
    code = "  依頼\n/exit\n    return 1\n"
    request = resolve_input(prompt, StringIO(code), workspace_id="project")
    assert request.prompt == code
    assert request.context_items == ()
    assert request.workspace_id == "project"


@pytest.mark.parametrize("stdin", [StringIO(""), Terminal()])
def test_explicit_prompt_without_context(stdin: StringIO) -> None:
    request = resolve_input("  指示  ", stdin, workspace_id="project")
    assert request.prompt == "  指示  "
    assert request.context_items == ()


def test_piped_data_is_separate_from_the_instruction() -> None:
    log = "  ログ\n</stdin>\n/exit\n"
    request = resolve_input("説明して", StringIO(log), workspace_id="project")
    assert request.prompt == "説明して"
    assert request.context_items == (ContextItem(source="stdin", content=log),)


@pytest.mark.parametrize("prompt", [None, "-"])
def test_terminal_with_no_prompt_does_not_wait(prompt: str | None) -> None:
    with pytest.raises(ValidationError):
        resolve_input(prompt, Terminal(), workspace_id="project")


@pytest.mark.parametrize(("prompt", "data"), [(None, ""), ("-", "　\n"), ("  ", "補足")])
def test_missing_instruction_is_rejected(prompt: str | None, data: str) -> None:
    with pytest.raises(ValidationError):
        resolve_input(prompt, StringIO(data), workspace_id="project")
