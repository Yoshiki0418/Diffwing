"""起動元が確認した会話の所属。依頼の入力項目からは生成しない。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    owner_uid: int
    workspace_id: str
