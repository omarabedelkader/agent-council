from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from councilmind.domain import ToolCall, ToolRisk


ToolHandler = Callable[[ToolCall], dict[str, Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: ToolRisk
    input_schema: dict[str, Any] = field(default_factory=dict)
    requires_approval: bool = False


@dataclass(frozen=True)
class ToolExecutionResult:
    tool_call_id: str
    output: dict[str, Any]


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._handlers: dict[str, ToolHandler] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler | None = None) -> None:
        self._specs[spec.name] = spec
        if handler is not None:
            self._handlers[spec.name] = handler

    def get(self, name: str) -> ToolSpec:
        if name not in self._specs:
            raise KeyError(f"Unknown tool: {name}")
        return self._specs[name]

    def execute(self, tool_call: ToolCall) -> ToolExecutionResult:
        handler = self._handlers.get(tool_call.name)
        if handler is None:
            output = {
                "status": "simulated",
                "tool": tool_call.name,
                "arguments": tool_call.arguments,
            }
        else:
            output = handler(tool_call)
        return ToolExecutionResult(tool_call_id=tool_call.id, output=output)


def default_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        ToolSpec(
            name="calendar.find_availability",
            description="Find available calendar slots for the connected user.",
            risk=ToolRisk.LOW,
            input_schema={
                "type": "object",
                "properties": {
                    "window": {"type": "string"},
                    "duration_minutes": {"type": "integer"},
                },
                "required": ["window", "duration_minutes"],
            },
            requires_approval=False,
        ),
        handler=lambda call: {
            "available_slots": [
                "2026-08-10T10:00:00",
                "2026-08-13T10:00:00",
            ],
            "duration_minutes": call.arguments.get("duration_minutes"),
        },
    )

    registry.register(
        ToolSpec(
            name="calendar.create_event",
            description="Create a calendar event for the connected user.",
            risk=ToolRisk.HIGH,
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_time": {"type": "string", "format": "date-time"},
                    "end_time": {"type": "string", "format": "date-time"},
                    "attendees": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "start_time", "end_time"],
            },
            requires_approval=True,
        ),
        handler=lambda call: {
            "event_id": "evt_simulated_123",
            "status": "created",
            "event": call.arguments,
        },
    )

    return registry

