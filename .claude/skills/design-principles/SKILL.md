---
name: design-principles
description: How this project applies SOLID, OOP and design patterns, and when not to. Use when choosing between a function and a class, adding a base class, Protocol, factory, registry, wrapper or config option, splitting a large class or function, or when someone asks for SOLID, OOP, a design pattern or a refactoring.
---

# Design principles

Patterns here are answers to a problem you can point at. An abstraction with one user costs the reader a jump and
gives nothing back, and generated code tends to add too many. Start with the plainest thing that works.

## Function, dataclass or class

| You have | Write |
| --- | --- |
| input to output, nothing kept | a function |
| values that travel together | a `@dataclass`; `frozen=True` when nobody changes it after creation |
| something held between calls (a connection, a budget) with behaviour on it | a class |
| several implementations behind one need | a `Protocol` in `application/ports` and one class for each |

A class with `__init__` and one public method is a function, unless it implements a port. A class with only static
methods is a module.

## SOLID, as it is used here

| Principle | In this repository | Sign that it is broken |
| --- | --- | --- |
| Single responsibility | one module, one reason to change: `quality_checks.py` holds rules, `postgres/quality.py` counts rows | the docstring needs "and"; a change for one source touches another |
| Open/closed | a new quality rule is a function and an entry in `CHECKS`; the runner does not change | another `elif kind == ...` in a function that already has three |
| Liskov | every `SourceConnector` keeps the promises in the port's docstring, including which exceptions it raises | the caller asks `isinstance`, or a method raises `NotImplementedError` |
| Interface segregation | `MetricReader`, `PassageReader` and `EvidenceReader`, not one `Database` | a fake in a test needs methods the test never uses |
| Dependency inversion | use cases take ports as arguments; `bootstrap.py` supplies them | `import psycopg` or `os.environ` in a use case; a test has to patch a module |

## OOP

- Compose. Inheritance is only for a framework that demands it (`HTMLParser`) and for exceptions. There are no abstract
  base classes; a `Protocol` says the same without tying the classes together.
- Keep state private (`self._conn`) and small. Pass what one call needs to that call.
- Tell, do not dig: `budget.take()`, not `if budget.used >= budget.limit` in the caller.
- No getters and setters. A dataclass field is enough.

## Patterns in use

Use the existing one before you bring in another.

| Problem | Pattern | Example |
| --- | --- | --- |
| the use case must not know the technology | ports and adapters | `VectorIndex` -> `QdrantIndex` |
| several stores must succeed or fail together | unit of work | `IngestUnitOfWork` |
| rows in, domain objects out | repository | `PostgresDocuments` |
| same steps, different source | strategy | `SourceConnector` |
| choose an implementation by a name in data | registry (a dict) | `CONNECTORS`, `CHECKS`, `COMMANDS` |
| create and connect objects | composition root | `bootstrap.py` |
| one entrance to several use cases | facade | `RetrievalTools` |

A dict of functions replaces most factories and strategies. A function argument replaces most dependency injection.

## Before you add an abstraction

1. Which two real cases use it today? "Later we may need" is not a case. The exception is the edge of the process
   (database, network, model, clock), where the test fake is the second case.
2. Can the reader follow the main flow without opening it? If not, inline it.
3. Does it remove more lines than it adds, counting its tests?

If one answer is no, write the direct code. Two similar blocks may stay; at the third, extract what they share.

An option, flag or parameter follows the same rule: no caller passes a second value, no parameter.
