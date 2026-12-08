"""One ledger line per iteration (``arail.dev-ledger/v1``) in ``lab/data/dev/ledger.jsonl``.

Integers and strings only, so a line can be digested the way a task record is. If a line cannot
be written the task stops: a run without its ledger line is not a run the owner can audit.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from arail.dev.canon import NotCanonical, digest_of
from arail.dev.slots import dev_data_dir
from arail.nucleus.evals.hash import canonical_json

SCHEMA = "arail.dev-ledger/v1"


class LedgerError(RuntimeError):
    pass


def ledger_path() -> Path:
    return dev_data_dir() / "ledger.jsonl"


def digest(line: dict) -> str:
    return digest_of(line)


def append(line: dict, path: Optional[Path] = None) -> str:
    """Append ``line`` and return its digest. Raises ``LedgerError`` on any write failure."""
    line = {"schema": SCHEMA, **line}
    path = path or ledger_path()
    try:
        digest_of(line)
        data = canonical_json(line).decode() + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, data.encode())
            os.fsync(fd)
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError, NotCanonical) as exc:
        raise LedgerError(f"cannot write the ledger line: {type(exc).__name__}: {exc}") from exc
    return digest(line)


def read_task(task_id: str, path: Optional[Path] = None) -> list[dict]:
    path = path or ledger_path()
    out = []
    if path.exists():
        for ln in path.read_text().splitlines():
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if rec.get("task_id") == task_id:
                out.append(rec)
    return out
