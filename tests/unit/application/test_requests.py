import pytest
from pydantic import ValidationError

from diffwing.application.requests import StartTurnRequest


def test_request_preserves_code_and_issues_distinct_ids() -> None:
    prompt = "    return 1\n"
    request = StartTurnRequest(prompt=prompt)
    assert request.prompt == prompt
    assert request.request_id != StartTurnRequest(prompt=prompt).request_id
    assert prompt.strip() not in repr(request)


@pytest.mark.parametrize("prompt", ["", "  \n\t", "　"])
def test_rejects_blank_input(prompt: str) -> None:
    with pytest.raises(ValidationError):
        StartTurnRequest(prompt=prompt)


@pytest.mark.parametrize(
    "invalid", [{"schema_version": "2.0"}, {"request_id": ""}, {"allow_shell": True}]
)
def test_rejects_invalid_request_fields(invalid: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StartTurnRequest.model_validate({"prompt": "hello", **invalid})
