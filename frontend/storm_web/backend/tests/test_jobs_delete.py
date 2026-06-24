"""Tests for ``backend.jobs.JobManager.delete`` — the run-deletion path.

Covers: refuse to delete running/queued jobs, remove job from the in-memory
index, ``purge_files=True`` removes the on-disk ``output_dir``.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from unittest.mock import MagicMock

import pytest

from backend.config import STORMRunRequest
from backend.jobs import JobManager


# ---------------------------------------------------------------------------
# Fake runners (same shape as test_jobs.py — kept local so this file is standalone)
# ---------------------------------------------------------------------------


class FakeStormRunner:
    class _Args:
        def __init__(self):
            self.output_dir = ""

    def __init__(self):
        self.args = self._Args()
        self.post_run_called = False

    def run(self, topic, callback_handler=None, **kwargs):
        if callback_handler:
            callback_handler.on_information_gathering_start()
            callback_handler.on_information_gathering_end()
        return MagicMock()

    def post_run(self):
        self.post_run_called = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _wait_for_status(mgr: JobManager, job_id: str, status: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = mgr.get(job_id)
        if job and job.status == status:
            return True
        time.sleep(0.02)
    return False


def _make_storm_req():
    return STORMRunRequest(topic="banana", retriever="duckduckgo", lm_provider="openai")


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture
def manager(tmp_path, monkeypatch):
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    monkeypatch.setattr(mgr, "_loop", loop)

    import backend.jobs

    monkeypatch.setattr(backend.jobs, "build_storm_runner", lambda *a, **kw: FakeStormRunner())
    monkeypatch.setattr(backend.jobs, "build_costorm_runner", lambda *a, **kw: MagicMock())
    monkeypatch.setattr(backend.jobs, "load_secrets", lambda *a, **kw: MagicMock())

    yield mgr

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_delete_removes_completed_job(manager):
    job_id = manager.submit(_make_storm_req())
    assert _wait_for_status(manager, job_id, "completed")
    out_dir = manager.get(job_id).output_dir
    # the dir may or may not exist depending on the fake runner; create it so
    # we can assert purge semantics below
    os.makedirs(out_dir, exist_ok=True)

    assert manager.delete(job_id) is True
    assert manager.get(job_id) is None
    # all internal tracking dicts dropped
    assert job_id not in manager._subscribers
    assert job_id not in manager._runners
    assert job_id not in manager._threads
    assert job_id not in manager._cancel_flags


def test_delete_refuses_running_job(manager):
    job_id = manager.submit(_make_storm_req())
    # status is "queued" or "running" almost immediately
    job = manager.get(job_id)
    assert job.status in ("queued", "running", "completed")
    if job.status in ("queued", "running"):
        assert manager.delete(job_id) is False
        # job must still be present
        assert manager.get(job_id) is not None


def test_delete_purge_files_removes_directory(manager):
    job_id = manager.submit(_make_storm_req())
    assert _wait_for_status(manager, job_id, "completed")
    out_dir = manager.get(job_id).output_dir
    os.makedirs(out_dir, exist_ok=True)
    # drop a sentinel file so the dir is non-empty
    sentinel = os.path.join(out_dir, "storm_gen_article_polished.txt")
    with open(sentinel, "w") as f:
        f.write("# stub article")

    assert manager.delete(job_id, purge_files=True) is True
    assert not os.path.exists(out_dir)


def test_delete_without_purge_keeps_directory(manager):
    job_id = manager.submit(_make_storm_req())
    assert _wait_for_status(manager, job_id, "completed")
    out_dir = manager.get(job_id).output_dir
    os.makedirs(out_dir, exist_ok=True)

    assert manager.delete(job_id, purge_files=False) is True
    assert manager.get(job_id) is None
    # files untouched
    assert os.path.isdir(out_dir)


def test_delete_missing_job_returns_false(manager):
    assert manager.delete("does-not-exist") is False


def test_delete_purge_missing_dir_still_succeeds(manager):
    """purge_files=True on a job whose output_dir was already removed still
    reports the in-memory removal as success (rmtree is ignore_errors=True)."""
    job_id = manager.submit(_make_storm_req())
    assert _wait_for_status(manager, job_id, "completed")
    out_dir = manager.get(job_id).output_dir
    # don't create it — delete should still succeed
    assert manager.delete(job_id, purge_files=True) is True
    assert manager.get(job_id) is None
    assert not os.path.exists(out_dir)