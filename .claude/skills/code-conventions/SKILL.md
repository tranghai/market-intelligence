---
name: code-conventions
description: Naming, typing, docstrings, comments, errors, SQL and tests in this repository, and what counts as leftover code. Use whenever you write or change Python, SQL or tests here, even for a small fix.
---

# Code conventions

The reviewer reads every line. Code that looks like its neighbours is reviewed for what it does, not for how it is
written. Before you write in a file, read it and one neighbour; where they differ from this page, follow the file.

`python scripts/check.py` covers line length, import order, unused code, complexity and prints. This page is about what
a tool cannot see.

## Names

- Say what it is in the words of the business: `retire_preliminary_trade`, not `update_status2`.
- Functions are verbs, values are nouns, booleans read as a statement (`is_preliminary`, `may_quote`).
- Exceptions say what happened: `PolicyBlocked`, `FetchFailed`.
- No `data`, `info`, `result2`, `process`, `handle` or `do_` when a real name exists. Short names are fine in three lines.

## Functions

- One level of detail in a function. When a block needs a heading comment, it is a function with that name.
- Return early; keep the main path unindented. Complexity stays at 10 or below.
- More than five parameters usually hide a dataclass (`TradeQuery`, `PeriodFilter`). Optional ones are keyword-only.
- Do not change an argument that the caller still uses.

## Types

- Every public function has types on parameters and return. `from __future__ import annotations` at the top.
- `X | None`, `list[str]`, `Literal[...]` for a closed set. `Any` only for database ids and JSON whose shape is not ours.
- Parse at the edge, once. Inside, trust the type: no second check for a value that cannot be `None`.

## Docstrings and comments

- A module docstring says what the module is for. A command's docstring is its help text.
- A function gets a docstring when the name and types leave something out: a unit, a promise, an exception, a reason.
- Comments say why, never what. A date or a source explains odd data better than an adjective.
- Plain English in code and docs; Vietnamese only in text a person sees on screen and in source data.

## Errors

- Catch the narrowest exception, where something can be done about it. Otherwise let it pass.
- `except Exception` is allowed only at the border of a job that must record the failure, as in `run_dataset.py`. Say why.
- Never return an empty result for a failure: "no data" and "could not read the data" are different answers here.
- Messages tell the person what to do next: `MI_GATEWAY_DSN is not set: ...`.

## SQL

- Values always go in as parameters. Constants in capitals at the top of the adapter, joins written out, no `SELECT *`.
- A new question about the data is a query, not a loop over queries in Python.

## Tests

- `unittest`, in the folder of the layer. Test names state the behaviour: `test_repealed_text_is_left_out`.
- Test what a caller sees. Fakes implement the port; do not patch modules.
- One test per behaviour, including the failure case. No test that only repeats the code or a constant.
- Fix a bug by writing the failing test first. Made-up numbers are marked as invented.

## Leftovers

Delete these before anyone sees them. Git keeps the past.

- code nobody calls, or that only a test calls; parameters nobody passes; a fallback for a case that cannot occur
- commented-out code, `TODO` without an owner, debugging prints, a wrapper that only calls another function
- the old version beside the new one: `_v2`, `_new`, `_old`, an alias "for compatibility" inside this repository
- comments that tell the story of the change ("now uses", "refactored", "added for ...")
- a README, summary or example file nobody asked for
