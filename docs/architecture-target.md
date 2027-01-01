# Target architecture: an agent harness

Status, 1 January 2027: steps 1 to 3, the first part of step 5 (the industries) and the resuming of briefs (step 4) are
built; the rest is proposed. What runs today is in
[architecture.md](architecture.md).

The reference is *Enterprise Multi-Agent Framework, Harness Architecture* (10 pages, vendor-neutral). It says itself that
its folder tree is "not a requirement to create every folder". So we take its boundaries and its controls, and create a
module when it has code and a test.

**The test of success is the one of the reference:** a new agent is added by a manifest, its tools and its prompts, without
a change to the engine. Another industry is less than that: a label in the manifest of the agent for figures.

## The five planes, today and later

| Plane | Yes, today | Partly | Missing |
| --- | --- | --- | --- |
| Interaction | command line, chat, MCP server | | HTTP API, streaming of an answer, sign-in |
| Control | registry of datasets and rights, settings in one place, manifest and policy of each agent | models by role in `.env`, fixed for a run | approval by a person, versions of prompts |
| Execution | router, parallel specialists, graph (LangGraph), one tool agent, model fallback, a brief from parallel questions, checkpoint and resume of a brief | time limit of 3 minutes | cancel |
| Data | PostgreSQL, Qdrant, MinIO, evidence, tenant isolation | history of a chat | long-term memory, stored reports |
| Assurance | check of every number and article, golden set, traces, audit of tool calls, hidden secrets, budget of tool calls and tokens, refusals on record | injection check on loaded texts, cost after the fact | approval by a person, adversarial tests, metrics, threat model |

Tables that wait for code: `research.approvals`, `research.report_versions`,
`research.verification_results`, `research.memory_items`, `eval.eval_runs`.

## Blocks

`mi.harness` holds what every agent needs. It must not import an agent. An agent is a package in
`mi.agents`: a manifest, its prompts, and the checks of its own field.

```
src/mi/
├── harness/                      reusable mechanism, no field of business
│   ├── domain/                   manifest of an agent; follow-up questions
│   ├── application/              agent.py (contract), policy.py (tools and budget), reply.py, run_record.py, ports.py
│   └── infrastructure/
│       ├── orchestration/        question_graph.py (route, side by side, join, fallback), brief_graph.py, checkpoints.py,
│       │                         step_log.py
│       ├── llm/                  model_chain.py (fallback, rest, wait), policy_guard.py, structured_chat.py
│       ├── postgres/             runs, security events
│       └── time_limit.py, tracing.py
├── agents/
│   ├── intake/                   reads the question: restate, route
│   ├── figures/                  export and import, maritime, e-commerce, food service
│   ├── origin_rules/  official_web/      step 5: one agent for texts, with the web in two tiers
│   ├── evidence/                 checks that agents share
│   └── report/                   plans a brief and sums it up
├── evaluation/                   golden sets, grading, cost, RAGAS; step 7: adversarial sets
├── retrieval/  data_pipeline/  shared/
└── entrypoints/                  cli, mcp_server; step 6: api (HTTP, streaming)

config/
├── agents/*.yaml                 tools, model role and budget of each agent
└── models.yaml                   which model takes over, for each role
```

The first proposal had an engine, a folder of middleware, `budgets.yaml` and `policies.yaml`. Building it showed that one
graph, one policy class and the manifest of the agent hold all of it, so there is one place to read what an agent may do.
Approvals (step 6) become a new port and adapter in the harness.

Imports: `entrypoints` → `agents`, `evaluation` → `harness` → `shared`. `retrieval` and `data_pipeline` do not know any of
them. `import-linter` checks this, as it does today.

A manifest, for example:

```yaml
model_role: agent
tools: [find_codes, find_indicators, query_metric, get_evidence]
max_tool_calls: 80
max_tokens: 20000
labels:
  MARITIME:
    name: Hàng hải
    covers: cảng biển, container (TEU), hàng hóa qua cảng, lượt tàu ...
```

The first reading of a question takes the industries from `labels`. What each agent is for is still written by hand in
`agents/intake`; the last part of step 5 takes it from the manifests too. There is no limit in USD: the models in use are
free, and the limits in tokens put a ceiling on the price of a question (120,000 tokens, at most 0.06 USD with
gpt-6-luna).

## Against the reference

Reviewed on 31 December 2026 against the principles of the reference, in the code and not only by folder name.

| Principle | State | Where, or what is missing |
| --- | --- | --- |
| Separation of concerns, dependency inversion | met | layers and blocks, checked by import-linter in every pull request |
| Open for new agents, closed for change | partly | nothing in `harness` changes; but the prompt that chooses an agent (`agents/intake`) is edited by hand. Step 5 builds it from `answers` in the manifests |
| Declarative agents | partly | tools, model and budget are in YAML; steps and prompts are code |
| Fail-safe defaults, least privilege | met | a tool that is not listed is refused; a dataset that is not approved cannot be read; `mi_app` cannot change data |
| Bounded autonomy | met | tool calls and tokens of each agent, 3 minutes for a question, two drafts at most |
| Explicit state | partly | state of a graph run, a record of every question, checkpoints of a brief; a single question starts again |
| Design for failure | met | another model, rest and wait, one agent does not stop another |
| Observable by design | partly | trace, steps, tools, models, tokens, refusals; no metrics or dashboard (step 7) |
| Driven by evaluation | partly | golden sets and RAGAS by hand; `eval.eval_runs` is empty and nothing compares two runs (step 7) |
| Progressive disclosure | met | an agent sees its part of the question and the passages found for it |

Known debt in the code: five parsers of `data_pipeline` are longer than the rules allow (marked `C901 - to be split`),
and `sources/customs.py` has 509 lines. They work and are tested; they do not touch the agents.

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
| 4. Recovery | checkpoint and resume (built for briefs, in SQLite), cancel | a run stopped halfway continues without paying again for finished steps |
| 5. Three industries | maritime, e-commerce and food service in the agent for figures, with a label for each; one agent for texts with reviewed sites and then the open web; what is out of scope | a question about several industries is answered from each; `route-check` and the golden sets of the industries pass |
| 6. Product | HTTP API with streaming, sign-in, approval of a brief (written since 1 January 2027) before it is published | two users of two tenants cannot see each other's runs; no brief is published without an approval |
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
