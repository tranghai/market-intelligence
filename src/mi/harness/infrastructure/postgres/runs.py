"""research.*: every question with its steps, tool calls, sentences and evidence. Row-level security limits the runs to
the tenant of the connection; the user is given."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from psycopg import Connection

from mi.harness.application.reply import Reply, shown
from mi.harness.application.run_record import FinishedRun, ModelUse, PastRun, Step

_RUN = """
INSERT INTO research.research_runs
  (tenant_id, created_by, question, scope, state, trace_provider, graph_version, started_at, finished_at)
VALUES (core.current_tenant(), %s, %s, %s, %s::research.run_state, %s, %s, %s, %s) RETURNING run_id"""

_TASK = """
INSERT INTO research.research_tasks (run_id, agent_role, objective, output, status, started_at, finished_at)
VALUES (%s, 'question', %s, %s, %s, %s, %s) RETURNING task_id"""

_STEP = """
INSERT INTO research.agent_steps (task_id, step_no, node_name, summary, started_at, duration_ms)
VALUES (%s, %s, %s, %s, %s, %s) RETURNING step_id"""

_TOOL = """
INSERT INTO research.tool_calls
  (step_id, tool_name, mcp_server, arguments, result_ref, status, blocked_reason, latency_ms)
VALUES (%s, %s, 'gateway', %s, %s, %s, %s, %s)"""

_CLAIM = """
INSERT INTO research.claims (run_id, task_id, claim_type, text, section_key, final_support)
VALUES (%s, %s, 'FACT', %s, %s, %s::research.support_level) RETURNING claim_id"""

_CLAIM_EVIDENCE = """
INSERT INTO research.claim_evidence (claim_id, evidence_id, support, checked_by, checked_at)
VALUES (%s, %s, %s::research.support_level, 'rule:numbers_in_source', now()) ON CONFLICT DO NOTHING"""

_TOKENS = """
INSERT INTO ops.llm_usage (tenant_id, run_id, task_id, purpose, provider, model, input_tokens, output_tokens)
VALUES (core.current_tenant(), %s, %s, 'question', %s, %s, %s, %s)"""

_LATEST = """
SELECT r.question, r.created_at, extract(epoch FROM r.finished_at - r.started_at), t.output->>'shown'
FROM research.research_runs r JOIN research.research_tasks t ON t.run_id = r.run_id
WHERE r.created_by = %s ORDER BY r.created_at DESC LIMIT %s"""


class PostgresRuns:
    def __init__(self, conn: Connection, user_id: str, *, provider: str, code_version: str | None, traced: bool):
        self._conn, self._user, self._provider = conn, UUID(user_id), provider
        self._version, self._trace = code_version, "langsmith" if traced else None

    def save(self, run: FinishedRun) -> None:
        done = run.reply is not None
        scope = {"conversation": run.conversation, "understood": run.reply.understood if run.reply else None,
                 "labels": run.reply.labels if run.reply else []}
        with self._conn.transaction():
            run_id = self._one(_RUN, self._user, run.question, json.dumps(scope), "COMPLETED" if done else "FAILED",
                               self._trace, self._version, run.started_at, run.finished_at)
            output = {"shown": shown(run.reply) if run.reply else run.stopped, "stopped": run.stopped}
            task_id = self._one(_TASK, run_id, scope["understood"] or run.question, json.dumps(output),
                                "done" if done else "failed", run.started_at, run.finished_at)
            for number, step in enumerate(run.steps, 1):
                self._save_step(task_id, number, step)
            if run.reply:
                self._save_sentences(run_id, task_id, run.reply)
            for model, (read, written) in run.tokens.items():
                self._conn.execute(_TOKENS, (run_id, task_id, self._provider, model, read, written))

    def latest(self, limit: int) -> list[PastRun]:
        rows = self._conn.execute(_LATEST, (self._user, limit)).fetchall()
        return [PastRun(question, at, float(seconds), answer) for question, at, seconds, answer in rows]

    def _save_step(self, task_id: Any, number: int, step: Step) -> None:
        step_id = self._one(_STEP, task_id, number, step.name, _models(step), step.started_at, step.ms)
        for use in step.tools:
            self._conn.execute(_TOOL, (step_id, use.tool, json.dumps(use.arguments, default=str),
                                       json.dumps(use.evidence_ids), "error" if use.error else "ok", use.error, use.ms))

    def _save_sentences(self, run_id: Any, task_id: Any, reply: Reply) -> None:
        """What code checked is supported; a web page nobody reviewed is not checked."""
        for section, lines, support in (("answer", reply.lines, "supported"), ("web", reply.from_web, "not_checked")):
            for line in lines:
                evidence = reply.evidence.get(line, ())
                claim_id = self._one(_CLAIM, run_id, task_id, line, section, support if evidence else "not_checked")
                for evidence_id in evidence:
                    self._conn.execute(_CLAIM_EVIDENCE, (claim_id, evidence_id, support))

    def _one(self, sql: str, *values: Any) -> Any:
        return self._conn.execute(sql, values).fetchone()[0]


def _models(step: Step) -> str | None:
    """Which models the step asked, in order: "a: OpenAIRateLimitError; b instead of a"."""
    def written(use: ModelUse) -> str:
        return (use.model + (f" instead of {use.instead_of}" if use.instead_of else "")
                + (f": {use.error}" if use.error else ""))
    return "; ".join(map(written, step.models)) or None
