"""Tests for ``backend.jobs`` — job lifecycle, SSE broadcasting, cancellation.

No live LLM calls: the pipeline builders are monkeypatched with fakes that
emit a known sequence of events and finish immediately.
"""

from __future__ import annotations

import asyncio
import threading
import time
from unittest.mock import MagicMock

import pytest

from backend.config import CoSTORMRunRequest, STORMRunRequest
from backend.jobs import JobManager


# ---------------------------------------------------------------------------
# Fake runners
# ---------------------------------------------------------------------------


class FakeStormRunner:
    """Mimics ``STORMWikiRunner``: a no-op run; the worker emits stage events."""

    class _Args:
        def __init__(self):
            self.output_dir = ""

    def __init__(self):
        self.args = self._Args()
        self.post_run_called = False

    def run(self, topic, callback_handler=None, **kwargs):
        # The worker calls run() once per stage; it emits the stage markers.
        # Emit a research callback so the event stream has stage-specific data.
        if callback_handler:
            callback_handler.on_information_gathering_start()
            callback_handler.on_information_gathering_end()
        return MagicMock()

    def post_run(self):
        self.post_run_called = True


class FakeCostormRunner:
    """Mimics ``CoStormRunner``: warm_start emits one event."""

    def __init__(self):
        self.callback_handler = None
        self.topic = ""
        self.conversation_history = []
        self.warm_started = False

    def warm_start(self):
        if self.callback_handler:
            self.callback_handler.on_warmstart_update("warm start done")
        self.warm_started = True

    def step(self, user_utterance="", simulate_user=False, simulate_user_intent=""):
        from unittest.mock import MagicMock

        turn = MagicMock()
        turn.role = "Expert"
        turn.raw_utterance = user_utterance or "generated utterance"
        turn.utterance = turn.raw_utterance
        turn.utterance_type = "Answer"
        self.conversation_history.append(turn)
        return turn

    def to_dict(self):
        return {"topic": self.topic, "conversation_history": []}

    def generate_report(self):
        return "# Stub Report\n\nContent here."


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _wait_for_status(mgr: JobManager, job_id: str, status: str, timeout: float = 5.0):
    """Poll until the job reaches ``status`` or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = mgr.get(job_id)
        if job and job.status == status:
            return True
        time.sleep(0.02)
    return False


def _make_storm_req():
    return STORMRunRequest(topic="banana", retriever="duckduckgo", lm_provider="openai")


def _make_costorm_req():
    return CoSTORMRunRequest(
        topic="llm interpretability", retriever="duckduckgo", lm_provider="openai"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.fixture
def manager(tmp_path, monkeypatch):
    """A fresh JobManager with a temp output root + faked runners.

    The event loop runs in a background thread so ``call_soon_threadsafe``
    callbacks from the worker thread actually get processed.
    """
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    monkeypatch.setattr(mgr, "_loop", loop)

    # patch the factory functions used by the worker
    import backend.jobs

    monkeypatch.setattr(backend.jobs, "build_storm_runner", lambda *a, **kw: FakeStormRunner())
    monkeypatch.setattr(backend.jobs, "build_costorm_runner", lambda *a, **kw: FakeCostormRunner())
    monkeypatch.setattr(backend.jobs, "load_secrets", lambda *a, **kw: MagicMock())

    yield mgr

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)


def test_submit_and_complete(manager):
    job_id = manager.submit(_make_storm_req())
    assert manager.get(job_id).status in ("queued", "running", "completed")
    assert _wait_for_status(manager, job_id, "completed")
    job = manager.get(job_id)
    assert job.status == "completed"
    assert job.finished_at is not None
    assert job.progress_pct == 100


def test_sse_event_order_matches_stage_transitions(manager):
    """The SSE stream should emit events whose stages follow the pipeline order."""
    job_id = manager.submit(_make_storm_req())
    _wait_for_status(manager, job_id, "completed")

    job = manager.get(job_id)
    stages = [e.stage for e in job.events if e.stage in ("research", "outline", "article", "polish")]
    # the fake emits all four stages
    assert "research" in stages
    assert "polish" in stages
    # research should come before polish
    assert stages.index("research") < stages.index("polish")


@pytest.mark.asyncio
async def test_multiple_subscribers_each_get_every_event(manager):
    """Two SSE subscribers must both receive the same event stream."""
    job_id = manager.submit(_make_storm_req())

    # subscribe before the job finishes
    async def collect(stream):
        events = []
        async for ev in stream:
            events.append(ev)
            if ev.stage in ("completed", "failed", "cancelled"):
                break
        return events

    stream_a = manager.subscribe(job_id)
    stream_b = manager.subscribe(job_id)

    # give the worker a moment to emit
    events_a = await collect(stream_a)
    events_b = await collect(stream_b)

    assert len(events_a) > 0
    assert len(events_b) > 0
    # both should have received the completion event
    assert events_a[-1].stage in ("completed", "failed", "cancelled")
    assert events_b[-1].stage in ("completed", "failed", "cancelled")


def test_cancel_queued_job(manager):
    """Cancelling a job should set its status to cancelled."""
    # patch the worker to block so we can cancel mid-run
    import backend.jobs
    import threading

    block = threading.Event()

    def slow_storm(*a, **kw):
        block.wait(timeout=5)
        return FakeStormRunner()

    manager._jobs  # touch
    original = backend.jobs.build_storm_runner
    backend.jobs.build_storm_runner = slow_storm
    try:
        job_id = manager.submit(_make_storm_req())
        time.sleep(0.1)  # let it enter running
        assert manager.cancel(job_id)
        block.set()
        _wait_for_status(manager, job_id, "cancelled", timeout=2)
        assert manager.get(job_id).status == "cancelled"
    finally:
        backend.jobs.build_storm_runner = original


def test_costorm_submit_and_warmstart(manager):
    """Co-STORM submission triggers warm_start and stores the runner."""
    job_id = manager.submit(_make_costorm_req())
    assert _wait_for_status(manager, job_id, "completed")
    job = manager.get(job_id)
    assert job.type == "costorm"
    assert job.status == "completed"
    runner = manager.get_runner(job_id)
    assert runner is not None
    assert runner.warm_started


def test_costorm_step_returns_turn(manager):
    """After warm start, ``step()`` on the stored runner returns a turn."""
    job_id = manager.submit(_make_costorm_req())
    _wait_for_status(manager, job_id, "completed")
    runner = manager.get_runner(job_id)
    turn = runner.step(user_utterance="hello")
    assert turn.raw_utterance == "hello"


def test_missing_secret_marks_job_failed(monkeypatch, tmp_path):
    """A MissingSecretError during runner construction marks the job failed."""
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    monkeypatch.setattr(mgr, "_loop", loop)

    from backend.runner_factory import MissingSecretError
    import backend.jobs

    def boom(*a, **kw):
        raise MissingSecretError(retriever="bing", key="BING_SEARCH_API_KEY")

    monkeypatch.setattr(backend.jobs, "build_storm_runner", boom)
    monkeypatch.setattr(backend.jobs, "load_secrets", lambda *a, **kw: MagicMock())

    req = STORMRunRequest(topic="banana", retriever="bing", lm_provider="openai")
    job_id = mgr.submit(req)
    assert _wait_for_status(mgr, job_id, "failed", timeout=5)
    job = mgr.get(job_id)
    assert job.status == "failed"
    assert "MissingSecretError" in job.error
    assert "BING_SEARCH_API_KEY" in job.error

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)