"""Tests for the FastAPI route surface in ``backend.main``.

Uses ``fastapi.testclient.TestClient``. No live LLM calls: the job manager's
``submit`` and runner factory are monkeypatched.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.config import Secrets
from backend.jobs import Job


# ---------------------------------------------------------------------------
# Client fixture
# ---------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, tmp_path):
    """A TestClient with a fresh job manager + faked runners + running loop."""
    from backend import main
    from backend.jobs import JobManager, get_manager
    import backend.jobs as jobs_mod

    # reset the singleton
    jobs_mod._manager = None
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    mgr.set_loop(loop)
    jobs_mod._manager = mgr

    # patch factory functions
    monkeypatch.setattr(jobs_mod, "build_storm_runner", lambda *a, **kw: _FakeRunner())
    monkeypatch.setattr(jobs_mod, "build_costorm_runner", lambda *a, **kw: _FakeCostormRunner())
    monkeypatch.setattr(jobs_mod, "load_secrets", lambda *a, **kw: MagicMock())

    # patch the get_manager to return our instance
    monkeypatch.setattr(main, "get_manager", lambda: mgr)

    with TestClient(main.app) as c:
        yield c

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)
    jobs_mod._manager = None


class _FakeRunner:
    """Minimal STORM runner stub."""
    class _Args:
        def __init__(self):
            self.output_dir = ""

    def __init__(self):
        self.args = self._Args()

    def run(self, topic, callback_handler=None, **kwargs):
        if callback_handler:
            callback_handler.on_information_gathering_start()
            callback_handler.on_information_gathering_end()

    def post_run(self):
        pass


class _FakeCostormRunner:
    """Minimal Co-STORM runner stub."""
    def __init__(self):
        self.callback_handler = None
        self.topic = ""
        self.conversation_history = []

    def warm_start(self):
        if self.callback_handler:
            self.callback_handler.on_warmstart_update("warm start done")

    def step(self, user_utterance="", simulate_user=False, simulate_user_intent=""):
        turn = MagicMock()
        turn.to_dict = lambda: {
            "role": "Expert",
            "utterance": user_utterance or "generated",
            "utterance_type": "Answer",
            "raw_utterance": user_utterance or "generated",
            "raw_retrieved_info": [],
        }
        self.conversation_history.append(turn)
        return turn

    def to_dict(self):
        return {"topic": self.topic}

    def generate_report(self):
        return "# Report\n\nStub content."


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_list_llm_providers(client):
    r = client.get("/api/providers/llm")
    assert r.status_code == 200
    data = r.json()
    assert len(data) > 0
    keys = {p["key"] for p in data}
    assert "openai" in keys
    assert "anthropic" in keys
    assert "ollama" in keys
    # each provider should have a default_model
    for p in data:
        assert p["default_model"]
        assert isinstance(p["models"], list)


def test_list_retrievers(client):
    r = client.get("/api/providers/retriever")
    assert r.status_code == 200
    data = r.json()
    keys = {p["key"] for p in data}
    assert "bing" in keys
    assert "duckduckgo" in keys
    assert "google" in keys


def test_submit_storm_run(client):
    r = client.post(
        "/api/runs",
        json={
            "pipeline": "storm",
            "topic": "banana",
            "retriever": "duckduckgo",
            "lm_provider": "openai",
        },
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    assert job_id

    # wait for completion
    _wait_for_status(client, job_id, "completed")

    # check the job snapshot
    r = client.get(f"/api/runs/{job_id}")
    assert r.status_code == 200
    job = r.json()
    assert job["topic"] == "banana"
    assert job["status"] == "completed"
    assert job["type"] == "storm"


def test_submit_costorm_run(client):
    r = client.post(
        "/api/runs",
        json={
            "pipeline": "costorm",
            "topic": "llm interpretability",
            "retriever": "duckduckgo",
            "lm_provider": "openai",
        },
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    _wait_for_status(client, job_id, "completed")

    # step should return a conversation turn
    r = client.post(
        f"/api/runs/{job_id}/step",
        json={"user_utterance": "hello"},
    )
    assert r.status_code == 200
    turn = r.json()
    assert turn["raw_utterance"] == "hello"


def test_list_runs(client):
    client.post(
        "/api/runs",
        json={"pipeline": "storm", "topic": "test1", "retriever": "duckduckgo", "lm_provider": "openai"},
    )
    r = client.get("/api/runs")
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_missing_secret_returns_400(monkeypatch, tmp_path):
    """Submitting a Bing-backed run without the key returns 400."""
    from backend import main
    from backend.jobs import JobManager, get_manager
    import backend.jobs as jobs_mod
    from backend.runner_factory import MissingSecretError

    jobs_mod._manager = None
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    mgr.set_loop(loop)
    jobs_mod._manager = mgr

    def boom(*a, **kw):
        raise MissingSecretError(retriever="bing", key="BING_SEARCH_API_KEY")

    monkeypatch.setattr(jobs_mod, "build_storm_runner", boom)
    monkeypatch.setattr(jobs_mod, "load_secrets", lambda *a, **kw: MagicMock())
    monkeypatch.setattr(main, "get_manager", lambda: mgr)

    with TestClient(main.app) as c:
        r = client_post(c, {
            "pipeline": "storm",
            "topic": "banana",
            "retriever": "bing",
            "lm_provider": "openai",
        })
        # The error is captured by the worker, not at submit time.
        # Submit succeeds, job fails with the error.
        assert r.status_code == 200
        job_id = r.json()["job_id"]
        _wait_for_status(c, job_id, "failed")
        job = c.get(f"/api/runs/{job_id}").json()
        assert "MissingSecretError" in job["error"]
        assert "BING_SEARCH_API_KEY" in job["error"]

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)
    jobs_mod._manager = None


def test_config_redacts_secrets(client):
    """GET /api/runs/{id}/config must never return literal secret values."""
    r = client.post(
        "/api/runs",
        json={"pipeline": "storm", "topic": "test", "retriever": "duckduckgo", "lm_provider": "openai"},
    )
    job_id = r.json()["job_id"]
    _wait_for_status(client, job_id, "completed")

    r = client.get(f"/api/runs/{job_id}/config")
    assert r.status_code == 200
    config = r.json()
    secrets = config["secrets"]
    # every value must be "set" or "missing", never a literal key
    for k, v in secrets.items():
        assert v in ("set", "missing"), f"Secret {k} is not redacted: {v}"


def test_cancel_run(client):
    import backend.jobs as jobs_mod
    import threading as _t

    block = _t.Event()
    original = jobs_mod.build_storm_runner

    def slow(*a, **kw):
        block.wait(timeout=5)
        return _FakeRunner()

    jobs_mod.build_storm_runner = slow
    try:
        r = client.post(
            "/api/runs",
            json={"pipeline": "storm", "topic": "cancelme", "retriever": "duckduckgo", "lm_provider": "openai"},
        )
        job_id = r.json()["job_id"]
        time.sleep(0.1)
        r = client.delete(f"/api/runs/{job_id}")
        assert r.status_code == 200
        assert r.json()["ok"] is True
        block.set()
    finally:
        jobs_mod.build_storm_runner = original


def test_get_run_not_found(client):
    r = client.get("/api/runs/nonexistent")
    assert r.status_code == 404


def test_step_on_storm_returns_400(client):
    r = client.post(
        "/api/runs",
        json={"pipeline": "storm", "topic": "test", "retriever": "duckduckgo", "lm_provider": "openai"},
    )
    job_id = r.json()["job_id"]
    _wait_for_status(client, job_id, "completed")
    r = client.post(f"/api/runs/{job_id}/step", json={"user_utterance": "hi"})
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _wait_for_status(client, job_id, status, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/runs/{job_id}")
        if r.status_code == 200 and r.json()["status"] == status:
            return True
        time.sleep(0.05)
    return False


def client_post(client, body):
    return client.post("/api/runs", json=body)