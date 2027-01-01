import pytest
from pydantic import ValidationError

from diffwing.application.requests import ContextItem, StartTurnRequest


def test_request_preserves_code_and_issues_distinct_ids() -> None:
    prompt = "    return 1\n"
    request = StartTurnRequest(prompt=prompt)
    assert request.prompt == prompt
    assert request.request_id != StartTurnRequest(prompt=prompt).request_id
    assert prompt.strip() not in repr(request)
    assert request.context_items == ()


def test_context_retains_order_without_exposing_content_or_allowing_changes() -> None:
    items = [ContextItem(source="stdin", content=text) for text in ("sample-detail", "next")]
    request = StartTurnRequest.model_validate({"prompt": "調査", "context_items": items})
    items.clear()
    assert isinstance(request.context_items, tuple)
    assert [item.content for item in request.context_items] == ["sample-detail", "next"]
    assert "sample-detail" not in repr(request)
    for target, name in [(request, "context_items"), (request.context_items[0], "content")]:
        with pytest.raises(ValidationError):
            setattr(target, name, "変更")


@pytest.mark.parametrize(
    "item",
    [
        {"source": "unknown", "content": "text"},
        {"source": "stdin", "content": ""},
        {"source": "stdin", "content": "text", "trusted": True},
    ],
)
def test_rejects_invalid_context(item: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StartTurnRequest.model_validate({"prompt": "調査", "context_items": [item]})


@pytest.mark.parametrize("prompt", ["", "  \n\t", "　"])
def test_rejects_blank_input(prompt: str) -> None:
    with pytest.raises(ValidationError):
        StartTurnRequest(prompt=prompt)


@pytest.mark.parametrize(
    "invalid",
    [{"schema_version": "2.0"}, {"request_id": ""}, {"allow_shell": True}, {"owner_uid": 1002}],
)
def test_rejects_invalid_request_fields(invalid: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        StartTurnRequest.model_validate({"prompt": "hello", **invalid})
