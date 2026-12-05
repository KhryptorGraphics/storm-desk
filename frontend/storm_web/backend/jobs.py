"""In-process job manager with SSE broadcasting for the STORM Web backend.

The STORM / Co-STORM pipelines are synchronous, so each run executes in a
background thread. Progress events are pushed from the worker thread back to
the asyncio event loop via ``loop.call_soon_threadsafe`` and then distributed
to every SSE subscriber queue.

State is in-memory: restarting the backend forgets running jobs. Completed
runs survive on disk via the ``output_dir``.
"""

from __future__ import annotations

import asyncio
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional

from .config import (
    CoSTORMRunRequest,
    Secrets,
    STORMRunRequest,
    load_secrets,
)
from .runner_factory import (
    MissingSecretError,
    UnsupportedRetrieverError,
    build_costorm_runner,
    build_storm_runner,
)

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

JobStatus = str  # "queued" | "running" | "completed" | "failed" | "cancelled"


@dataclass
class JobEvent:
    ts: str
    stage: str
    message: str
    data: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {"ts": self.ts, "stage": self.stage, "message": self.message}
        if self.data is not None:
            d["data"] = self.data
        return d


@dataclass
class Job:
    id: str
    type: str
    status: JobStatus
    topic: str
    created_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    current_stage: str = ""
    progress_pct: int = 0
    events: List[JobEvent] = field(default_factory=list)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    output_dir: str = ""
    retriever: str = ""
    lm_provider: str = ""
    lm_models: Dict[str, str] = field(default_factory=dict)
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "topic": self.topic,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "current_stage": self.current_stage,
            "progress_pct": self.progress_pct,
            "events": [e.to_dict() for e in self.events],
            "result": self.result,
            "error": self.error,
            "output_dir": self.output_dir,
        }


# ---------------------------------------------------------------------------
# Stage -> progress mapping for STORM Wiki
# ---------------------------------------------------------------------------

_STORM_STAGES = ["research", "outline", "article", "polish"]


def _storm_progress(stage: str) -> int:
    if stage in _STORM_STAGES:
        return (_STORM_STAGES.index(stage) + 1) * 25
    return 0


# ---------------------------------------------------------------------------
# JobManager
# ---------------------------------------------------------------------------


class JobManager:
    """Singleton in-process job manager."""

    def __init__(self, output_root: Optional[str] = None):
        self._jobs: Dict[str, Job] = {}
        self._subscribers: Dict[str, List[asyncio.Queue]] = {}
        self._runners: Dict[str, Any] = {}  # live runner objects for step() calls
        self._threads: Dict[str, threading.Thread] = {}
        self._cancel_flags: Dict[str, threading.Event] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self.output_root = output_root or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs"
        )
        os.makedirs(self.output_root, exist_ok=True)

    # -- public API ---------------------------------------------------------

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            self._loop = asyncio.get_event_loop()
        return self._loop

    def list_jobs(self) -> List[Job]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def get_runner(self, job_id: str) -> Any:
        return self._runners.get(job_id)

    def submit(self, req: STORMRunRequest | CoSTORMRunRequest) -> str:
        """Create a job and start the worker thread. Returns the job id."""
        job_id = uuid.uuid4().hex[:12]
        now = _now()
        job = Job(
            id=job_id,
            type=req.pipeline,
            status="queued",
            topic=req.topic,
            created_at=now,
            output_dir=os.path.join(self.output_root, job_id),
            retriever=req.retriever,
            lm_provider=req.lm_provider,
            lm_models=dict(req.lm_models),
            params={
                k: v for k, v in req.model_dump().items()
                if k not in ("topic", "pipeline", "retriever", "lm_provider", "lm_models", "secrets")
            },
        )
        self._jobs[job_id] = job
        self._subscribers[job_id] = []
        cancel_event = threading.Event()
        self._cancel_flags[job_id] = cancel_event

        thread = threading.Thread(
            target=self._worker,
            args=(job_id, req, cancel_event),
            daemon=True,
            name=f"storm-worker-{job_id}",
        )
        self._threads[job_id] = thread
        thread.start()
        return job_id

    def cancel(self, job_id: str) -> bool:
        """Signal a queued/running job to cancel. Returns True if it was active."""
        flag = self._cancel_flags.get(job_id)
        job = self._jobs.get(job_id)
        if not flag or not job:
            return False
        if job.status in ("completed", "failed", "cancelled"):
            return False
        flag.set()
        # best-effort immediate status update
        self._set_status(job_id, "cancelled")
        return True

    def delete(self, job_id: str, purge_files: bool = False) -> bool:
        """Remove a terminal job from the in-memory index.

        Refuses to delete a queued/running job (returns ``False`` — the caller
        should ``cancel`` first). Optionally removes the on-disk
        ``output_dir``. Returns ``True`` if the job was removed from the index;
        the ``purge_files`` side-effect is best-effort — the caller can stat
        the output_dir afterwards to determine whether files were purged.
        Subscribers for the job are cleared so their queues can be GC'd; any
        live SSE iterator already checks ``job.status`` per iteration and
        will exit naturally once the job object is gone.
        """
        job = self._jobs.get(job_id)
        if not job:
            return False
        if job.status in ("queued", "running"):
            return False

        out_dir = job.output_dir
        # Drop in-memory state first so a concurrent SSE iterator stops.
        self._jobs.pop(job_id, None)
        self._subscribers.pop(job_id, None)
        self._runners.pop(job_id, None)
        self._threads.pop(job_id, None)
        self._cancel_flags.pop(job_id, None)

        if purge_files and out_dir:
            import shutil

            shutil.rmtree(out_dir, ignore_errors=True)
        return True

    def subscribe(self, job_id: str) -> AsyncIterator[JobEvent]:
        """Return an async iterator yielding JobEvents for ``job_id``."""
        queue: asyncio.Queue = asyncio.Queue()
        subscriber_loop = asyncio.get_running_loop()
        self._subscribers.setdefault(job_id, []).append((queue, subscriber_loop))
        return self._event_stream(job_id, queue)

    async def _event_stream(self, job_id: str, queue: asyncio.Queue) -> AsyncIterator[JobEvent]:
        job = self._jobs.get(job_id)
        # replay existing events first
        if job:
            for ev in job.events:
                yield ev
                if ev.stage in ("completed", "failed", "cancelled"):
                    return
        # then stream live events from the queue
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=30)
            except asyncio.TimeoutError:
                job = self._jobs.get(job_id)
                if job and job.status in ("completed", "failed", "cancelled"):
                    return
                continue
            yield ev
            # Only stop when we receive an explicit terminal-status event.
            if ev.stage in ("completed", "failed", "cancelled"):
                return

    def _remove_subscriber(self, job_id: str, queue: asyncio.Queue) -> None:
        """Remove a finished subscriber from the tracking list."""
        subs = self._subscribers.get(job_id, [])
        self._subscribers[job_id] = [s for s in subs if s[0] is not queue]

    # -- thread-safe event emission (called from worker thread) -------------

    def make_emitter(self, job_id: str):
        """Return a thread-safe ``emit(stage, message, data)`` callable."""

        def emit(stage: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
            ev = JobEvent(ts=_now(), stage=stage, message=message, data=data)
            self.loop.call_soon_threadsafe(self._emit_to_loop, job_id, ev)

        return emit

    def _emit_to_loop(self, job_id: str, ev: JobEvent) -> None:
        """Runs on the event loop: append + distribute to subscriber queues."""
        job = self._jobs.get(job_id)
        if job:
            job.events.append(ev)
            job.current_stage = ev.stage
            if job.type == "storm":
                pct = _storm_progress(ev.stage)
                if pct:
                    job.progress_pct = pct
            elif job.status == "running":
                job.progress_pct = min(90, job.progress_pct + 5)
        for q, sub_loop in self._subscribers.get(job_id, []):
            try:
                # Schedule the put on the subscriber's own event loop so the
                # get() coroutine wakes up correctly even when the emitter loop
                # differs from the subscriber's loop.
                sub_loop.call_soon_threadsafe(q.put_nowait, ev)
            except RuntimeError:
                # subscriber loop may be closed; skip
                pass

    def _set_status(self, job_id: str, status: JobStatus) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        job.status = status
        if status == "running":
            job.started_at = _now()
        elif status in ("completed", "failed", "cancelled"):
            job.finished_at = _now()
            if status == "completed":
                job.progress_pct = 100
        # push a synthetic event so subscribers wake up
        self._emit_to_loop(job_id, JobEvent(ts=_now(), stage=status, message=f"Status: {status}"))

    # -- worker thread ------------------------------------------------------

    def _worker(
        self,
        job_id: str,
        req: STORMRunRequest | CoSTORMRunRequest,
        cancel_event: threading.Event,
    ) -> None:
        """Runs in a background thread; builds + executes the pipeline."""
        try:
            self._set_status_on_thread(job_id, "running")
            secrets = load_secrets()
            emit = self.make_emitter(job_id)

            if cancel_event.is_set():
                return

            if isinstance(req, STORMRunRequest):
                self._run_storm(job_id, req, secrets, emit, cancel_event)
            else:
                self._run_costorm(job_id, req, secrets, emit, cancel_event)

            if not cancel_event.is_set():
                self._set_status_on_thread(job_id, "completed")
        except MissingSecretError as e:
            self._fail(job_id, f"MissingSecretError: retriever={e.retriever} key={e.key}")
        except UnsupportedRetrieverError as e:
            self._fail(job_id, f"UnsupportedRetrieverError: {e}")
        except Exception as e:  # noqa: BLE001
            self._fail(job_id, f"{type(e).__name__}: {e}")

    def _set_status_on_thread(self, job_id: str, status: JobStatus) -> None:
        """Thread-safe status update via the event loop."""
        self.loop.call_soon_threadsafe(self._set_status, job_id, status)

    def _fail(self, job_id: str, message: str) -> None:
        self.loop.call_soon_threadsafe(self._fail_on_loop, job_id, message)

    def _fail_on_loop(self, job_id: str, message: str) -> None:
        job = self._jobs.get(job_id)
        if job:
            job.error = message
            job.status = "failed"
            job.finished_at = _now()
            self._emit_to_loop(
                job_id, JobEvent(ts=_now(), stage="failed", message=message)
            )

    def _run_storm(
        self,
        job_id: str,
        req: STORMRunRequest,
        secrets: Secrets,
        emit,
        cancel_event: threading.Event,
    ) -> None:
        from .callbacks import StocCallbackHandler

        handler = StocCallbackHandler(emit)
        runner = build_storm_runner(req, secrets)
        runner.args.output_dir = self._jobs[job_id].output_dir
        # keep a reference for article retrieval
        self._runners[job_id] = runner

        if cancel_event.is_set():
            return

        # Emit explicit stage markers so the SSE stream always has all 4
        # stages even when the underlying callback surface is sparse.
        stages_to_run = []
        if req.do_research:
            stages_to_run.append("research")
        if req.do_generate_outline:
            stages_to_run.append("outline")
        if req.do_generate_article:
            stages_to_run.append("article")
        if req.do_polish_article:
            stages_to_run.append("polish")

        for i, stage in enumerate(stages_to_run):
            if cancel_event.is_set():
                return
            if stage == "article":
                _require_sources(runner, req.retriever)
            emit(stage, f"Starting {stage} stage…", None)
            runner.run(
                topic=req.topic,
                do_research=(stage == "research"),
                do_generate_outline=(stage == "outline"),
                do_generate_article=(stage == "article"),
                do_polish_article=(stage == "polish"),
                remove_duplicate=req.remove_duplicate,
                callback_handler=handler,
            )
            emit(stage, f"{stage.capitalize()} stage complete", None)
        runner.post_run()

    def _run_costorm(
        self,
        job_id: str,
        req: CoSTORMRunRequest,
        secrets: Secrets,
        emit,
        cancel_event: threading.Event,
    ) -> None:
        from .callbacks import StocCallbackHandler

        handler = StocCallbackHandler(emit)
        runner = build_costorm_runner(req, secrets)
        runner.callback_handler = handler
        self._runners[job_id] = runner

        if cancel_event.is_set():
            return

        if req.warm_start_first:
            emit("warmstart", "Starting warm start…", None)
            runner.warm_start()
            emit("warmstart", "Warm start complete", None)

        # Store a snapshot for persistence
        import json

        out_dir = self._jobs[job_id].output_dir
        os.makedirs(out_dir, exist_ok=True)
        try:
            snapshot = runner.to_dict()
            with open(os.path.join(out_dir, "runner_state.json"), "w") as f:
                json.dump(snapshot, f, default=str)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _require_sources(runner, retriever: str) -> None:
    """Stop before the article stage when the research stage collected no sources.

    STORM cannot write a cited article without sources: its article stage then
    fails deep in sklearn ("Expected 2D array, got 1D array instead: array=[]").
    An empty ``raw_search_results.json`` means every search returned nothing,
    usually because the retriever's upstream engines were throttling.
    """
    import json

    path = os.path.join(getattr(runner, "article_output_dir", ""), "raw_search_results.json")
    try:
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return  # no research output on disk (research skipped): let STORM decide
    if not found:
        raise RuntimeError(
            f"NoSources: every search through retriever '{retriever}' returned no results, "
            "so there is nothing to cite. Retry in a few minutes (search engines may be "
            "rate-limiting) or start the run with another retriever (searxng, tavily)."
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Module-level singleton
_manager: Optional[JobManager] = None


def get_manager() -> JobManager:
    global _manager
    if _manager is None:
        _manager = JobManager()
    return _manager