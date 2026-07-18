# CouncilMind

CouncilMind is a multi-agent collaboration platform where users participate in group discussions with specialized AI agents. The backend owns the council: it decides who speaks, what context each agent receives, when tool calls need approval, and when a discussion must stop.

This repository currently contains a dependency-light backend foundation for the core orchestration model. It is intentionally small enough to run locally without provider credentials while preserving the boundaries needed for real model providers, OAuth connectors, persistent storage, streaming APIs, and a frontend.

## What Is Included

- Event-sourced conversation messages for users, agents, tools, systems, and approvals.
- Council and agent configuration models.
- A council orchestrator with `direct`, `ask_everyone`, `debate`, `collaboration`, and `consensus` modes.
- A model gateway interface with a deterministic local implementation for tests and demos.
- A tool registry with risk levels and human approval gates for sensitive actions.
- In-memory storage for local development and unit tests.
- A runnable demo that simulates a product launch council.

## Run The Demo

```bash
PYTHONPATH=src python3 -m councilmind.demo
```

## Run Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

## Project Layout

```text
src/councilmind/
  domain.py         Core data models and enums.
  store.py          In-memory event and run store.
  model_gateway.py  Provider abstraction and deterministic demo gateway.
  tools.py          Tool registry, risk levels, and execution handlers.
  orchestrator.py   Council scheduler and approval workflow.
  demo.py           Local product-launch council simulation.

docs/
  ARCHITECTURE.md   MVP architecture notes and next build steps.
```

## Next Implementation Layer

The next practical layer is an API service, usually FastAPI or NestJS, around the orchestrator:

- `POST /conversations/{id}/messages` to create a run.
- `GET /conversations/{id}/events` for Server-Sent Events streaming.
- `POST /approval-requests/{id}/approve` and `/reject` for paused tool calls.
- Persistent repositories backed by PostgreSQL.
- Real model gateway adapters and connector-service handlers.

