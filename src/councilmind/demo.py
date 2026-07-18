from __future__ import annotations

from councilmind.domain import (
    AgentConfig,
    AuthorType,
    Conversation,
    CouncilConfig,
    DiscussionMode,
)
from councilmind.model_gateway import DeterministicModelGateway
from councilmind.orchestrator import CouncilOrchestrator
from councilmind.store import InMemoryStore
from councilmind.tools import default_tool_registry


def build_demo() -> tuple[InMemoryStore, CouncilOrchestrator, str]:
    store = InMemoryStore()
    agents = [
        AgentConfig(
            id="agent_strategist",
            name="Strategist",
            role="Creates product and launch strategy",
            instructions="Create clear strategy with constraints and tradeoffs.",
        ),
        AgentConfig(
            id="agent_researcher",
            name="Researcher",
            role="Finds evidence and market facts",
            instructions="Separate evidence from assumptions.",
        ),
        AgentConfig(
            id="agent_critic",
            name="Critic",
            role="Challenges assumptions and identifies risks",
            instructions="Be constructive but skeptical.",
        ),
        AgentConfig(
            id="agent_pm",
            name="Project Manager",
            role="Turns plans into milestones and owners",
            instructions="Create practical execution plans.",
        ),
        AgentConfig(
            id="agent_google",
            name="Google Assistant",
            role="Uses permitted Google Workspace tools",
            instructions="Use Google tools only inside council permissions.",
            tools=("calendar.find_availability", "calendar.create_event"),
        ),
    ]
    for agent in agents:
        store.add_agent(agent)

    council = CouncilConfig(
        id="council_product_launch",
        workspace_id="workspace_demo",
        name="Product Launch Council",
        description="Strategy, research, risk, project planning, and Google support.",
        agent_ids=[agent.id for agent in agents],
        default_mode=DiscussionMode.DEBATE,
        max_rounds=2,
        token_budget=10_000,
    )
    store.add_council(council)

    conversation = store.add_conversation(
        Conversation(
            id="conversation_launch",
            council_id=council.id,
            title="September launch plan",
        )
    )

    orchestrator = CouncilOrchestrator(
        store=store,
        model_gateway=DeterministicModelGateway(),
        tool_registry=default_tool_registry(),
    )
    return store, orchestrator, conversation.id


def main() -> None:
    store, orchestrator, conversation_id = build_demo()

    result = orchestrator.post_user_message(
        conversation_id=conversation_id,
        user_id="user_omar",
        content="We want to launch our application in September. Can you create a plan?",
        mode=DiscussionMode.COLLABORATION,
    )
    print(f"Run status: {result.run.status.value}, spent tokens: {result.run.spent_tokens}")
    print()

    for message in store.list_messages(conversation_id):
        label = message.author_id
        if message.author_type == AuthorType.AGENT:
            label = message.metadata.get("agent_name", message.author_id)
        print(f"[{message.author_type.value}] {label}: {message.content}")

    print()
    calendar_result = orchestrator.post_user_message(
        conversation_id=conversation_id,
        user_id="user_omar",
        content="@Google Assistant, create a meeting on August 13 at 10:00.",
        mode=DiscussionMode.DIRECT,
    )

    print(f"Calendar run status: {calendar_result.run.status.value}")
    for approval in calendar_result.approval_requests:
        print(f"Approval required: {approval.summary}")
        tool_call = orchestrator.approve_tool_call(approval.id, user_id="user_omar")
        print(f"Approved tool result: {tool_call.result}")


if __name__ == "__main__":
    main()

