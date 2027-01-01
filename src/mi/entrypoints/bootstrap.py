"""Puts the parts together: the only module that opens connections and chooses adapters."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import date
from functools import cache, partial
from threading import Lock
from typing import TYPE_CHECKING, Any

from psycopg import Connection

from mi.agents.figures.application.figures_agent import figures_agent
from mi.agents.figures.domain.trade_question import MAX_QUESTIONS
from mi.agents.official_web.application.answer_from_web import web_search
from mi.agents.origin_rules.application.answer_from_documents import origin_rules_agent
from mi.data_pipeline.application.ports.storage import ObjectStore
from mi.data_pipeline.application.run_dataset import DatasetRunner
from mi.data_pipeline.domain.access import AccessPolicy
from mi.data_pipeline.infrastructure.http.polite_fetcher import PoliteFetcher
from mi.data_pipeline.infrastructure.postgres.unit_of_work import PostgresUnitOfWork
from mi.data_pipeline.infrastructure.sources import connector_for
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints.code_version import code_version
from mi.entrypoints.settings import AGENTS_DIR, BRIEFS_DIR, MODELS_FILE, RawStoreSettings, Settings
from mi.entrypoints.yaml_files import read_yaml
from mi.harness.application.agent import Agent
from mi.harness.application.policy import AllowedTools, Policy
from mi.harness.application.ports import GatewayTools, Memory, RunStore
from mi.harness.application.reply import Reply
from mi.harness.application.run_record import FinishedRun
from mi.harness.domain.manifest import AgentManifest, Label
from mi.harness.infrastructure.postgres.memory import PostgresMemory
from mi.harness.infrastructure.postgres.runs import PostgresRuns
from mi.harness.infrastructure.postgres.security_events import record_security_event
from mi.retrieval.application.ports import Reranker, WebSearcher
from mi.retrieval.application.tools import RetrievalTools
from mi.retrieval.application.tools import SearchParts as ModelsOfSearch
from mi.retrieval.infrastructure.postgres.connection import connect_gateway
from mi.retrieval.infrastructure.postgres.evidence import PostgresEvidence
from mi.retrieval.infrastructure.postgres.metrics import PostgresMetrics
from mi.retrieval.infrastructure.postgres.names import PostgresNames
from mi.retrieval.infrastructure.postgres.passages import PostgresPassages
from mi.retrieval.infrastructure.postgres.web import PostgresWebEvidence
from mi.retrieval.infrastructure.web_search.tavily import TavilySearcher
from mi.shared.application.ports.embedding import Embedder
from mi.shared.application.ports.vector_index import VectorIndex
from mi.shared.infrastructure.embedding.bge_m3 import BgeM3Embedder
from mi.shared.infrastructure.embedding.hashing import HashEmbedder
from mi.shared.infrastructure.llm.roles import RoleSettings, settings_for
from mi.shared.infrastructure.qdrant.vector_index import BOTH, QdrantIndex

if TYPE_CHECKING:
    from mi.agents.intake.infrastructure.question_reader import LangChainQuestionReader
    from mi.evaluation.infrastructure.answer_judge import LangChainJudge
    from mi.evaluation.infrastructure.ragas_scores import RagasJudge
    from mi.harness.infrastructure.llm.model_chain import ModelChain, RestingModels
    from mi.harness.infrastructure.orchestration.brief_graph import BriefGraph
    from mi.harness.infrastructure.orchestration.question_graph import QuestionGraph

Models = Callable[..., "ModelChain"]    # of one role; think: whether they reason before they answer


def raw_store(settings: RawStoreSettings) -> ObjectStore:
    if settings.kind == "local":
        return LocalStore(settings.local_dir, settings.bucket)
    if settings.kind != "minio":
        raise ValueError(f"MI_RAW_STORE={settings.kind!r}; use minio or local")
    if not settings.access_key or not settings.secret_key:
        raise ValueError("MINIO_ROOT_USER and MINIO_ROOT_PASSWORD must be set in .env")
    from mi.data_pipeline.infrastructure.storage.minio import MinioStore
    return MinioStore(settings.endpoint, settings.access_key, settings.secret_key, settings.bucket,
                      secure=settings.endpoint.startswith("https"))


def embedder(settings: Settings) -> Embedder:
    if settings.embedder == "hash":
        return HashEmbedder()
    if settings.embedder == "bge-m3":
        return BgeM3Embedder(settings.embed_model_path, max_length=settings.embed_max_tokens)
    raise SystemExit(f"MI_EMBEDDER must be bge-m3 or hash, not {settings.embedder!r}")


def embedding_model(settings: Settings) -> str:
    """The name recorded with each chunk, without loading the model."""
    return HashEmbedder.name if settings.embedder == "hash" else BgeM3Embedder.name


def vector_index(settings: Settings, search_by: tuple[str, ...] = BOTH) -> VectorIndex:
    return QdrantIndex.at(settings.qdrant_url, settings.qdrant_collection, search_by)


def dataset_runner(conn: Connection, store: ObjectStore, settings: Settings,
                   **http_options: Any) -> DatasetRunner:
    """http_options go to PoliteFetcher; tests pass a transport that needs no network."""
    def http_client(policy: AccessPolicy, used_today: int) -> PoliteFetcher:
        return PoliteFetcher(policy, used_today=used_today, **http_options)
    return DatasetRunner(uow=PostgresUnitOfWork(conn), store=store, connector_for=connector_for,
                         http_client=http_client, secret_for=settings.secret,
                         embedding_model=embedding_model(settings), code_version=code_version())


def gateway_connection(settings: Settings) -> Connection:
    if not settings.gateway_dsn:
        raise RuntimeError("MI_GATEWAY_DSN is not set: the gateway connects as a login that acts as mi_app")
    return connect_gateway(settings.gateway_dsn, settings.tenant_id)


def reranker(settings: Settings) -> Reranker | None:
    if settings.reranker == "none":
        return None
    if settings.reranker == "bge":
        from mi.retrieval.infrastructure.reranking.bge_reranker import BgeReranker
        return BgeReranker()
    raise SystemExit(f"MI_RERANKER must be none or bge, not {settings.reranker!r}")


SearchParts = Callable[[], ModelsOfSearch]


def search_parts(settings: Settings) -> SearchParts:
    """The index, the embedding model and the reranker, made on the first call and kept."""
    made: list[ModelsOfSearch] = []

    def get() -> ModelsOfSearch:
        if not made:
            made.append((vector_index(settings), embedder(settings), reranker(settings)))
        return made[0]
    return get


def retrieval_tools(conn: Connection, search: SearchParts, tenant: str | None = None,
                    web: WebSearcher | None = None) -> RetrievalTools:
    return RetrievalTools(PostgresNames(conn), PostgresMetrics(conn), PostgresPassages(conn), PostgresEvidence(conn),
                          search, PostgresWebEvidence(conn), web, tenant or None)


def web_searcher(settings: Settings) -> WebSearcher | None:
    key = settings.secret("env:TAVILY_API_KEY")
    return TavilySearcher(key) if key else None


@contextmanager
def question_graph(settings: Settings, web: bool, search: SearchParts | None = None,
                   on_step: Callable[[str], None] | None = None, *, one_model: bool = False) -> Iterator[QuestionGraph]:
    """The agents for one question, each with the tools and the budget of its manifest. The trace is sent at the end.
    search: from search_parts, to load the embedding model once for many questions. on_step: told each step's name.
    one_model: no other model takes over, so that an evaluation knows which one it measures."""
    # Imported here, as in the functions below: LangChain takes seconds to load, and the other commands do not need it.
    from mi.entrypoints.mcp_server.for_agents import gateway_for_agents
    from mi.harness.infrastructure.llm.policy_guard import PolicyGuard
    from mi.harness.infrastructure.orchestration.question_graph import QuestionGraph
    from mi.harness.infrastructure.orchestration.step_log import LoggedTools
    from mi.harness.infrastructure.tracing import TracedTools, langsmith_trace
    models = partial(_models, settings, one_model)
    manifests = {name: agent_manifest(name) for name in (*AGENTS, WEB_AGENT)}
    most_calls = sum(m.max_tool_calls for m in manifests.values())
    tools = TracedTools(gateway_for_agents(settings, most_calls, search))

    def built[Part](name: str, build: Callable[[GatewayTools, Models], Part]) -> Part:
        policy = Policy(manifests[name], partial(_report_breach, settings))
        return build(LoggedTools(AllowedTools(tools, policy)),
                     partial(models, manifests[name].model_role, guards=[PolicyGuard(policy)]))
    agents = {name: built(name, build) for name, build in AGENTS.items()}
    fallback = built(WEB_AGENT, _official_web) if web else None
    with langsmith_trace(settings.langsmith_key, settings.langsmith_project) as callbacks:
        yield QuestionGraph(question_reader(settings, one_model=one_model), agents, fallback, callbacks, on_step)


@contextmanager
def brief_graph(settings: Settings, brief_id: str, web: bool, tell: Callable[[str], None], *, at_once: int,
                search: SearchParts | None = None) -> Iterator[BriefGraph]:
    """One brief, kept under its id from step to step. at_once: how many of its questions are answered together."""
    from mi.agents.report.application.brief_editor import BriefEditor
    from mi.agents.report.infrastructure.brief_model import LangChainBriefModel
    from mi.entrypoints.mcp_server.gateway import Gateway
    from mi.harness.infrastructure.llm.policy_guard import PolicyGuard
    from mi.harness.infrastructure.orchestration.brief_graph import BriefGraph
    from mi.harness.infrastructure.orchestration.checkpoints import kept_steps
    from mi.harness.infrastructure.tracing import langsmith_trace
    shared = _in_turn(search or search_parts(settings))

    def research(question: str, today: date) -> FinishedRun:
        with question_graph(settings, web, shared) as graph:
            return graph.run(brief_id, question, today)
    manifest = agent_manifest("report")
    policy = Policy(manifest, partial(_report_breach, settings))
    model = _models(settings, False, manifest.model_role, think=False, guards=[PolicyGuard(policy)])
    tools = AllowedTools(Gateway(settings, search=shared), policy)
    editor = BriefEditor(tools, LangChainBriefModel(model, industries(), MAX_QUESTIONS), MAX_QUESTIONS)
    with langsmith_trace(settings.langsmith_key, settings.langsmith_project) as callbacks, \
            kept_steps(BRIEFS_DIR / "steps.sqlite") as steps:
        yield BriefGraph(brief_id, editor, research, callbacks, tell, at_once, steps)


def _in_turn[T](get: Callable[[], T]) -> Callable[[], T]:
    """Questions that run together ask for the embedding model at the same time; it must load once."""
    lock = Lock()

    def locked() -> T:
        with lock:
            return get()
    return locked


def question_reader(settings: Settings, *, one_model: bool = False) -> LangChainQuestionReader:
    from mi.agents.intake.infrastructure.question_reader import LangChainQuestionReader
    return LangChainQuestionReader(_models(settings, one_model, "agent", think=False), industries())


def industries() -> Mapping[str, Label]:
    """What the agent for figures covers, by code."""
    return agent_manifest("figures").labels


def _report_breach(settings: Settings, kind: str, detail: dict[str, Any]) -> None:
    with suppress(Exception), gateway_connection(settings) as conn:    # refused all the same when it cannot be kept
        record_security_event(conn, kind, detail)


def models_in_turn(settings: Settings, role: str) -> list[RoleSettings]:
    """The model in .env, then those that may take over."""
    first = settings_for(role, settings.env)
    others = read_yaml(MODELS_FILE).get(first.provider, {}).get(role, [])
    return [first, *(replace(first, model=m) for m in others if m != first.model)]


@cache
def _resting_models() -> RestingModels:
    """One for the process: in a chat the next question remembers which model failed."""
    from mi.harness.infrastructure.llm.model_chain import RestingModels
    return RestingModels()


def _models(settings: Settings, one_model: bool, role: str, *, think: bool, guards: Sequence[Any] = ()) -> ModelChain:
    from mi.harness.infrastructure.llm.model_chain import ModelChain
    from mi.harness.infrastructure.llm.structured_chat import chat_model
    turn = models_in_turn(settings, role)[:1 if one_model else None]
    return ModelChain([chat_model(s, think=think, last=s is turn[-1], guards=guards) for s in turn], _resting_models())


def agent_manifest(name: str) -> AgentManifest:
    raw = read_yaml(AGENTS_DIR / f"{name}.yaml")
    labels = {code: Label(**label) for code, label in raw.pop("labels", {}).items()}
    return AgentManifest(name, **raw, labels=labels)


def _figures(tools: GatewayTools, models: Models) -> Agent:
    from mi.agents.figures.infrastructure.figures_model import LangChainFiguresModel
    return figures_agent(tools, LangChainFiguresModel(models(think=True), models(think=False)))


def _origin_rules(tools: GatewayTools, models: Models) -> Agent:
    from mi.agents.origin_rules.infrastructure.document_specialist import LangChainDocumentSpecialist
    return origin_rules_agent(tools, LangChainDocumentSpecialist(models(think=False)))


def _official_web(tools: GatewayTools, models: Models) -> Callable[[str], Reply]:
    from mi.agents.official_web.infrastructure.web_writer import LangChainWebWriter
    return web_search(tools, LangChainWebWriter(models(think=False)))


# By name, in the order their replies are shown. Each has a manifest in config/agents.
AGENTS: dict[str, Callable[[GatewayTools, Models], Agent]] = {"figures": _figures, "origin_rules": _origin_rules}
WEB_AGENT = "official_web"             # asked only when the others have no answer in the loaded data


def answer_judge(settings: Settings) -> LangChainJudge:
    from mi.evaluation.infrastructure.answer_judge import LangChainJudge
    return LangChainJudge(_models(settings, True, "judge", think=False))


def ragas_judge(settings: Settings) -> RagasJudge:
    """Raises ModuleNotFoundError without the eval extra."""
    from mi.evaluation.infrastructure.ragas_scores import RagasJudge
    return RagasJudge(settings_for("judge", settings.env))


def run_store(settings: Settings) -> RunStore | None:
    """None when .env names no tenant and user to keep the runs of."""
    if not (settings.tenant_id and settings.user_id):
        return None
    role = settings_for("agent", settings.env)
    return PostgresRuns(gateway_connection(settings), settings.user_id, provider=role.provider,
                        code_version=code_version(), traced=bool(settings.langsmith_key))


def memory(settings: Settings) -> Memory | None:
    """None as for run_store."""
    known = settings.tenant_id and settings.user_id
    return PostgresMemory(gateway_connection(settings), settings.user_id) if known else None
