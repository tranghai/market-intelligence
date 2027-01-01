---
name: architecture
description: Where code goes in the mi package and what it may import (blocks, clean architecture, ports and adapters). Use before adding or moving a file, class, dependency, port, use case, data source, gateway tool, command or agent step, when planning a feature, and when lint-imports or tests/test_architecture.py fails.
---

# Architecture

The point of the layers: business rules can be read, tested and explained without a database, a network or a model,
and a technology can be swapped by writing one adapter. A shortcut across layers takes that away for everyone after
you, so CI refuses it.

`docs/architecture.md` has the full tables. Read its "Code" section when you plan a new use case.

## Pick the block

| The code | Block |
| --- | --- |
| runs before anyone asks: fetch, parse, check, load, index | `data_pipeline` |
| reads prepared data for a question | `retrieval` |
| is about one field: its steps, prompts, checks | `agents/<name>` |
| checks a sentence of any agent against its proof | `agents/evidence` |
| would be the same for an agent of any field: order of steps, limits, log, trace, history | `harness` |
| measures how good answers are | `evaluation` |
| is needed by two blocks today | `shared` |
| is a command, a protocol server, settings or wiring | `entrypoints` |

`data_pipeline` and `retrieval` never import each other; they meet in PostgreSQL and Qdrant. When you want such an
import, either the code belongs in `shared`, or the data should be stored by one and read by the other.

## Pick the layer

Ask in this order and stop at the first yes.

1. Would the rule still be true with other software, on paper? -> `domain`. Standard library only, no I/O, no clock
   or random value taken inside: pass them in.
2. Is it the order of steps of one thing the system does for someone? -> `application/<verb_noun>.py`. It gets
   everything from outside through ports.
3. Does it speak to one technology (SQL, Qdrant, HTTP, a file format, a model provider)? ->
   `infrastructure/<technology>`. It translates; it does not decide.
4. Does it read arguments, environment or a protocol message, or put objects together? -> `entrypoints`.

If two answers fit, the function does two things: split it.

## Rules

- **Imports go down only:** `infrastructure -> application -> domain`, in the same block or in `shared`.
- **A port belongs to the use case that needs it.** Put the `Protocol` in the block's `application/ports`, name it after what the
  use case wants (`EvidenceReader`), not after the technology (`PostgresClient`), and give it only the methods that
  are called today.
- **Adapters are chosen in `entrypoints/bootstrap.py` and nowhere else** (it asks `mcp_server/for_agents.py` for the gateway)**.** No use case builds its own adapter.
- **Transactions belong to the use case**, through a unit of work or a port's `commit`. An adapter method commits by
  itself only when its port says so in the docstring.
- **Rows stop at the adapter.** Return a dataclass or plain values, never a cursor, a driver type or a framework object.
- **Framework types stay in `infrastructure` and `entrypoints`.** LangChain, LangGraph, MCP and psycopg names never
  appear in `domain` or `application`.
- **Agents read data only through the gateway**, and only with the tools their file in `config/agents` names. They import
  neither `data_pipeline` nor `retrieval`.
- **The harness imports no agent, and no agent imports another.** If adding an agent seems to need a change in `harness`,
  the contract in `harness/application/agent.py` is missing something: say so before changing it.
- **What stays in the database, stays there:** tenant isolation, `catalog.can_fetch`, licence limits,
  `doc.legal_status`. Ask the database; do not write a second version in Python.

## Recipes

| Adding | Files, in this order |
| --- | --- |
| a rule | function in the block's `domain`, its test in `tests/<block>` |
| a use case | port, use case, test with a fake port, adapter, wiring in `bootstrap.py`, command or tool |
| a data source | class in `data_pipeline/infrastructure/sources`, its name in `CONNECTORS`, `registry/`, a migration |
| a gateway tool | use case in `retrieval/application`, method on `RetrievalTools`, description in `mcp_server/server.py` |
| an industry | data as indicators, a label in `config/agents/figures.yaml`, questions in `evals/golden/routes_w2.yaml` |
| an agent (another kind of data, not another industry) | package in `agents`, `config/agents/<name>.yaml` (tools, model, limits), `AGENTS` in `bootstrap.py`, `ROUTE` and `AGENTS` in `agents/intake` |
| a command | module in `entrypoints/cli` with `add_arguments` and `run`, listed in `COMMANDS` |

Copy the shape of the nearest example: `application/evidence.py` with `infrastructure/postgres/evidence.py`, both in
`retrieval`, is the smallest complete one.

## Before you add

- **A new folder** needs two modules that belong together. One module goes beside its neighbours.
- **A new dependency** needs a reason the standard library or an installed package cannot meet, an exact version in
  `pyproject.toml`, and one adapter that hides it. Name it in the pull request.
- **A new port** needs something outside the process behind it. Code that only calls other code does not need one.

If the right place is still unclear, say so and propose one place with its reason. Do not create `utils`, `helpers`,
`common` or `manager`: those names mean the question was skipped.
