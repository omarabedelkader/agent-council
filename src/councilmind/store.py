from __future__ import annotations

from collections import defaultdict

from councilmind.domain import (
    AgentConfig,
    AgentRun,
    AgentRunStep,
    ApprovalRequest,
    Conversation,
    CouncilConfig,
    Message,
    ToolCall,
)


class InMemoryStore:
    """In-memory repository with append-only transcript ordering."""

    def __init__(self) -> None:
        self.agents: dict[str, AgentConfig] = {}
        self.councils: dict[str, CouncilConfig] = {}
        self.conversations: dict[str, Conversation] = {}
        self.messages: dict[str, Message] = {}
        self.runs: dict[str, AgentRun] = {}
        self.steps: dict[str, AgentRunStep] = {}
        self.tool_calls: dict[str, ToolCall] = {}
        self.approval_requests: dict[str, ApprovalRequest] = {}
        self._message_order: dict[str, list[str]] = defaultdict(list)
        self._run_order: dict[str, list[str]] = defaultdict(list)
        self._step_order: dict[str, list[str]] = defaultdict(list)
        self._tool_call_order: dict[str, list[str]] = defaultdict(list)

    def add_agent(self, agent: AgentConfig) -> AgentConfig:
        self.agents[agent.id] = agent
        return agent

    def get_agent(self, agent_id: str) -> AgentConfig:
        return self.agents[agent_id]

    def add_council(self, council: CouncilConfig) -> CouncilConfig:
        self.councils[council.id] = council
        return council

    def get_council(self, council_id: str) -> CouncilConfig:
        return self.councils[council_id]

    def add_conversation(self, conversation: Conversation) -> Conversation:
        self.conversations[conversation.id] = conversation
        return conversation

    def get_conversation(self, conversation_id: str) -> Conversation:
        return self.conversations[conversation_id]

    def add_message(self, message: Message) -> Message:
        self.messages[message.id] = message
        self._message_order[message.conversation_id].append(message.id)
        return message

    def list_messages(self, conversation_id: str, limit: int | None = None) -> list[Message]:
        message_ids = self._message_order.get(conversation_id, [])
        if limit is not None:
            message_ids = message_ids[-limit:]
        return [self.messages[message_id] for message_id in message_ids]

    def add_run(self, run: AgentRun) -> AgentRun:
        self.runs[run.id] = run
        self._run_order[run.conversation_id].append(run.id)
        return run

    def get_run(self, run_id: str) -> AgentRun:
        return self.runs[run_id]

    def list_runs(self, conversation_id: str) -> list[AgentRun]:
        return [self.runs[run_id] for run_id in self._run_order.get(conversation_id, [])]

    def add_step(self, step: AgentRunStep) -> AgentRunStep:
        self.steps[step.id] = step
        self._step_order[step.run_id].append(step.id)
        return step

    def list_steps(self, run_id: str) -> list[AgentRunStep]:
        return [self.steps[step_id] for step_id in self._step_order.get(run_id, [])]

    def add_tool_call(self, tool_call: ToolCall) -> ToolCall:
        self.tool_calls[tool_call.id] = tool_call
        self._tool_call_order[tool_call.run_id].append(tool_call.id)
        return tool_call

    def get_tool_call(self, tool_call_id: str) -> ToolCall:
        return self.tool_calls[tool_call_id]

    def list_tool_calls(self, run_id: str) -> list[ToolCall]:
        return [
            self.tool_calls[tool_call_id]
            for tool_call_id in self._tool_call_order.get(run_id, [])
        ]

    def add_approval_request(self, request: ApprovalRequest) -> ApprovalRequest:
        self.approval_requests[request.id] = request
        return request

    def get_approval_request(self, request_id: str) -> ApprovalRequest:
        return self.approval_requests[request_id]

    def list_approval_requests(self, conversation_id: str) -> list[ApprovalRequest]:
        return [
            request
            for request in self.approval_requests.values()
            if request.conversation_id == conversation_id
        ]

