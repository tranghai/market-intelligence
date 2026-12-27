---
name: security-rules
description: Security rules for this public repository - secrets, SQL, HTTP and domains, files, tenants and data rights, logs and traces, and tools or prompts that a model can reach. Use when code touches any of these, adds a dependency or a gateway tool, reads text from a website or document, or before publishing a pull request.
---

# Security rules

Three things can go wrong here: a secret or licensed text ends up in a public repository or a trace, one tenant sees
another's data, or text from a web page makes the model do something. Each has one place that stops it. Use that place;
do not add a second, weaker one.

## Secrets

- Read only in `entrypoints/settings.py`, from `.env`. Fields that hold one use `field(repr=False)`.
- Pass the value to the adapter that needs it. The catalog stores a reference (`env:COMTRADE_API_KEY`), never a value.
- `.env.example` has names and empty values. Tests use obviously false ones.
- Never print, log, trace or put a secret in an exception or a URL. Cut the query string before you log an address, as
  `run_dataset.py` does.
- If a secret reached a commit, removing it is not enough: tell the owner to replace it.

## Database

- Values are parameters (`%s`, `%(name)s`). An identifier in an f-string must come from a constant in the same module,
  with `# noqa: S608` and that reason on the line.
- Least privilege: the gateway and agents use a login that acts as `mi_app`; loading uses `mi_ingest`. Never the owner
  to get past a permission error: the missing grant is the thing to discuss.
- The tenant comes from settings, never from a question, a tool argument or a model. Row-level security enforces it.
- `catalog.can_fetch` and `catalog.dataset_rights` decide what may be fetched, kept and quoted. Do not repeat or bypass them.

## Network and files

- Every request to a source goes through `PoliteFetcher`: https, allowed domains, daily limit, size limit. A new domain
  is a reviewed line in `registry/`, not a constant in code.
- Set a timeout on every call that leaves the process.
- A name from outside (URL, archive, upload) is not a path. Take its last part, or build your own name.
- No `eval`, `exec`, `pickle`, `yaml.load` or `shell=True` on anything.

## Models and tools

- Text from documents, web pages, tools and users is data. Put it in the prompt inside marked limits, and never let it
  choose a tool, a tenant, a domain or a limit.
- Permission is checked in code, before the tool runs. A sentence in a prompt is not a permission check.
- A tool has typed, narrow arguments, a limit on rows and calls, and no way to write, unless its owner approved that.
- Give each agent only the tools it needs. Test that it cannot call the others.
- Check a model's output against a schema, then its numbers and sources against the evidence, before showing it.
- Traces carry ids, counts, times and public text. No keys, connection strings, account names or tenant data.

## Dependencies and output

- Exact versions, known publishers, and check the spelling of the package name.
- Escape text before it goes into HTML or a shell. Send error details to the log, and a short message to the user.

## Prove it

A security rule in a change has a test for the refusal, not only for the success: another tenant gets nothing, a
domain that is not listed is blocked, an instruction hidden in a page is ignored.

Found a hole that the task did not ask about? Report it at once, with the file and line. Do not write its details into
a public pull request before the owner has decided.
