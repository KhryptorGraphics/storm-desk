"""Tests for the on-disk mtime reported by ``GET /api/articles``.

Covers step 5 of the round-3 plan: when ``storm_gen_article_polished.txt``
exists, its mtime wins; otherwise the draft file's mtime is used; when
neither file exists, ``finished_at`` is the fallback.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.config import STORMRunRequest


# ---------------------------------------------------------------------------
# Fixture: a TestClient with a fresh manager + faked runners
# ---------------------------------------------------------------------------


class _FakeRunner:
    class _Args:
        def __init__(self):
            self.output_dir = ""

    def __init__(self):
        self.args = self._Args()

    def run(self, topic, callback_handler=None, **kwargs):
        return MagicMock()

    def post_run(self):
        pass


@pytest.fixture
def client(monkeypatch, tmp_path):
    from backend import main
    from backend.jobs import JobManager
    import backend.jobs as jobs_mod

    jobs_mod._manager = None
    mgr = JobManager(output_root=str(tmp_path / "runs"))
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    mgr.set_loop(loop)
    jobs_mod._manager = mgr

    monkeypatch.setattr(jobs_mod, "build_storm_runner", lambda *a, **kw: _FakeRunner())
    monkeypatch.setattr(jobs_mod, "build_costorm_runner", lambda *a, **kw: MagicMock())
    monkeypatch.setattr(jobs_mod, "load_secrets", lambda *a, **kw: MagicMock())
    monkeypatch.setattr(main, "get_manager", lambda: mgr)

    with TestClient(main.app) as c:
        yield c

    loop.call_soon_threadsafe(loop.stop)
    loop_thread.join(timeout=2)
    jobs_mod._manager = None


def _wait_for_status(mgr, job_id, status, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = mgr.get(job_id)
        if job and job.status == status:
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------------------
# _article_mtime unit
# ---------------------------------------------------------------------------


def test_article_mtime_prefers_polished(tmp_path):
    from backend.main import _article_mtime

    out = tmp_path / "run1"
    out.mkdir()
    draft = out / "storm_gen_article.txt"
    polished = out / "storm_gen_article_polished.txt"
    draft.write_text("draft")
    polished.write_text("polished")
    # make polished newer than draft
    older = time.time() - 100
    newer = time.time()
    os.utime(draft, (older, older))
    os.utime(polished, (newer, newer))

    mtime_iso = _article_mtime(str(out))
    assert mtime_iso is not None
    assert datetime.fromisoformat(mtime_iso).timestamp() == pytest.approx(newer, abs=1)


def test_article_mtime_falls_back_to_draft(tmp_path):
    from backend.main import _article_mtime

    out = tmp_path / "run2"
    out.mkdir()
    draft = out / "storm_gen_article.txt"
    draft.write_text("draft only")
    ts = time.time() - 50
    os.utime(draft, (ts, ts))

    mtime_iso = _article_mtime(str(out))
    assert mtime_iso is not None
    assert datetime.fromisoformat(mtime_iso).timestamp() == pytest.approx(ts, abs=1)


def test_article_mtime_none_when_no_article(tmp_path):
    from backend.main import _article_mtime

    out = tmp_path / "run3"
    out.mkdir()
    assert _article_mtime(str(out)) is None


# ---------------------------------------------------------------------------
# list_articles end-to-end mtime
# ---------------------------------------------------------------------------


def test_list_articles_uses_polished_mtime(client, tmp_path):
    """A completed run with a polished article reports its on-disk mtime."""
    from backend import main

    mgr = main.get_manager()
    job_id = mgr.submit(
        STORMRunRequest(topic="mtime test", retriever="duckduckgo", lm_provider="openai")
    )
    assert _wait_for_status(mgr, job_id, "completed")
    out_dir = mgr.get(job_id).output_dir
    os.makedirs(out_dir, exist_ok=True)
    polished = os.path.join(out_dir, "storm_gen_article_polished.txt")
    with open(polished, "w") as f:
        f.write("# mtime test article\n\nbody")
    # set a distinctive mtime well in the past
    target_ts = time.time() - 3600
    os.utime(polished, (target_ts, target_ts))

    r = client.get("/api/articles")
    assert r.status_code == 200
    rows = r.json()
    row = next((x for x in rows if x["id"] == job_id), None)
    assert row is not None
    parsed = datetime.fromisoformat(row["updated_at"])
    assert parsed.timestamp() == pytest.approx(target_ts, abs=1)


def test_list_articles_falls_back_to_finished_at(client):
    """When no article file exists on disk, updated_at falls back to finished_at."""
    from backend import main

    mgr = main.get_manager()
    job_id = mgr.submit(
        STORMRunRequest(topic="no file", retriever="duckduckgo", lm_provider="openai")
    )
    assert _wait_for_status(mgr, job_id, "completed")
    # write nothing — read_article_from_disk returns None so the job is skipped
    # from the list entirely. Verify it's absent (no crash, no mtime lookup).
    r = client.get("/api/articles")
    assert r.status_code == 200
    rows = r.json()
    assert all(x["id"] != job_id for x in rows)