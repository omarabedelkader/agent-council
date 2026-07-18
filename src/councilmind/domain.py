from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:16]}"


class DiscussionMode(str, Enum):
    DIRECT = "direct"
    ASK_EVERYONE = "ask_everyone"
    DEBATE = "debate"
    COLLABORATION = "collaboration"
    CONSENSUS = "consensus"


class AuthorType(str, Enum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"
    TOOL = "tool"


class MessageType(str, Enum):
    TEXT = "text"
    TOOL_RESULT = "tool_result"
    APPROVAL_REQUEST = "approval_request"
    SYSTEM = "system"


class Visibility(str, Enum):
    COUNCIL = "council"
    PRIVATE = "private"
    USER_ONLY = "user_only"


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ToolRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ToolCallStatus(str, Enum):
    PROPOSED = "proposed"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    FAILED = "failed"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class AgentConfig:
    id: str
    name: str
    role: str
    instructions: str
    model: str = "deterministic-local"
    tools: tuple[str, ...] = ()
    permissions: dict[str, Any] = field(default_factory=dict)
    max_tokens_per_turn: int = 1200
    active: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CouncilConfig:
    id: str
    workspace_id: str
    name: str
    description: str
    agent_ids: list[str]
    default_mode: DiscussionMode = DiscussionMode.ASK_EVERYONE
    max_rounds: int = 2
    token_budget: int = 30_000
    max_participants: int = 6
    connected_services: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Conversation:
    id: str
    council_id: str
    title: str
    created_at: datetime = field(default_factory=utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Message:
    id: str
    conversation_id: str
    author_type: AuthorType
    author_id: str
    content: str
    message_type: MessageType = MessageType.TEXT
    visibility: Visibility = Visibility.COUNCIL
    reply_to: str | None = None
    created_at: datetime = field(default_factory=utcnow)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentRun:
    id: str
    conversation_id: str
    mode: DiscussionMode
    status: RunStatus = RunStatus.PENDING
    maximum_rounds: int = 2
    token_budget: int = 30_000
    spent_tokens: int = 0
    created_at: datetime = field(default_factory=utcnow)
    completed_at: datetime | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentRunStep:
    id: str
    run_id: str
    agent_id: str
    round_index: int
    kind: str
    status: RunStatus = RunStatus.PENDING
    input_message_ids: list[str] = field(default_factory=list)
    output_message_id: str | None = None
    token_usage: int = 0
    created_at: datetime = field(default_factory=utcnow)
    completed_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCall:
    id: str
    run_id: str
    conversation_id: str
    agent_id: str
    name: str
    arguments: dict[str, Any]
    risk: ToolRisk
    status: ToolCallStatus = ToolCallStatus.PROPOSED
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=utcnow)
    executed_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ApprovalRequest:
    id: str
    tool_call_id: str
    conversation_id: str
    requested_by_agent_id: str
    summary: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime = field(default_factory=utcnow)
    decided_at: datetime | None = None
    decided_by_user_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

