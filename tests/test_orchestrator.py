from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from councilmind.domain import (  # noqa: E402
    AgentConfig,
    AuthorType,
    Conversation,
    CouncilConfig,
    DiscussionMode,
    MessageType,
    RunStatus,
    ToolCallStatus,
)
from councilmind.model_gateway import DeterministicModelGateway  # noqa: E402
from councilmind.orchestrator import CouncilOrchestrator  # noqa: E402
from councilmind.store import InMemoryStore  # noqa: E402
from councilmind.tools import default_tool_registry  # noqa: E402


class OrchestratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = InMemoryStore()
        self.agents = [
            AgentConfig(
                id="strategist",
                name="Strategist",
                role="Creates product strategy",
                instructions="Create strategic recommendations.",
            ),
            AgentConfig(
                id="researcher",
                name="Researcher",
                role="Finds evidence",
                instructions="Gather facts.",
            ),
            AgentConfig(
                id="critic",
                name="Critic",
                role="Identifies risks",
                instructions="Challenge weak assumptions.",
            ),
            AgentConfig(
                id="google",
                name="Google Assistant",
                role="Uses Google tools",
                instructions="Use permitted tools with approvals.",
                tools=("calendar.find_availability", "calendar.create_event"),
            ),
        ]
        for agent in self.agents:
            self.store.add_agent(agent)

        self.council = self.store.add_council(
            CouncilConfig(
                id="council",
                workspace_id="workspace",
                name="Product Launch Council",
                description="Demo council",
                agent_ids=[agent.id for agent in self.agents],
                default_mode=DiscussionMode.ASK_EVERYONE,
                max_rounds=2,
                token_budget=10_000,
            )
        )
        self.conversation = self.store.add_conversation(
            Conversation(id="conversation", council_id=self.council.id, title="Demo")
        )
        self.orchestrator = CouncilOrchestrator(
            store=self.store,
            model_gateway=DeterministicModelGateway(),
            tool_registry=default_tool_registry(),
        )

    def test_direct_mention_selects_one_agent(self) -> None:
        result = self.orchestrator.post_user_message(
            conversation_id=self.conversation.id,
            user_id="user",
            content="@Researcher, identify competitors.",
            mode=DiscussionMode.DIRECT,
        )

        agent_messages = [
            message for message in result.messages if message.author_type == AuthorType.AGENT
        ]
        self.assertEqual(RunStatus.COMPLETED, result.run.status)
        self.assertEqual(1, len(agent_messages))
        self.assertEqual("researcher", agent_messages[0].author_id)

    def test_ask_everyone_adds_one_response_per_agent(self) -> None:
        result = self.orchestrator.post_user_message(
            conversation_id=self.conversation.id,
            user_id="user",
            content="What do you think about launching in September?",
            mode=DiscussionMode.ASK_EVERYONE,
        )

        agent_messages = [
            message for message in result.messages if message.author_type == AuthorType.AGENT
        ]
        self.assertEqual(RunStatus.COMPLETED, result.run.status)
        self.assertEqual(len(self.agents), len(agent_messages))

    def test_debate_creates_replies_and_synthesis(self) -> None:
        result = self.orchestrator.post_user_message(
            conversation_id=self.conversation.id,
            user_id="user",
            content="Analyze this project idea and say whether we should build it.",
            mode=DiscussionMode.DEBATE,
        )

        agent_messages = [
            message for message in result.messages if message.author_type == AuthorType.AGENT
        ]
        reply_messages = [message for message in agent_messages if message.reply_to is not None]
        synthesis_messages = [
            message
            for message in agent_messages
            if message.metadata.get("kind") == "synthesis"
        ]

        self.assertEqual(RunStatus.COMPLETED, result.run.status)
        self.assertGreaterEqual(len(reply_messages), len(self.agents))
        self.assertEqual(1, len(synthesis_messages))
        self.assertIn("Synthesis", synthesis_messages[0].content)

    def test_low_risk_tool_executes_without_approval(self) -> None:
        result = self.orchestrator.post_user_message(
            conversation_id=self.conversation.id,
            user_id="user",
            content="@Google Assistant, check my calendar availability.",
            mode=DiscussionMode.DIRECT,
        )

        self.assertEqual(RunStatus.COMPLETED, result.run.status)
        self.assertEqual(1, len(result.tool_calls))
        self.assertEqual(ToolCallStatus.EXECUTED, result.tool_calls[0].status)
        self.assertEqual([], result.approval_requests)
        tool_result_messages = [
            message
            for message in self.store.list_messages(self.conversation.id)
            if message.message_type == MessageType.TOOL_RESULT
        ]
        self.assertEqual(1, len(tool_result_messages))

    def test_high_risk_tool_waits_for_approval(self) -> None:
        result = self.orchestrator.post_user_message(
            conversation_id=self.conversation.id,
            user_id="user",
            content="@Google Assistant, create a meeting on August 13 at 10:00.",
            mode=DiscussionMode.DIRECT,
        )

        self.assertEqual(RunStatus.WAITING_FOR_APPROVAL, result.run.status)
        self.assertEqual(1, len(result.tool_calls))
        self.assertEqual(ToolCallStatus.WAITING_FOR_APPROVAL, result.tool_calls[0].status)
        self.assertEqual(1, len(result.approval_requests))
        approval_messages = [
            message
            for message in result.messages
            if message.message_type == MessageType.APPROVAL_REQUEST
        ]
        self.assertEqual(1, len(approval_messages))

        tool_call = self.orchestrator.approve_tool_call(
            result.approval_requests[0].id,
            user_id="user",
        )
        self.assertEqual(ToolCallStatus.EXECUTED, tool_call.status)
        self.assertEqual(RunStatus.COMPLETED, result.run.status)
        self.assertEqual("created", tool_call.result["status"])


if __name__ == "__main__":
    unittest.main()
