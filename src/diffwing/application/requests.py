"""対話・非対話で共有する依頼の入力。"""

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

type NonBlank = Annotated[str, Field(pattern=r"\S")]


class ContextItem(BaseModel):
    """依頼と一緒に渡された参考資料。指示とは区別して出所を保持する。"""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    source: Literal["stdin"]
    content: str = Field(min_length=1, repr=False)


class StartTurnRequest(BaseModel):
    """入力の空白や改行はコードの一部になり得るため、そのまま渡す。"""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    schema_version: Literal["1.0"] = "1.0"
    request_id: NonBlank = Field(default_factory=lambda: f"req_{uuid4().hex}")
    thread_id: NonBlank | None = None
    workspace_id: NonBlank | None = None
    mode: Literal["inspect", "edit"] = "inspect"
    prompt: NonBlank = Field(repr=False)
    context_items: tuple[ContextItem, ...] = ()
