"""Close every TaskSandbox a test opened through ``helpers.make_job``: ``runner.execute`` closes its own in ``finally``, a bare job does not."""
from __future__ import annotations

import pytest

from tests.dev import helpers


@pytest.fixture(autouse=True)
def _close_make_job_sandboxes():
    yield
    while helpers.OPEN_SANDBOXES:
        helpers.OPEN_SANDBOXES.pop().close()
