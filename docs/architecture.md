# Architecture

## Data layers

Eight layers, with a control plane beside them.

| Layer | What it holds | Store |
| --- | --- | --- |
| 1. Sources | NSO, World Bank, UN Comtrade, customs, PCI, company websites (excerpt only), third-party reports (cite only), APIs, files | |
| 2. Ingestion | Connectors, scheduler, change detection; every fetch checks `catalog.can_fetch` and records a job run | PostgreSQL (`ops`) |
| 3. Bronze | Unchanged raw files: `raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/` | S3-compatible storage |
| 4. Processing and quality | Parsing, OCR, validation, normalisation, dedupe, entity resolution, vintages, province and VSIC crosswalks; failed rows go to quarantine | |
| Silver structured | Canonical entities, indicators, observations with release and unit | PostgreSQL |
| Silver documents | Documents, versions, chunks; chunk and embed (BGE-M3), synced to Qdrant through an outbox table | Object storage, PostgreSQL, Qdrant |
| 5. Gold | Catalog, metrics, entity relationships, aggregates, features | PostgreSQL; Parquet and DuckDB for bulk analysis |
| 6A, 6B | SQL and time series; hybrid dense and sparse search, optional rerank | PostgreSQL; Qdrant |
| 7. Research gateway | MCP server: query_metric, search_documents, get_evidence, list_datasets; tenant and rights checks, tool budget, tracing | |
| 8. Consumers | Research agents, research chat, report generator; write back runs, claims, costs and traces | PostgreSQL, object storage |

Control plane (across all layers): source registry and dataset rights, job runs,
lineage, data quality and freshness, Evidence Registry, tracing (LangSmith, later
LangFuse), golden set evaluation, roles and row-level security.

## Tool choices

- PostgreSQL 16: the core store, with row-level security by tenant.
- S3-compatible storage: raw and processed files; code against the S3 API so the
  server can change.
- Qdrant: hybrid retrieval with tenant and rights payload filters.
- DuckDB: a tool for bulk CSV and Parquet work, not an app store.
- Parquet: file format for bulk parsed data and frozen eval snapshots.
- GraphRAG: not in weeks 1 to 3; entity relationships live in PostgreSQL. A bounded
  trial in week 4 is kept only if it beats hybrid retrieval on the golden set.

## Data coverage after migration 0005

| Need | Where |
|---|---|
| Compare VND and USD figures | `ref.fx_rates`, `ref.fx_convert()` (returns NULL when no rate covers the date) |
| One meaning and formula per metric | `ref.metric_definitions` (versioned, one approved version per code) |
| Market size and share estimates | value in `obs.indicator_observations` with `is_estimate`; inputs in `obs.derivation_inputs`; method, range and assumptions in `obs.estimate_methods` |
| Competitor agent, entity graph | `entity.company_relationships` (agents may only propose), `entity.competitor_sets` |
| Customer agent | `obs.review_aggregates`; short scrubbed quotes in `doc.review_excerpts` |
| Personal data record (Law 91/2025, Decree 356/2025) | `catalog.personal_data_register`, gaps in `catalog.v_personal_data_gaps` |
| Golden set and RAGAS scores | schema `eval`: `golden_questions`, `eval_runs`, `eval_results`, `v_eval_summary` |
| Provinces 2008 to 2025 and from 2025, crosswalk | `db/reference/*.csv` loaded by `db/seeds/load_reference_csv.sql` |

Still open: sources for weeks 2 to 4 in the registry, HS and VSIC 2025 full lists, connectors and parsers, backup and restore, retention periods (proposal only).

## Main tables

```mermaid
erDiagram
  data_sources ||--o{ source_datasets : publishes
  source_datasets ||--o{ ingestion_jobs : scheduled_as
  ingestion_jobs ||--o{ ingestion_runs : runs
  source_datasets ||--o{ raw_assets : lands
  ingestion_runs ||--o{ raw_assets : first_fetched
  source_datasets ||--o{ dataset_releases : releases
  dataset_releases ||--o{ indicator_observations : contains
  indicators ||--o{ indicator_observations : measures
  geographies ||--o{ indicator_observations : located
  raw_assets ||--o{ indicator_observations : provenance
  raw_assets ||--o{ document_versions : parsed_into
  documents ||--o{ document_versions : has
  document_versions ||--o{ document_chunks : split_into
  companies ||--o{ company_financials : reports
  companies ||--o{ company_events : has
  raw_assets ||--o{ evidence_items : backs
  evidence_items }o--o{ claims : claim_evidence
  research_runs ||--o{ research_plans : plans
  research_runs ||--o{ research_tasks : executes
  research_tasks ||--o{ agent_steps : steps
  agent_steps ||--o{ tool_calls : calls
  research_runs ||--o{ claims : asserts
  research_runs ||--o{ report_versions : produces
  research_runs ||--o{ research_run_data_pins : pins
  research_runs ||--o{ llm_usage : costs
```

## Code

One package, `mi`, split first by what a part is for, then by layer.

### Blocks

| Block | What it is for | When it runs | May use |
| --- | --- | --- | --- |
| `mi.data_pipeline` | prepares the data: fetch, keep the original, parse, check, load, index | by hand or each month, before any question | `shared` |
| `mi.retrieval` | reads the prepared data: the tools of the gateway, and the golden check of what they return | while someone asks | `shared` |
| `mi.harness` | runs the agents, whichever they are: order of the steps, time limit, allowed tools, log, trace, history of the chat | while someone asks | `shared` |
| `mi.agents` | one package for each agent, with its steps, prompts and checks; `evidence` holds the checks they share | while someone asks | `harness`, `shared`; data only through the gateway |
| `mi.evaluation` | how good the answers are: golden questions, grades, cost, RAGAS | by hand | `harness`, `shared` |
| `mi.shared` | what both must agree on: document and legal rules, the embedding model, the vector index, chat models | | nothing |
| `mi.entrypoints` | the commands (`python -m mi ...`), the MCP server, `settings.py` (the only reader of `.env`), `bootstrap.py` (the only place that opens connections and picks adapters) | | all blocks |

`data_pipeline`, `retrieval`, `agents` and `evaluation` do not import each other, and `harness` imports none of them.
Loading and reading meet in PostgreSQL and Qdrant, reading and answering at the gateway:

```mermaid
flowchart LR
  sources[Sources] --> pipeline[data_pipeline]
  pipeline --> stores[(PostgreSQL, Qdrant)]
  stores --> retrieval[retrieval]
  retrieval --> gateway[Gateway, MCP]
  gateway --> agents[agents]
  harness[harness] -->|runs| agents
```

### Layers in a block

A layer uses only the ones below it, in its own block and in `shared`. `python scripts/check.py` and CI check this and
the table above.

| Layer | Holds |
| --- | --- |
| `infrastructure` | one package per technology: `postgres` (all SQL), `qdrant`, `storage` (MinIO, folders), `http`, `embedding`, `parsing`, `sources` (one module per data source), `llm` |
| `application` | the use cases, and in `ports` the protocols they need from outside |
| `domain` | business rules and data types; standard library only, no I/O |

### Use cases

| Module | What it does | Ports it needs |
| --- | --- | --- |
| `data_pipeline.application.run_dataset` | one dataset end to end: fetch, keep the original, parse, load, check, commit or undo | `IngestUnitOfWork`, `ObjectStore`, `SourceConnector`, `HttpClient` |
| `data_pipeline.application.quality_checks` | the rules of `catalog.dq_rules`, one function each | `QualityFigures` |
| `data_pipeline.application.sync_customs_tables` | which Customs tables are missing, download, load, drop what the official table no longer has | `TableFolder`, `HttpClient` |
| `data_pipeline.application.load_documents` | versions, chunks, evidence and index jobs | `DocumentStore` |
| `data_pipeline.application.index_documents` | carry out the index jobs | `IndexQueue`, `VectorIndex`, `Embedder` |
| `data_pipeline.application.legal_register` | the register of legal texts | `LegalRegister` |
| `retrieval.application.tools` | the tools agents read with | `NameReader`, `MetricReader`, `PassageReader`, `EvidenceReader`, `VectorIndex`, `Embedder` |
| `retrieval.application.golden_check` | expected answers against what an agent can read | the gateway's tools |
| `retrieval.application.compare_searches` | what one way of searching finds of the texts and articles an answer rests on | the gateway's tools |
| `agents.figures.application.compare_trade` | one commodity or market in a period, alone or against another year, its share, and the part of foreign-invested companies, in checked statements; `trade_balance` sets exports against imports when the question names both | `GatewayTools` |
| `agents.figures.application.rank_trade` | the largest markets or groups of goods, those that grew most or fell, as a checked list | `GatewayTools` |
| `agents.figures.application.figures_agent` | the steps of the agent for figures; `answer_from_figures` has what they do: from a question to figures, and the check of what a model wrote about them | `GatewayTools`, `FiguresModel` |
| `agents.figures.application.sector_figures` | published figures of the other industries, one line for each source and period | `GatewayTools` |
| `agents.origin_rules.application.answer_from_documents` | from a question to statements found in the legal texts, with their status | `GatewayTools`, `DocumentSpecialist` |
| `agents.report.application.brief_editor` | the outline of a brief from what the loaded data covers, and a summary of which only proven sentences are kept | `GatewayTools`, `BriefModel` |
| `evaluation.application.check_agent` | the golden questions put to the assistant, each answer graded and kept | `Assistant`, a judge model |
| `evaluation.application.check_routes` | the first reading of a question against the agents and industries expected | a reader of questions |
| `evaluation.application.compare_research` | the time of the questions of a brief side by side and one by one | writes a brief |
| `harness.application.run_record` | what a question leaves behind: steps, tool calls, sentences with evidence, tokens | `RunStore` |
| `agents.official_web.application.answer_from_web` | for a part without an answer: statements found on reviewed official sites, shown apart | `GatewayTools`, `WebWriter` |
| `retrieval.application.web` | one web search, as the catalog allows it; the address and fingerprint of each page become evidence | `WebSearcher`, `WebEvidence` |

### A question, step by step

`harness.infrastructure.orchestration.question_graph` runs the steps with LangGraph. It knows no agent: `bootstrap.py`
gives it `figures` (foreign trade and the other industries), `origin_rules` (texts) and, as the way out, `official_web`. A model does the steps with a
rounded box; code does the others. A question that needs both agents runs them side by side.

```mermaid
flowchart LR
  understand([understand]) -->|follow-up| route([route])
  route -->|figures| plan([plan]) --> read[read] --> write([write]) --> check[check] --> join[join]
  route -->|texts| documents
  subgraph documents [documents: origin_rules]
    first[first search] --> more([search again?]) --> say([write]) --> compare[compare with the passages]
  end
  documents --> join
  route -->|out of scope| join
  join -->|a part has no answer in the loaded data| web[web]
  check -->|first draft has an error| write
  compare -->|first draft has an error| say
```

- **understand**: only in a chat, when there were questions before or the person has notes. The model completes a question such as "còn sang
  Đức?". Code takes the question as typed when a number was added that nobody said, or one was lost.
- **route**: which agents, and which industries: one or more of the labels in `config/agents/figures.yaml`, which the
  form offers the model, so that it cannot name another. A question about several industries comes with a question for
  each, and one that needs both agents is split in two. Code uses a part only when it keeps the names and numbers of the
  question; otherwise that agent reads the whole question.
- **plan**: for foreign trade the model fills in a `TradePlan`, or names what the question needs that the data does not
  have; code ignores a reason that the question does not give (`missing_figures`), and reads the question itself when no
  word of it is left over (`plain_question`). `trade_questions` refuses codes, markets and years that
  the question does not name. For the other industries it fills in one `SectorPlan`, from the indicators of the
  industries the question was given; `sector_question` checks it. Each plan is made from the question about its industry
  alone, as long as that keeps every number. An industry that cannot be read does not stop another.
- **read**: growth, shares, lists and average price are calculated here. A list goes straight to the answer: a model
  would only copy it. So do figures of the other industries: one line for each source, with its growth only where that
  source gives one (`ref.indicators.growth_of`), because agencies revise the year before and count differently.
- **check**: every number, unit and direction in the draft must match a figure of the claims it names, and no sentence
  may give a reason. Each part of the question that has a claim (`Claim.part`), such as the foreign-invested and the
  domestic companies, needs a figure in the draft. After two drafts with an error, the statements written by code are shown instead.
- **documents**: an agent that has one tool, `search_documents`, and may use it for two more turns.
  When the passages do not answer, the agent has to search once more. Every document number, article,
  date and amount in a sentence must be written in a passage it names, and so must a change of tariff classification
  (`evidence.domain.tariff_shift`); after two drafts, sentences that still fail are
  left out. Whether a text is in force comes from the register, not from the model.
- **web**: code decides, not a model: only when the figures or the texts are not loaded, or the passages do not answer;
  never for a question out of scope. One search for each such part; when its excerpts do not answer, the first two pages are read for the
  question, and that is all. A sentence goes through the same check as one about
  legal texts, except that details from the question do not count as proof, and an amount must stand under the same name as
  in the page (`evidence.domain.names`), for the same period and as the same kind of figure: a share is no growth
  (`evidence.domain.measures`). The answer says first that the loaded data
  has none, and shows the web part apart. The text of the pages is not stored, nor sent to the trace. The agent for origin rules
  cannot search the web.
- **models**: `harness.infrastructure.llm.model_chain` asks the model in `.env` first and those in `config/models.yaml`
  after it. Each step keeps which models it asked and why one failed (`research.agent_steps.summary`); a line under the
  answer says when one stood in for another. Evaluation runs with one model.
- **policy**: each agent has its tools, its tool calls and its tokens for one question in `config/agents`
  (`harness.application.policy`). Another tool is refused, also when a model asks for it inside `origin_rules`; an
  agent that has used up its budget stops. Both are written to `ops.security_events`.
- One question may take 3 minutes. The agents do not wait for each other. When one fails, stops at its budget or runs out
  of time, the parts of the others are shown with a note on what is missing.

### What is remembered

| | Short term: the conversation | Long term: notes | Work in progress: a brief |
| --- | --- | --- | --- |
| Where | `research.research_runs`, by conversation | `research.memory_items`, by person | `data/briefs/steps.sqlite`, by brief |
| What | each question as it was understood, and the sentences of its answer; the last three go with a question | what the person typed after `/nho`, at most 10 | every finished step of the graph |
| Until | always there; `/mo` takes it up again | `/quen` | always there; `--resume` |

Only `understand` sees conversation and notes: they help to read a question and never reach the agents as a fact, so an
old answer cannot become the source of a new one. Code refuses a reading with a number that neither the question, the
conversation nor a note has, and the chat shows the question as it was read. Nothing is remembered without being asked:
a note that a model wrote by itself could carry one wrong answer into every later question.

### A brief, step by step

`harness.infrastructure.orchestration.brief_graph` is a graph around the one above: every question of the outline goes
through the whole of `question_graph`, with its own budget and its own 3 minutes.

```mermaid
flowchart LR
  topic[topic] --> plan([plan])
  plan -->|Send| q1[question_graph: question 1]
  plan -->|Send| q2[question_graph: question 2]
  plan -->|Send| q3[question_graph: question 3]
  q1 --> summarize([summarize])
  q2 --> summarize
  q3 --> summarize
  summarize --> file[Markdown with numbered sources]
  steps[(steps.sqlite)] -.->|--resume| q2
```

- **plan**: `agents/report` asks the gateway what is loaded and until when, and the model writes 3 to 6 questions from
  that. Code (`outline_check`) finds questions about trade that the Customs tables cannot answer, such as one kind of
  coffee, month by month, or the EU as a whole; the model plans once more, and what still cannot be answered is left
  out. No question on the topic means a refusal, not a brief from the model's memory.
- **Send** and not fixed edges: how many branches there are is known only after the plan. A semaphore limits how
  many run together (3), because a free key refuses more than about 40 requests a minute.
- **summarize** waits for every branch (`defer`). Each sentence names the sections it rests on; code refuses a number,
  text, direction or reason that they do not have, and adds the remark that a published figure has in its section. What
  came from the web is not given to the summary.
- **Coverage**: the brief says how many questions the loaded data answers in full, in part, or not at all
  (`Reply.partial`, set by the agents; `Brief.coverage`).
- **Checkpoints**: one SQLite file on the machine of the user (`data/briefs`, not in git). `--resume` goes on after a
  stop, and asks again only the questions without an answer. PostgreSQL would hold them without row-level security: the
  tables of LangGraph have no tenant. The finished brief is in PostgreSQL, under the tenant (`research_runs`, its plan in
  `research_plans`, one task for each section).

What stays in the database, on purpose: tenant isolation (row-level security), whether a dataset may be used
(`catalog.can_fetch`), the text limits of a licence, and whether a legal text is in force on a day
(`doc.legal_status`). Every program that connects gets the same answer.

Not built yet: OCR (a scanned PDF is reported as `no_text`; single scanned pages are typed by hand) and a scheduler.

### How a search finds passages

Two pipelines that share nothing but the published index. **Loading** (`data_pipeline`) splits a text by article, gives
each chunk its evidence, embeds it and writes the point. **Reading** (`retrieval`) goes through these steps:

1. **Filters first**: licence, tenant, no risky text, and the texts of the agreement or number that the question names.
   They are part of the query to Qdrant, so a passage that may not be read is never ranked.
2. **Hybrid**: by meaning (dense) and by words (sparse), merged by rank (RRF).
3. **PostgreSQL decides what remains**: the text itself, whether its dataset may still be used, whether it is in force on
   the day. A text withdrawn a minute ago drops out although the index still has it.
4. **Reranker**, if `MI_RERANKER=bge`: reads the question with each of the 20 best and orders them again.
5. **Rules by HS code**: when the question names a code, the rows of the tables of product rules for it or for its chapter
   come after the hits. They are found in PostgreSQL by how a row begins ("Chương 9" for HS 0901): a row is too short,
   and worded too differently, for either index.
6. **Related texts**: one passage from each text that amends a hit.

The query is rewritten in two places, each with a limit. Code adds searches that the words of a question do not lead to
(`lookups_beside`: chapters, certification, replaced annexes). The model of `origin_rules` may then write up to three
searches of its own in two turns, and is made to when the first passages do not answer.

### The gateway, in the process or through MCP

Agents know only the port `GatewayTools`. Two adapters stand behind it, and `MI_GATEWAY` chooses:

| | `direct` (default) | `mcp` |
| --- | --- | --- |
| Where the tools run | in the process of the command | in a server of its own, MCP over stdin and stdout |
| How | `entrypoints.mcp_server.gateway.Gateway` | `harness.infrastructure.mcp.gateway_client`: `langchain-mcp-adapters` 0.3.2 on `mcp` 1.30.0 |
| Good for | one person, one machine: nothing to start, a call costs a few milliseconds less | tools that another program, team or language uses as well; database rights that the process of the agents does not have |
| When it fails | the error of the database | `GatewayUnavailable`: that agent has no answer, the others go on, the next call starts the server again |

The boundary is a protocol rather than a Python function because the same read tools serve desktop clients and the
agents, with one description, one audit log and one budget. MCP itself grants no rights: the server connects as
`mi_app`, and the manifest of an agent is checked before a call leaves it. The tools come from one
server, so their names carry no prefix; a second server would need `tool_name_prefix`.

### Where new code goes

- **A data source:** a class in `data_pipeline/infrastructure/sources` with `fetch`, `parse` and `get_next_cursor`, its
  name in `CONNECTORS` there, and the dataset in `registry/` and a migration.
- **A data quality rule:** a function in `data_pipeline/application/quality_checks.py`, listed in `CHECKS`, and a row in
  `catalog.dq_rules`. If it needs a new count, add it to `QualityFigures` and
  `data_pipeline/infrastructure/postgres/quality.py`.
- **A gateway tool:** a use case in `retrieval/application`, a method on `RetrievalTools`, and its description for the
  model in `entrypoints/mcp_server/server.py`.
- **A command:** a module in `entrypoints/cli`, listed in `COMMANDS`.
- **An industry** whose figures are loaded as indicators: its code in `ref.indicators.sector_codes`, and a label in
  `config/agents/figures.yaml`. No code. Add questions to `evals/golden/routes_w2.yaml` and run `route-check`.
- **An agent**, for another kind of data or another way to answer, not for another industry: a package in `agents` whose steps make an `Agent` (`harness/application/agent.py`); a file in
  `config/agents` with its tools and the role of its model; a line in `AGENTS` of `bootstrap.py`; and when to choose it,
  in `agents/intake` (the prompt `ROUTE`, and `AGENTS` in `question_reader.py`). Nothing in `harness` changes. Run the
  golden questions before and after, because the prompt that chooses the agent changes.
- **Something two blocks need:** `shared`, once the second block really needs it.

## Rules

- Data flows one way: connectors, ingestion, processing, intelligence and documents,
  retrieval, gateway, agents. Agents read data only through the gateway.
- Migrations are forward only; a merged migration file is never edited.
- SQL is only in the `infrastructure/postgres` folders and `db/`; environment variables are read only in `entrypoints/settings.py`.
- Loading and checking share one transaction: a failed check leaves nothing behind.
