"""Puts the parts together: the only module that opens connections and chooses adapters."""
from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from psycopg import Connection

from mi.data_pipeline.application.ports.storage import ObjectStore
from mi.data_pipeline.application.run_dataset import DatasetRunner
from mi.data_pipeline.domain.access import AccessPolicy
from mi.data_pipeline.infrastructure.http.polite_fetcher import PoliteFetcher
from mi.data_pipeline.infrastructure.postgres.unit_of_work import PostgresUnitOfWork
from mi.data_pipeline.infrastructure.sources import connector_for
from mi.data_pipeline.infrastructure.storage.local import LocalStore
from mi.entrypoints.settings import REPO_ROOT, RawStoreSettings, Settings
from mi.harness.application.ports import RunStore
from mi.harness.infrastructure.postgres.runs import PostgresRuns
from mi.retrieval.application.ports import WebSearcher
from mi.retrieval.application.tools import RetrievalTools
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
from mi.shared.infrastructure.llm.roles import settings_for
from mi.shared.infrastructure.qdrant.vector_index import BOTH, QdrantIndex

if TYPE_CHECKING:
    from mi.evaluation.infrastructure.answer_judge import LangChainJudge
    from mi.evaluation.infrastructure.ragas_scores import RagasJudge
    from mi.research.infrastructure.orchestration.question_graph import QuestionGraph

# Figures: find_codes twice, and a list of 15 lines against another year, with its sources: 34 more. Texts: find_codes,
# 7 searches, 5 sources. Web, for a part without an answer: one search and 5 sources.
QUESTION_MAX_CALLS = 60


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


def code_version() -> str | None:
    """The commit a run was made with."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - a fixed command
                              capture_output=True, text=True, timeout=5, cwd=REPO_ROOT).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def gateway_connection(settings: Settings) -> Connection:
    if not settings.gateway_dsn:
        raise RuntimeError("MI_GATEWAY_DSN is not set: the gateway connects as a login that acts as mi_app")
    return connect_gateway(settings.gateway_dsn, settings.tenant_id)


SearchParts = Callable[[], tuple[VectorIndex, Embedder]]


def search_parts(settings: Settings) -> SearchParts:
    """The index and the embedding model, made on the first call and kept."""
    made: list[tuple[VectorIndex, Embedder]] = []

    def get() -> tuple[VectorIndex, Embedder]:
        if not made:
            made.append((vector_index(settings), embedder(settings)))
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
                   on_step: Callable[[str], None] | None = None) -> Iterator[QuestionGraph]:
    """The agent for one question, with its own budget of tool calls. Its trace is sent when the block ends.
    search: from search_parts, to load the embedding model once for many questions. on_step: told each step's name."""
    # Imported here: LangChain takes seconds to load, and the other commands do not need it.
    from mi.agents.intake.infrastructure.question_reader import LangChainQuestionReader
    from mi.agents.official_web.infrastructure.web_writer import LangChainWebWriter
    from mi.agents.origin_rules.infrastructure.document_specialist import LangChainDocumentSpecialist
    from mi.agents.trade.infrastructure.trade_model import LangChainTradeModel
    from mi.entrypoints.mcp_server.gateway import Gateway
    from mi.harness.infrastructure.llm.structured_chat import chat_model
    from mi.harness.infrastructure.tracing import langsmith_trace
    from mi.research.infrastructure.orchestration.question_graph import QuestionGraph
    role = settings_for("agent", settings.env)
    quick, worker = chat_model(role, think=False), chat_model(settings_for("worker", settings.env), think=False)
    gateway = Gateway(replace(settings, gateway_max_calls=QUESTION_MAX_CALLS), search=search)
    with langsmith_trace(settings.langsmith_key, settings.langsmith_project) as callbacks:
        yield QuestionGraph(gateway, LangChainQuestionReader(quick),
                            LangChainTradeModel(chat_model(role, think=True), quick),
                            LangChainDocumentSpecialist(worker), LangChainWebWriter(worker) if web else None,
                            callbacks, on_step)


def answer_judge(settings: Settings) -> LangChainJudge:
    from mi.evaluation.infrastructure.answer_judge import LangChainJudge
    from mi.harness.infrastructure.llm.structured_chat import chat_model
    return LangChainJudge(chat_model(settings_for("judge", settings.env), think=False))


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
