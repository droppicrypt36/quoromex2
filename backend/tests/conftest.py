"""Shared fixtures. Each test session gets its own throwaway database."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMPDIR = tempfile.mkdtemp(prefix="quoromex-tests-")
os.environ.setdefault("QUOROMEX_DATABASE_URL", f"sqlite:///{Path(_TMPDIR) / 'test.db'}")
os.environ.setdefault("QUOROMEX_LOG_LEVEL", "WARNING")


@pytest.fixture(scope="session")
def engine_canonical():
    from quoromex.biosim.catalog import build_canonical

    return build_canonical()


@pytest.fixture(scope="session")
def baseline_conditions() -> dict[str, float]:
    return {"N": 0.01, "S": 0.0, "V": 0.0}


@pytest.fixture(scope="session")
def api_client():
    from fastapi.testclient import TestClient

    from quoromex.main import create_app

    with TestClient(create_app()) as client:
        yield client
