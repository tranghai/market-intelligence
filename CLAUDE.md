# Market Intelligence

Research platform for Vietnamese industries. Data goes through ingestion into PostgreSQL and Qdrant; agents read it
only through the Retrieval Gateway (MCP). Python 3.12+, one package `mi` in `src/`: blocks first, layers inside each.

One person reviews every pull request and must be able to explain every line. Write the least code that does the
job, in the place a reader expects it.

## Before you write code

Read the skill that fits, in `.claude/skills/`:

| Skill | Read it when you |
| --- | --- |
| `architecture` | add or move a file, a dependency, a port, a use case, a source, a tool or a command |
| `design-principles` | choose between a function and a class, add an abstraction, or are about to name a pattern |
| `code-conventions` | write or change any Python, SQL or test |
| `security-rules` | touch SQL, HTTP, files, secrets, logs, tenants, rights, prompts or tools a model can call |
| `clean-diff` | think you are done, before every commit and pull request |

## Rules that always hold

- `data_pipeline` prepares data, `retrieval` reads it, `agents` answer from it through the gateway, `harness` runs the
  agents, `evaluation` grades them, `shared` holds what they need in common. `harness` never imports an agent, and no
  agent imports another.
- Inside a block imports go one way: `infrastructure -> application -> domain`. `entrypoints` may use every block.
- SQL only in the `infrastructure/postgres` folders and `db/`. Environment variables only in `entrypoints/settings.py`.
  Adapters are chosen only in `entrypoints/bootstrap.py`.
- Numbers come from the database and from code, never from a model's memory.
- A merged migration is never edited; add a new one.
- Change only what the task needs. Mention other problems you see; do not fix them in the same diff.
- Never commit `.env`, keys, passwords, real connection strings or files from `data/`. This repository is public.

## Check

```
python -m pip install -e ".[dev]"
python scripts/check.py            # style, layers, dead code, architecture and unit tests
```

It must pass before a commit; CI runs the same. If a check is wrong for one line, silence that line and say why
(`# noqa: S608 - the names come from a constant`). Do not loosen the settings in `pyproject.toml` to get past it.

Integration tests write made-up numbers: point `PGDATABASE` only at a scratch database.

More: `docs/architecture.md` (blocks, layers, use cases, where new code goes), `docs/RUN.md` (how to run).
