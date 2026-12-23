from pydantic import BaseModel, ConfigDict, Field
from typing import Any, Literal, Optional
from datetime import datetime
from uuid import UUID

StudyMode = Literal["normal", "2marks", "5marks", "10marks", "quiz"]


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    document_id: Optional[UUID] = None  # optional - single-document RAG
    document_ids: Optional[list[UUID]] = Field(None, max_length=5)  # optional - multi-document RAG
    study_mode: StudyMode = "normal"  # optional - BTech exam/study formatting mode

class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    tool_calls: Optional[Any] = None    # JSONB from DB; None when not a tool-call message
    tool_results: Optional[Any] = None  # JSONB from DB; None when not a tool-result message
    created_at: datetime
