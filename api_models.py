#!/usr/bin/env python3
"""The shapes of the requests and answers of the chat, memory and notes API."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from foundation_runtime import DEFAULT_CONTEXT_PATH

class ChatAutoRequest(BaseModel):
    project: Optional[str] = None
    message: str = Field(..., min_length=1)
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    context_path: Optional[str] = DEFAULT_CONTEXT_PATH
    ui_language: Optional[str] = None
    debug: bool = False

class ChatAutoResponse(BaseModel):
    reply: str
    answer: Optional[str] = None
    mode: str = "chat"
    needs_approval: bool = False
    action_set_id: Optional[int] = None
    actions: List[Dict[str, Any]] = Field(default_factory=list)
    tool_calls: List[Dict[str, Any]] = Field(default_factory=list)
    memory_writes: Dict[str, Any] = Field(default_factory=dict)
    context_path: Optional[str] = None
    debug: Optional[Dict[str, Any]] = None

    def get(self, key: str, default: Any = None) -> Any:
        """Field access as the chat entry reads the response, the same way a dict does."""
        return getattr(self, key, default)


class MemorySearchRequest(BaseModel):
    project: Optional[str] = None
    query: str = Field(..., min_length=1)
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    context_path: Optional[str] = DEFAULT_CONTEXT_PATH
    k: int = Field(default=6, ge=1, le=50)
    scope: str = Field(default="family")

class MemorySearchResponse(BaseModel):
    project: str
    query: str
    context_path: str
    results: List[Dict[str, Any]]

class WorkingGetRequest(BaseModel):
    project: Optional[str] = None

class WorkingSetRequest(BaseModel):
    project: Optional[str] = None
    task: Optional[str] = None
    state: Optional[str] = None
    constraints: Optional[List[str]] = None
    next_steps: Optional[List[str]] = None

class WorkingResponse(BaseModel):
    project: str
    working_memory: Dict[str, Any]

class NotesSaveRequest(BaseModel):
    project: Optional[str] = None
    text: str = Field(default="")
