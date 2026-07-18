from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from councilmind.domain import AgentConfig, AgentRun, CouncilConfig, DiscussionMode, Message


@dataclass(frozen=True)
class ProposedToolCall:
    name: str
    arguments: dict[str, Any]
    rationale: str = ""


@dataclass
class AgentOutput:
    content: str
    position: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[ProposedToolCall] = field(default_factory=list)
    token_usage: int = 0


@dataclass(frozen=True)
class ContextPackage:
    run: AgentRun
    council: CouncilConfig
    agent: AgentConfig
    mode: DiscussionMode
    round_index: int
    assignment: str
    visible_messages: tuple[Message, ...]
    peer_positions: tuple[dict[str, Any], ...] = ()
    tool_results: tuple[dict[str, Any], ...] = ()
    memories: tuple[dict[str, Any], ...] = ()


class ModelGateway(Protocol):
    def generate(self, context: ContextPackage) -> AgentOutput:
        """Generate an agent response for a packaged council context."""


class DeterministicModelGateway:
    """Local deterministic gateway for demos and tests.

    Real providers should implement the same interface while handling streaming,
    retries, usage, cost accounting, and provider-specific errors behind it.
    """

    def generate(self, context: ContextPackage) -> AgentOutput:
        latest_user_text = self._latest_user_text(context.visible_messages)
        role = f"{context.agent.name} {context.agent.role}".lower()

        if context.assignment.lower().startswith("synthesize"):
            content = self._synthesis(context)
            confidence = 0.76
        elif "critic" in role or "risk" in role:
            content = (
                f"{context.agent.name}: The plan needs an explicit risk review. "
                f"For '{latest_user_text}', I would validate assumptions, name the "
                "failure modes, and add a decision point before committing resources."
            )
            confidence = 0.72
        elif "research" in role:
            content = (
                f"{context.agent.name}: Before deciding, I would gather evidence for "
                f"'{latest_user_text}', compare alternatives, and separate known facts "
                "from assumptions."
            )
            confidence = 0.68
        elif "project" in role or "manager" in role:
            content = (
                f"{context.agent.name}: I would convert this into owners, milestones, "
                "deadlines, and approval checkpoints so the council can track progress."
            )
            confidence = 0.74
        elif "google" in role or "assistant" in role:
            content = self._google_agent_content(context, latest_user_text)
            confidence = 0.66
        else:
            content = (
                f"{context.agent.name}: I recommend turning '{latest_user_text}' into "
                "a phased strategy with clear constraints, evidence, risks, and next actions."
            )
            confidence = 0.7

        tool_calls = self._propose_tools(context, latest_user_text)
        token_usage = self._estimate_tokens(content, context)
        return AgentOutput(
            content=content,
            position={
                "agent": context.agent.name,
                "position": content.split(": ", 1)[-1],
                "confidence": confidence,
            },
            tool_calls=tool_calls,
            token_usage=token_usage,
        )

    def _latest_user_text(self, messages: tuple[Message, ...]) -> str:
        for message in reversed(messages):
            if message.author_type.value == "user":
                return message.content
        return "the current council request"

    def _google_agent_content(self, context: ContextPackage, latest_user_text: str) -> str:
        lower = latest_user_text.lower()
        if "calendar" in lower and "available" in lower:
            return (
                f"{context.agent.name}: I can check calendar availability with the "
                "permitted read-only calendar tool."
            )
        if "create" in lower and ("meeting" in lower or "event" in lower):
            return (
                f"{context.agent.name}: I can prepare the calendar event, but creating "
                "or changing calendar data requires explicit user approval."
            )
        return (
            f"{context.agent.name}: I can use connected Google tools only within this "
            "council's permissions and approval rules."
        )

    def _propose_tools(
        self, context: ContextPackage, latest_user_text: str
    ) -> list[ProposedToolCall]:
        lower = latest_user_text.lower()
        calls: list[ProposedToolCall] = []

        if (
            "calendar.find_availability" in context.agent.tools
            and "calendar" in lower
            and ("available" in lower or "availability" in lower)
        ):
            calls.append(
                ProposedToolCall(
                    name="calendar.find_availability",
                    arguments={"window": "next_30_days", "duration_minutes": 60},
                    rationale="The user asked for available calendar times.",
                )
            )

        if (
            "calendar.create_event" in context.agent.tools
            and "create" in lower
            and ("meeting" in lower or "event" in lower)
        ):
            calls.append(
                ProposedToolCall(
                    name="calendar.create_event",
                    arguments={
                        "title": "Technical Readiness Review",
                        "start_time": "2026-08-13T10:00:00",
                        "end_time": "2026-08-13T11:00:00",
                        "attendees": [],
                    },
                    rationale="The user requested a calendar event.",
                )
            )

        return calls

    def _synthesis(self, context: ContextPackage) -> str:
        if not context.peer_positions:
            return (
                f"{context.agent.name}: The council has not produced enough positions "
                "to synthesize yet."
            )

        names = ", ".join(position.get("agent", "Agent") for position in context.peer_positions)
        return (
            f"{context.agent.name}: Synthesis from {names}: the council should proceed "
            "with a phased plan, validate assumptions early, assign owners, and ask the "
            "user to decide unresolved tradeoffs before sensitive actions are taken."
        )

    def _estimate_tokens(self, content: str, context: ContextPackage) -> int:
        visible_words = sum(len(message.content.split()) for message in context.visible_messages)
        peer_words = sum(
            len(str(position.get("position", "")).split())
            for position in context.peer_positions
        )
        return max(40, len(content.split()) + visible_words // 3 + peer_words // 4)
