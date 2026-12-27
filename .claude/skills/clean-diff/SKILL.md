---
name: clean-diff
description: Review and clean your own change before a commit or pull request, so that a person can review it quickly. Use every time you finish writing code here, before git commit, when opening or updating a pull request, and when asked to clean up, simplify, remove dead code or review a diff.
---

# Clean diff

The first version solves the problem. This pass makes it reviewable. Do it on the whole diff, not from memory: leftovers
are what you no longer remember writing.

## 1. Look at what you changed

```
git status --short
git diff --stat origin/main
git diff origin/main
```

For every file: did the task need it? Undo formatting, renames and improvements it did not ask for.
For every new function, class, parameter, option and file: who uses it today? Nobody means delete it.

## 2. Make it smaller

Go through the diff once with each question.

- Is there already something in the repository that does this? Search by behaviour, not only by name.
- Can a branch, a layer, a flag or a conversion go away without changing a result?
- Is an error handled twice, or a value checked twice?
- Does each comment say something the code does not? Does any describe the change instead of the code?
- Is the same rule written in two places, such as Python and SQL, or code and docs?
- Do the tests fail when the behaviour breaks? Break it once and see.

Then compare with the leftovers list in the `code-conventions` skill.

## 3. Check

```
python scripts/check.py
```

Fix the cause. A silenced line needs its rule and its reason. If you cannot run something, say so; never write that it
passed. For a change to the database, build a scratch database and run the integration tests too.

## 4. Size

Aim for under 400 changed lines without tests, data and generated files, and one subject. Over that, split it, each part
working alone:

1. moves and renames, with no change in behaviour
2. domain rules and ports, with tests
3. adapters and wiring
4. commands and documents

Do not mix a move with a change: the reviewer cannot see the change.

## 5. Write the pull request for the person who reviews it

```markdown
<one or two sentences: what works now that did not before>

## How it works
<the main flow in 3 to 6 steps, with file names in the order to read them>

## Decisions
| Choice | Instead of | Why |

## Checked
<commands run and their results; what was not run, and why>

## Look closely at
<the 1 to 3 places where a mistake would hurt most>
```

Say plainly what is missing or uncertain. Someone who has read this description should be able to explain the change to
another person; if they could not, the description or the code is not finished.
