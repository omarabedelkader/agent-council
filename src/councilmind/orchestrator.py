from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from councilmind.domain import (
    AgentConfig,
    AgentRun,
    AgentRunStep,
    ApprovalRequest,
    ApprovalStatus,
    AuthorType,
    Conversation,
    CouncilConfig,
    DiscussionMode,
    Message,
    MessageType,
    RunStatus,
    ToolCall,
    ToolCallStatus,
    Visibility,
    new_id,
    utcnow,
)
from councilmind.model_gateway import AgentOutput, ContextPackage, ModelGateway
from councilmind.store import InMemoryStore
from councilmind.tools import ToolRegistry


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class RunResult:
    run: AgentRun
    messages: list[Message] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    approval_requests: list[ApprovalRequest] = field(default_factory=list)


class CouncilOrchestrator:
    def __init__(
        self,
        store: InMemoryStore,
        model_gateway: ModelGateway,
        tool_registry: ToolRegistry,
        recent_message_limit: int = 30,
    ) -> None:
        self.store = store
        self.model_gateway = model_gateway
        self.tool_registry = tool_registry
        self.recent_message_limit = recent_message_limit

    def post_user_message(
        self,
        conversation_id: str,
        user_id: str,
        content: str,
        mode: DiscussionMode | None = None,
        target_agent_id: str | None = None,
    ) -> RunResult:
        conversation = self.store.get_conversation(conversation_id)
        council = self.store.get_council(conversation.council_id)
        selected_mode = mode or council.default_mode

        user_message = self.store.add_message(
            Message(
                id=new_id("msg"),
                conversation_id=conversation_id,
                author_type=AuthorType.USER,
                author_id=user_id,
                content=content,
            )
        )
        run = self.store.add_run(
            AgentRun(
                id=new_id("run"),
                conversation_id=conversation_id,
                mode=selected_mode,
                status=RunStatus.RUNNING,
                maximum_rounds=max(1, council.max_rounds),
                token_budget=council.token_budget,
            )
        )
        result = RunResult(run=run, messages=[user_message])

        try:
            participants = self._select_participants(
                council=council,
                mode=selected_mode,
                content=content,
                target_agent_id=target_agent_id,
            )

            if selected_mode == DiscussionMode.DIRECT:
                self._run_direct(run, council, conversation, participants, result)
            elif selected_mode == DiscussionMode.ASK_EVERYONE:
                self._run_ask_everyone(run, council, conversation, participants, result)
            elif selected_mode == DiscussionMode.DEBATE:
                self._run_debate(run, council, conversation, participants, result)
            elif selected_mode == DiscussionMode.COLLABORATION:
                self._run_collaboration(run, council, conversation, participants, result)
            elif selected_mode == DiscussionMode.CONSENSUS:
                self._run_consensus(run, council, conversation, participants, result)
            else:
                raise ValueError(f"Unsupported discussion mode: {selected_mode}")

            if run.status == RunStatus.RUNNING:
                self._complete_run(run)
        except BudgetExceeded as exc:
            run.status = RunStatus.FAILED
            run.error = str(exc)
            run.completed_at = utcnow()

        return result

    def approve_tool_call(
        self,
        approval_request_id: str,
        user_id: str,
    ) -> ToolCall:
        approval = self.store.get_approval_request(approval_request_id)
        if approval.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval request is already {approval.status.value}")

        tool_call = self.store.get_tool_call(approval.tool_call_id)
        approval.status = ApprovalStatus.APPROVED
        approval.decided_at = utcnow()
        approval.decided_by_user_id = user_id
        tool_call.status = ToolCallStatus.APPROVED

        self._execute_tool_call(tool_call)
        self._tool_result_message(tool_call)
        run = self.store.get_run(tool_call.run_id)
        if run.status == RunStatus.WAITING_FOR_APPROVAL:
            self._complete_run(run)

        return tool_call

    def reject_tool_call(
        self,
        approval_request_id: str,
        user_id: str,
        reason: str | None = None,
    ) -> ToolCall:
        approval = self.store.get_approval_request(approval_request_id)
        if approval.status != ApprovalStatus.PENDING:
            raise ValueError(f"Approval request is already {approval.status.value}")

        tool_call = self.store.get_tool_call(approval.tool_call_id)
        approval.status = ApprovalStatus.REJECTED
        approval.decided_at = utcnow()
        approval.decided_by_user_id = user_id
        tool_call.status = ToolCallStatus.REJECTED
        tool_call.error = reason or "Rejected by user"

        self.store.add_message(
            Message(
                id=new_id("msg"),
                conversation_id=tool_call.conversation_id,
                author_type=AuthorType.SYSTEM,
                author_id="approval_system",
                content=f"Approval rejected for {tool_call.name}.",
                message_type=MessageType.SYSTEM,
                metadata={
                    "approval_request_id": approval.id,
                    "tool_call_id": tool_call.id,
                    "reason": reason,
                },
            )
        )

        run = self.store.get_run(tool_call.run_id)
        if run.status == RunStatus.WAITING_FOR_APPROVAL:
            self._complete_run(run)

        return tool_call

    def _run_direct(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
    ) -> None:
        agent = participants[0]
        self._generate_agent_message(
            run=run,
            council=council,
            conversation=conversation,
            agent=agent,
            result=result,
            round_index=0,
            kind="direct_response",
            assignment=f"Answer the user directly as {agent.name}.",
        )

    def _run_ask_everyone(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
    ) -> None:
        baseline = tuple(self.store.list_messages(conversation.id, limit=self.recent_message_limit))
        for agent in participants:
            if run.status == RunStatus.WAITING_FOR_APPROVAL:
                break
            self._generate_agent_message(
                run=run,
                council=council,
                conversation=conversation,
                agent=agent,
                result=result,
                round_index=0,
                kind="independent_response",
                assignment=f"Give your perspective as {agent.name}.",
                visible_messages=baseline,
            )

    def _run_debate(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
    ) -> None:
        baseline = tuple(self.store.list_messages(conversation.id, limit=self.recent_message_limit))
        first_round_messages: list[Message] = []

        for agent in participants:
            if run.status == RunStatus.WAITING_FOR_APPROVAL:
                return
            message = self._generate_agent_message(
                run=run,
                council=council,
                conversation=conversation,
                agent=agent,
                result=result,
                round_index=0,
                kind="debate_position",
                assignment="Give your independent council position before reading peer answers.",
                visible_messages=baseline,
            )
            first_round_messages.append(message)

        for round_index in range(1, run.maximum_rounds):
            peer_positions = self._peer_positions(first_round_messages)
            for agent in participants:
                if run.status == RunStatus.WAITING_FOR_APPROVAL:
                    return
                reply_to = self._first_other_message(first_round_messages, agent.id)
                self._generate_agent_message(
                    run=run,
                    council=council,
                    conversation=conversation,
                    agent=agent,
                    result=result,
                    round_index=round_index,
                    kind="debate_reply",
                    assignment="Respond to the strongest peer argument relevant to your role.",
                    peer_positions=peer_positions,
                    reply_to=reply_to.id if reply_to else None,
                )

        if run.status != RunStatus.WAITING_FOR_APPROVAL:
            self._synthesize(
                run=run,
                council=council,
                conversation=conversation,
                participants=participants,
                result=result,
                mode=DiscussionMode.DEBATE,
            )

    def _run_collaboration(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
    ) -> None:
        baseline = tuple(self.store.list_messages(conversation.id, limit=self.recent_message_limit))
        for agent in participants:
            if run.status == RunStatus.WAITING_FOR_APPROVAL:
                return
            self._generate_agent_message(
                run=run,
                council=council,
                conversation=conversation,
                agent=agent,
                result=result,
                round_index=0,
                kind="collaboration_assignment",
                assignment=self._collaboration_assignment(agent),
                visible_messages=baseline,
            )

        self._synthesize(
            run=run,
            council=council,
            conversation=conversation,
            participants=participants,
            result=result,
            mode=DiscussionMode.COLLABORATION,
        )

    def _run_consensus(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
    ) -> None:
        baseline = tuple(self.store.list_messages(conversation.id, limit=self.recent_message_limit))
        for agent in participants:
            if run.status == RunStatus.WAITING_FOR_APPROVAL:
                return
            self._generate_agent_message(
                run=run,
                council=council,
                conversation=conversation,
                agent=agent,
                result=result,
                round_index=0,
                kind="consensus_vote",
                assignment=(
                    "Provide your recommendation, confidence, unresolved questions, "
                    "and whether you agree or disagree with proceeding."
                ),
                visible_messages=baseline,
            )

        self._synthesize(
            run=run,
            council=council,
            conversation=conversation,
            participants=participants,
            result=result,
            mode=DiscussionMode.CONSENSUS,
        )

    def _generate_agent_message(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        agent: AgentConfig,
        result: RunResult,
        round_index: int,
        kind: str,
        assignment: str,
        visible_messages: tuple[Message, ...] | None = None,
        peer_positions: tuple[dict[str, Any], ...] = (),
        reply_to: str | None = None,
    ) -> Message:
        visible = visible_messages or tuple(
            self.store.list_messages(conversation.id, limit=self.recent_message_limit)
        )
        step = self.store.add_step(
            AgentRunStep(
                id=new_id("step"),
                run_id=run.id,
                agent_id=agent.id,
                round_index=round_index,
                kind=kind,
                status=RunStatus.RUNNING,
                input_message_ids=[message.id for message in visible],
                metadata={"assignment": assignment},
            )
        )
        output = self.model_gateway.generate(
            ContextPackage(
                run=run,
                council=council,
                agent=agent,
                mode=run.mode,
                round_index=round_index,
                assignment=assignment,
                visible_messages=visible,
                peer_positions=peer_positions,
            )
        )
        self._charge_tokens(run, output)

        message = self.store.add_message(
            Message(
                id=new_id("msg"),
                conversation_id=conversation.id,
                author_type=AuthorType.AGENT,
                author_id=agent.id,
                content=output.content,
                reply_to=reply_to,
                metadata={
                    "agent_name": agent.name,
                    "round_index": round_index,
                    "kind": kind,
                    "position": output.position,
                    "token_usage": output.token_usage,
                },
            )
        )
        result.messages.append(message)
        step.status = RunStatus.COMPLETED
        step.output_message_id = message.id
        step.token_usage = output.token_usage
        step.completed_at = utcnow()

        self._handle_tool_calls(run, agent, message, output, result)
        return message

    def _synthesize(
        self,
        run: AgentRun,
        council: CouncilConfig,
        conversation: Conversation,
        participants: list[AgentConfig],
        result: RunResult,
        mode: DiscussionMode,
    ) -> None:
        synthesizer = self._select_synthesizer(participants)
        visible = tuple(self.store.list_messages(conversation.id, limit=self.recent_message_limit))
        peer_positions = self._peer_positions(
            [
                message
                for message in visible
                if message.author_type == AuthorType.AGENT
                and message.author_id in {agent.id for agent in participants}
            ]
        )
        self._generate_agent_message(
            run=run,
            council=council,
            conversation=conversation,
            agent=synthesizer,
            result=result,
            round_index=run.maximum_rounds,
            kind="synthesis",
            assignment=(
                "Synthesize agreements, disagreements, recommendation, confidence, "
                "unresolved user decisions, and next actions."
            ),
            visible_messages=visible,
            peer_positions=peer_positions,
        )

    def _handle_tool_calls(
        self,
        run: AgentRun,
        agent: AgentConfig,
        source_message: Message,
        output: AgentOutput,
        result: RunResult,
    ) -> None:
        for proposed in output.tool_calls:
            spec = self.tool_registry.get(proposed.name)
            tool_call = self.store.add_tool_call(
                ToolCall(
                    id=new_id("tool"),
                    run_id=run.id,
                    conversation_id=source_message.conversation_id,
                    agent_id=agent.id,
                    name=proposed.name,
                    arguments=proposed.arguments,
                    risk=spec.risk,
                    metadata={
                        "rationale": proposed.rationale,
                        "source_message_id": source_message.id,
                    },
                )
            )
            result.tool_calls.append(tool_call)

            if spec.requires_approval:
                tool_call.status = ToolCallStatus.WAITING_FOR_APPROVAL
                approval = self.store.add_approval_request(
                    ApprovalRequest(
                        id=new_id("approval"),
                        tool_call_id=tool_call.id,
                        conversation_id=source_message.conversation_id,
                        requested_by_agent_id=agent.id,
                        summary=self._approval_summary(agent, tool_call),
                    )
                )
                result.approval_requests.append(approval)
                run.status = RunStatus.WAITING_FOR_APPROVAL
                approval_message = self.store.add_message(
                    Message(
                        id=new_id("msg"),
                        conversation_id=source_message.conversation_id,
                        author_type=AuthorType.SYSTEM,
                        author_id="approval_system",
                        content=approval.summary,
                        message_type=MessageType.APPROVAL_REQUEST,
                        reply_to=source_message.id,
                        metadata={
                            "approval_request_id": approval.id,
                            "tool_call_id": tool_call.id,
                            "risk": tool_call.risk.value,
                        },
                    )
                )
                result.messages.append(approval_message)
                continue

            self._execute_tool_call(tool_call)
            tool_message = self._tool_result_message(tool_call)
            result.messages.append(tool_message)

    def _execute_tool_call(self, tool_call: ToolCall) -> None:
        try:
            execution = self.tool_registry.execute(tool_call)
            tool_call.result = execution.output
            tool_call.status = ToolCallStatus.EXECUTED
            tool_call.executed_at = utcnow()
        except Exception as exc:  # pragma: no cover - defensive boundary
            tool_call.status = ToolCallStatus.FAILED
            tool_call.error = str(exc)
            tool_call.executed_at = utcnow()

    def _tool_result_message(self, tool_call: ToolCall) -> Message:
        content = f"{tool_call.name} result: {tool_call.result}"
        return self.store.add_message(
            Message(
                id=new_id("msg"),
                conversation_id=tool_call.conversation_id,
                author_type=AuthorType.TOOL,
                author_id=tool_call.name,
                content=content,
                message_type=MessageType.TOOL_RESULT,
                metadata={
                    "tool_call_id": tool_call.id,
                    "status": tool_call.status.value,
                    "result": tool_call.result,
                },
            )
        )

    def _approval_summary(self, agent: AgentConfig, tool_call: ToolCall) -> str:
        return (
            f"{agent.name} wants to run {tool_call.name} with arguments "
            f"{tool_call.arguments}. Approve, edit, or reject this action."
        )

    def _select_participants(
        self,
        council: CouncilConfig,
        mode: DiscussionMode,
        content: str,
        target_agent_id: str | None,
    ) -> list[AgentConfig]:
        agents = [
            self.store.get_agent(agent_id)
            for agent_id in council.agent_ids
            if self.store.get_agent(agent_id).active
        ]
        if not agents:
            raise ValueError(f"Council {council.id} has no active agents")

        if mode == DiscussionMode.DIRECT:
            targeted = self._targeted_agent(agents, content, target_agent_id)
            return [targeted or agents[0]]

        return agents[: council.max_participants]

    def _targeted_agent(
        self,
        agents: list[AgentConfig],
        content: str,
        target_agent_id: str | None,
    ) -> AgentConfig | None:
        if target_agent_id is not None:
            for agent in agents:
                if agent.id == target_agent_id:
                    return agent

        lower = content.lower()
        for agent in agents:
            mention = f"@{agent.name}".lower().replace(" ", "")
            compact_content = lower.replace(" ", "")
            if mention in compact_content:
                return agent
        return None

    def _select_synthesizer(self, participants: list[AgentConfig]) -> AgentConfig:
        for agent in participants:
            role = f"{agent.name} {agent.role}".lower()
            if "moderator" in role or "project" in role or "manager" in role:
                return agent
        return participants[0]

    def _collaboration_assignment(self, agent: AgentConfig) -> str:
        role = f"{agent.name} {agent.role}".lower()
        if "research" in role:
            return "Identify evidence, market facts, competing options, and assumptions."
        if "critic" in role or "risk" in role:
            return "Identify risks, weak assumptions, blockers, and decision points."
        if "project" in role or "manager" in role:
            return "Convert the council's work into milestones, owners, and deadlines."
        if "google" in role:
            return "Use permitted Google tools only when the user asks for connected data."
        return "Create the strategic framing and recommended path."

    def _peer_positions(self, messages: list[Message] | tuple[Message, ...]) -> tuple[dict[str, Any], ...]:
        positions: list[dict[str, Any]] = []
        for message in messages:
            position = message.metadata.get("position")
            if message.author_type == AuthorType.AGENT and position:
                positions.append(position)
        return tuple(positions)

    def _first_other_message(
        self, messages: list[Message], agent_id: str
    ) -> Message | None:
        for message in messages:
            if message.author_id != agent_id:
                return message
        return None

    def _charge_tokens(self, run: AgentRun, output: AgentOutput) -> None:
        projected = run.spent_tokens + output.token_usage
        if projected > run.token_budget:
            raise BudgetExceeded(
                f"Run {run.id} exceeded token budget "
                f"({projected} requested, {run.token_budget} available)"
            )
        run.spent_tokens = projected

    def _complete_run(self, run: AgentRun) -> None:
        run.status = RunStatus.COMPLETED
        run.completed_at = datetime.now(timezone.utc)
