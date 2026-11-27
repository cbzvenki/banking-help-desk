import os

os.environ.setdefault("DEMO_NOW", "2026-11-20T15:42")   # the tests, like the evaluation, run on the incident logs' day

import pytest

from helpdesk.server import services


@pytest.fixture(autouse=True)
def engineer_on_duty():
    """Most tests expect a support engineer to be on duty, as in the demo; test_no_agent_on_duty_* clears this itself."""
    memory = services().memory
    memory.agent_seen("eng.pytest", "Pytest Engineer", True)
    yield
    memory.agents.pop("eng.pytest", None)
