"""Request/response models for the agent HTTP API."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str = Field(..., description="'user', 'assistant', or 'system'")
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    use_rag: bool = True
    use_tools: bool = True


class Citation(BaseModel):
    source: str
    score: float
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    model: str


class IngestRequest(BaseModel):
    source: str = Field(..., description="Logical name / URI of the document")
    text: str = Field(..., description="Raw document text to chunk and embed")


class IngestResponse(BaseModel):
    source: str
    chunks_indexed: int
