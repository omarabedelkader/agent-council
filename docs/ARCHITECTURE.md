# CouncilMind Architecture

## Design Goal

CouncilMind is not a single chatbot with multiple personalities. It is a controlled group conversation where the user, agents, tools, and approval cards are visible participants in one council room.

The backend must therefore own scheduling, context packaging, permissions, memory, tools, budgets, and stopping rules.

## Current MVP Boundary

This repository implements the core orchestration layer with in-memory persistence:

```text
User message
  -> Conversation event store
  -> Agent run
  -> Council orchestrator
  -> Model gateway
  -> Optional tool calls
  -> Optional approval requests
  -> Transcript messages
```

The in-memory store is deliberately shaped like the eventual database tables:

- `users`
- `workspaces`
- `councils`
- `agents`
- `council_agents`
- `conversations`
- `messages`
- `agent_runs`
- `agent_run_steps`
- `tool_calls`
- `approval_requests`

## Orchestrator Responsibilities

The orchestrator handles:

- Selecting participants from the council.
- Supporting `direct`, `ask_everyone`, `debate`, `collaboration`, and `consensus` modes.
- Creating separate context packages for each agent.
- Running first-round debate opinions independently from peer answers.
- Running bounded follow-up rounds.
- Creating moderator-style synthesis messages.
- Tracking token budgets.
- Converting proposed tool calls into executed tool results or approval requests.

## Context Packaging

Each agent receives a `ContextPackage` instead of the entire raw application state. It contains:

- The council configuration.
- The agent configuration.
- The run mode and round index.
- Recent visible messages.
- Structured peer positions for debate and synthesis steps.
- The concrete assignment for that agent.

This keeps the eventual provider prompts smaller and avoids passing private model reasoning between agents.

## Tool And Approval Model

Tools are registered with:

- A stable name such as `calendar.find_availability`.
- A risk level: `low`, `medium`, or `high`.
- A strict input schema placeholder.
- A handler function.
- An approval requirement.

Low-risk calls can execute immediately. High-risk calls create an `approval_request` and a visible transcript message, then pause the run until the user approves or rejects.

## Production Next Steps

1. Replace `InMemoryStore` with PostgreSQL repositories.
2. Add an API layer with SSE or WebSocket streaming.
3. Add provider-specific model gateway adapters.
4. Add OAuth connection storage with encrypted refresh tokens.
5. Implement connector handlers for Google Calendar, Gmail, and Drive.
6. Add workspace, council, and agent permission checks before tool execution.
7. Add summarization and vector retrieval for long conversation and document memory.
8. Add usage records and cost accounting per run, agent, provider, and tool.

