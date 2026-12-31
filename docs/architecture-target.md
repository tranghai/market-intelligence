# Target architecture: an agent harness

Status, 31 December 2026: steps 1 to 3 are built, on the branches `enterprise-harness`, `harness-models` and
`harness-policy`; the rest is proposed. What runs today is in
[architecture.md](architecture.md).

The reference is *Enterprise Multi-Agent Framework, Harness Architecture* (10 pages, vendor-neutral). It says itself that
its folder tree is "not a requirement to create every folder". So we take its boundaries and its controls, and create a
module when it has code and a test.

**The test of success is the one of the reference:** a new agent is added by a manifest, its tools and its prompts, without
a change to the engine. The three agents for maritime, e-commerce and food service are that test.

## The five planes, today and later

| Plane | Yes, today | Partly | Missing |
| --- | --- | --- | --- |
| Interaction | command line, chat, MCP server | | HTTP API, streaming of an answer, sign-in |
| Control | registry of datasets and rights, settings in one place, manifest and policy of each agent | models by role in `.env`, fixed for a run | approval by a person, versions of prompts |
| Execution | router, parallel specialists, graph (LangGraph), one tool agent, model fallback | time limit of 3 minutes | checkpoint and resume, cancel, supervisor with a report |
| Data | PostgreSQL, Qdrant, MinIO, evidence, tenant isolation | history of a chat | long-term memory, stored reports |
| Assurance | check of every number and article, golden set, traces, audit of tool calls, hidden secrets, budget of tool calls and tokens, refusals on record | injection check on loaded texts, cost after the fact | approval by a person, adversarial tests, metrics, threat model |

Tables that wait for code: `research.approvals`, `research.research_plans`, `research.report_versions`,
`research.verification_results`, `research.memory_items`, `eval.eval_runs`.

## Blocks

One new block, `mi.harness`, holds what every agent needs. It must not import an agent. An agent is a package in
`mi.agents`: a manifest, its prompts, and the checks of its own field.

```
src/mi/
├── harness/                      reusable mechanism, no business rule
│   ├── domain/                   agent manifest, run state machine, budget, policy decision, events, errors
│   ├── application/
│   │   ├── engine.py             runs one agent: observe, context, propose, authorize, act, record
│   │   ├── middleware/           budget, policy, guardrail, audit, retry: one module each, in a fixed order
│   │   ├── orchestration/        route, run side by side, join; later a supervisor
│   │   ├── models.py             model gateway: fallback order, circuit breaker
│   │   ├── recovery.py           checkpoint, resume, cancel
│   │   └── ports.py              ModelProvider, ToolProvider, StateStore, CheckpointStore, Telemetry, Approvals
│   └── infrastructure/           langgraph, langchain, langsmith, postgres
├── agents/
│   ├── trade/                    today's figures branch of mi.research
│   ├── origin_rules/             today's FTA specialist
│   ├── maritime/  ecommerce/  food_service/
│   └── report/                   later: supervisor and writer of a brief
├── evaluation/                   golden, adversarial and regression sets, grading, RAGAS
├── retrieval/                    unchanged: the only way to data
├── data_pipeline/                unchanged
├── shared/
└── entrypoints/                  cli, mcp_server, and new: api (HTTP, streaming), worker

config/
├── agents/*.yaml                 one manifest for each agent
├── models.yaml                   fallback order for each role
├── budgets.yaml                  tokens, cost, time, steps
└── policies.yaml                 what an agent may call, what needs approval
```

Imports: `entrypoints` → `agents`, `evaluation` → `harness` → `shared`. `retrieval` and `data_pipeline` do not know any of
them. `import-linter` checks this, as it does today.

A manifest, for example:

```yaml
name: ecommerce
answers: doanh số, tăng trưởng, số shop của thương mại điện tử Việt Nam
tools: [find_codes, query_metric, get_evidence]
model_role: worker
budget: {steps: 4, tool_calls: 20, tokens: 15000, seconds: 60}
checks: [numbers_in_evidence, source_named]
```

Today a manifest has `tools`, `model_role`, `max_tool_calls` and `max_tokens`; the name is that of the file. `answers` and
`checks` come with step 5, which reads them. There is no limit in USD: the models in use are free, and the limits in tokens
put a ceiling on the price of a question (120,000 tokens, at most 0.06 USD with gpt-6-luna).

## The rule that does not change

The model proposes, code authorizes and checks. Moving code into the harness may not weaken it: the model writes no SQL,
every number has evidence, and whether a text is in force comes from the register.

## Steps

Each step is one or more pull requests, and `main` works after each. The golden set runs before and after; a step that
lowers the score is not merged.

| Step | Adds | Done when |
| --- | --- | --- |
| 1. Core | `harness`, `agents`, manifests, registry; today's two specialists moved in | the same requests to the model and the same answers as before; agents made up in a test run without a change in the harness |
| 2. Model gateway | fallback order, waiting after 429, circuit breaker | with the first model refused, a question is answered by the next, and the run says which model wrote it |
| 3. Policy and budget | tools allowed for each agent, limit of tool calls and tokens for a question | an agent that asks for another tool is refused and `ops.security_events` has a row; a question over budget stops with what is ready |
| 4. Recovery | checkpoint in PostgreSQL, resume, cancel | a run stopped halfway continues without paying again for finished steps |
| 5. Three industries | agents for maritime, e-commerce, food service | three manifests and their checks, no change in `harness`; golden sets of the industries pass |
| 6. Product | HTTP API with streaming, sign-in, a brief written by a supervisor, approval before it is published | two users of two tenants cannot see each other's runs; no brief is published without an approval |
| 7. Assurance | adversarial set, security and resilience tests, metrics, threat model, decision records | a prompt hidden in a document cannot make an agent call a tool or drop a source |

Step 2 changed an earlier decision: a failing model was reported, never swapped, because a silent switch hides which model
wrote an answer. The fallback therefore is never silent, stays with one provider, and evaluation runs keep one fixed model.

## Left out, and what would bring it in

| From the reference | Not now, because | Brought in by |
| --- | --- | --- |
| Swarm, handoff | lowest predictability; every answer needs one common check | a task that lasts many turns with one specialist |
| A2A protocol | all agents are in one process | an agent built by another team |
| Plugin, tool and skill SDKs | one developer, one repository | outside developers |
| Message queue, publish and subscribe | a question takes seconds | briefs that take many minutes, or many users |
| Sandbox for code | no agent runs code | an agent that needs its own calculations |
| Microservices | the planes are logical boundaries | parts that must scale or deploy apart |
| Episodic and procedural memory | no use for it yet; it can carry old mistakes into new answers | a measured gain on the golden set |
