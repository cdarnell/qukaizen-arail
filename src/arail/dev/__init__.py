"""``arailctl dev``: a local development agent (software-factory S1).

One task spec in, one branch plus a hashed task record out, worked on one local
model in its own worktree, ended only by an independent rerun of the task's
acceptance commands. See ``sprints/2026-12-01-software-factory/ARCHITECTURE.md``
and ``docs/dev-agent.md``.

S1 is local only: no frontier slot, no cloud backend, no provider key. The
agent never pushes and never merges; it has no write-git tool.
"""
SCHEMA_PREFIX = "arail.dev"
