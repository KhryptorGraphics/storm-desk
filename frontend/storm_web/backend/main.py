"""STORM Web backend — FastAPI application.

Full route surface:
  - /api/health
  - /api/providers/llm
  - /api/providers/retriever
  - /api/runs (POST, GET)
  - /api/runs/{job_id} (GET, DELETE)
  - /api/runs/{job_id}/events (SSE)
  - /api/runs/{job_id}/step (POST, Co-STORM only)
  - /api/runs/{job_id}/article (GET)
  - /api/runs/{job_id}/mindmap (GET, Co-STORM)
  - /api/runs/{job_id}/report (GET, Co-STORM)
  - /api/runs/{job_id}/config (GET)
  - /api/articles (GET)
  - /api/articles/{job_id} (GET)
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from sse_starlette.sse import EventSourceResponse

from .config import (
    ALL_SECRET_KEYS,
    CoSTORMRunRequest,
    LLM_PROVIDERS,
    RETRIEVERS,
    RunConfigView,
    STORMRunRequest,
    delete_secret,
    load_secrets,
    save_secrets,
)
from .jobs import get_manager
from .runner_factory import MissingSecretError, UnsupportedRetrieverError
from .serializers import (
    find_article_dir,
    read_article_from_disk,
    serialize_mindmap,
)
app = FastAPI(title="STORM Web API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _startup():
    get_manager().set_loop(asyncio.get_running_loop())


# ---------------------------------------------------------------------------
# Health + providers
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/providers/llm")
def list_llm_providers():
    out = []
    for key, info in LLM_PROVIDERS.items():
        default = info["default_model"]
        full_default = default if default.startswith(info["prefix"]) else info["prefix"] + default
        out.append(
            {
                "key": key,
                "default_model": full_default,
                "models": [
                    m if m.startswith(info["prefix"]) else info["prefix"] + m
                    for m in info["models"]
                ],
                "requires_key": bool(info["key_env"]),
                "key_field": info.get("key_field"),
                "key_env": info.get("key_env"),
            }
        )
    return out


@app.get("/api/providers/retriever")
def list_retrievers():
    return [
        {"key": k, "class": v["class"], "keys": v["keys"]}
        for k, v in RETRIEVERS.items()
    ]


# ---------------------------------------------------------------------------
# Secrets management
# ---------------------------------------------------------------------------


@app.get("/api/secrets/redacted")
def get_secrets_redacted():
    """Return ``{key: "set" | "missing"}`` for every known secret — never values."""
    return load_secrets().redacted()


@app.put("/api/secrets")
async def put_secrets(req: Request):
    """Persist per-key values to secrets.toml. Empty/null values are no-ops.

    The response never echoes the values back; it only reports which keys were
    considered for saving.
    """
    body = await req.json()
    values = body.get("values", {}) or {}
    try:
        save_secrets(values)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "saved": sorted(k for k, v in values.items() if isinstance(v, str) and v.strip())}


@app.delete("/api/secrets/{key}")
def delete_secret_route(key: str):
    """Remove a single key from secrets.toml. Returns 404 if the key was absent."""
    try:
        removed = delete_secret(key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not removed:
        raise HTTPException(status_code=404, detail=f"Key not present: {key}")
    return {"ok": True, "key": key}


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


@app.post("/api/runs")
async def submit_run(req: Request):
    """Submit a new run. Body is a STORMRunRequest or CoSTORMRunRequest."""
    body = await req.json()
    pipeline = body.get("pipeline", "storm")
    try:
        if pipeline == "costorm":
            parsed = CoSTORMRunRequest(**body)
        else:
            parsed = STORMRunRequest(**body)
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))

    try:
        job_id = get_manager().submit(parsed)
    except (MissingSecretError, UnsupportedRetrieverError) as e:
        raise HTTPException(status_code=400, detail=_secret_error(e))

    return {"job_id": job_id}


@app.get("/api/runs")
def list_runs():
    return [j.to_dict() for j in get_manager().list_jobs()]


@app.get("/api/runs/{job_id}")
def get_run(job_id: str, last_events: int = 50):
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    d = job.to_dict()
    d["events"] = d["events"][-last_events:]
    return d


@app.delete("/api/runs/{job_id}")
def cancel_or_delete_run(job_id: str, purge_files: bool = False):
    """Cancel a queued/running job, or delete a terminal one.

    ``purge_files=True`` also removes the on-disk ``output_dir``. The in-memory
    job is always removed for terminal jobs; returns ``purged: false`` if the
    directory could not be removed so the UI can show a soft warning.
    """
    mgr = get_manager()
    job = mgr.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Active jobs: cancel only.
    if job.status in ("queued", "running"):
        ok = mgr.cancel(job_id)
        return {"ok": ok, "cancelled": ok, "purged": False}

    # Terminal jobs: delete from index + optionally purge files.
    out_dir = job.output_dir
    removed = mgr.delete(job_id, purge_files=bool(purge_files))
    purged = False
    if purge_files and out_dir:
        purged = removed and not Path(out_dir).exists()
    return {"ok": removed, "cancelled": False, "purged": purged}


@app.get("/api/runs/{job_id}/events")
async def run_events(job_id: str):
    """SSE stream of JobEvents until the job reaches a terminal status."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    manager = get_manager()
    stream = manager.subscribe(job_id)

    async def event_generator():
        try:
            async for ev in stream:
                yield {"data": json.dumps(ev.to_dict())}
        except asyncio.CancelledError:
            pass

    return EventSourceResponse(event_generator())


@app.get("/api/runs/{job_id}/log")
def get_run_log(job_id: str):
    """Return the full in-memory event list for a run as JSON.

    The SSE stream (``/api/runs/{job_id}/events``) is for live tailing; this
    route is for paginated inspection of the complete history.
    """
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return [e.to_dict() for e in job.events]


@app.post("/api/runs/{job_id}/step")
async def step_costorm(job_id: str, req: Request):
    """Co-STORM only: advance the discourse by one turn."""
    body = await req.json()
    user_utterance = body.get("user_utterance", "")
    simulate_user = body.get("simulate_user", False)
    simulate_user_intent = body.get("simulate_user_intent", "")

    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Step is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available (job not started or failed)")

    loop = asyncio.get_running_loop()
    try:
        turn = await loop.run_in_executor(
            None,
            lambda: runner.step(
                user_utterance=user_utterance,
                simulate_user=simulate_user,
                simulate_user_intent=simulate_user_intent,
            ),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    from .serializers import serialize_conversation_turn

    return serialize_conversation_turn(turn)


@app.get("/api/runs/{job_id}/article")
async def get_article(job_id: str):
    """Return the latest article text + references."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    article = read_article_from_disk(job.output_dir, job.topic)
    if article:
        return article

    raise HTTPException(status_code=404, detail="Article not ready yet")


@app.get("/api/runs/{job_id}/mindmap")
async def get_mindmap(job_id: str):
    """Co-STORM only: return the knowledge-base tree."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Mind map is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()

    def _serialize():
        return serialize_mindmap(runner.knowledge_base)

    try:
        return await loop.run_in_executor(None, _serialize)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{job_id}/report")
async def get_report(job_id: str):
    """Co-STORM only: trigger ``generate_report()`` and return the Markdown."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Report is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()
    try:
        report = await loop.run_in_executor(None, runner.generate_report)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/runs/{job_id}/conversation")
async def get_conversation(job_id: str):
    """Co-STORM only: return the conversation history."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Conversation is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()

    def _serialize():
        return [serialize_conversation_turn(turn) for turn in runner.conversation_history]

    try:
        return await loop.run_in_executor(None, _serialize)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{job_id}/experts")
async def get_experts(job_id: str):
    """Co-STORM only: return the expert list."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Experts is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()

    def _serialize():
        return runner.discourse_manager.serialize_experts()

    try:
        return await loop.run_in_executor(None, _serialize)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/runs/{job_id}/knowledge-base/summary")
async def get_knowledge_base_summary(job_id: str):
    """Co-STORM only: return the knowledge base summary."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Knowledge base summary is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()

    def _serialize():
        return {"summary": runner.knowledge_base.get_knowledge_base_summary()}

    try:
        return await loop.run_in_executor(None, _serialize)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/runs/{job_id}/knowledge-base/reorganize")
async def reorganize_knowledge_base(job_id: str):
    """Co-STORM only: reorganize the knowledge base."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "costorm":
        raise HTTPException(status_code=400, detail="Knowledge base reorganize is only for Co-STORM runs")

    runner = get_manager().get_runner(job_id)
    if not runner:
        raise HTTPException(status_code=409, detail="Runner not available")

    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(None, runner.knowledge_base.reorganize)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/runs/{job_id}/documents")
async def upload_documents(job_id: str, files: list[UploadFile] = File(...)):
    """Upload documents for VectorRM."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    docs_dir = Path(job.output_dir) / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)

    uploaded = []
    for f in files:
        if not f.filename:
            continue
        dest = docs_dir / f.filename
        content = await f.read()
        if len(content) > 50 * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"File {f.filename} exceeds 50MB limit")
        dest.write_bytes(content)
        uploaded.append(f.filename)

    if not uploaded:
        raise HTTPException(status_code=400, detail="No files uploaded")

    return {"uploaded": uploaded, "output_dir": str(docs_dir)}


@app.get("/api/runs/{job_id}/documents")
def list_documents(job_id: str):
    """List uploaded documents."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    docs_dir = Path(job.output_dir) / "documents"
    if not docs_dir.exists():
        return {"files": []}

    files = []
    for f in sorted(docs_dir.iterdir()):
        if f.is_file():
            files.append({
                "name": f.name,
                "size": f.stat().st_size,
                "mtime": f.stat().st_mtime,
            })

    return {"files": files}


@app.get("/api/runs/{job_id}/artifacts")
def list_artifacts(job_id: str):
    """List run artifacts in the output directory."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    output_dir = Path(job.output_dir)
    if not output_dir.exists():
        return {"files": []}

    files = []
    for root, dirs, filenames in os.walk(output_dir):
        # Skip the documents subfolder (surfaced separately)
        if "documents" in dirs:
            dirs.remove("documents")
        for fname in filenames:
            fpath = Path(root) / fname
            rel = fpath.relative_to(output_dir)
            files.append({
                "path": str(rel),
                "size": fpath.stat().st_size,
                "mtime": fpath.stat().st_mtime,
            })

    return {"files": files}


@app.get("/api/runs/{job_id}/artifacts/{file_path:path}")
def download_artifact(job_id: str, file_path: str):
    """Download a specific artifact file."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if ".." in file_path:
        raise HTTPException(status_code=403, detail="Path traversal not allowed")

    output_dir = Path(job.output_dir).resolve()
    target = (output_dir / file_path).resolve()

    if not str(target).startswith(str(output_dir)):
        raise HTTPException(status_code=403, detail="Path traversal not allowed")

    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    from fastapi.responses import FileResponse
    return FileResponse(
        str(target),
        filename=target.name,
        headers={"Content-Disposition": f"attachment; filename={target.name}"},
    )

@app.get("/api/runs/{job_id}/config")
def get_run_config(job_id: str):
    """Return the effective config (keys redacted) used for the run."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # load secrets to show set/missing status
    from .config import load_secrets

    secrets = load_secrets()
    return RunConfigView(
        pipeline=job.type,
        topic=job.topic,
        retriever=job.retriever,
        lm_provider=job.lm_provider,
        lm_models=job.lm_models,
        secrets=secrets.redacted(),
        params=job.params,
    )


# ---------------------------------------------------------------------------
# Articles
# ---------------------------------------------------------------------------


@app.get("/api/articles")
def list_articles():
    """List all completed runs that have articles.

    ``updated_at`` reflects the real on-disk mtime of the polished article
    file (falling back to the draft, then ``finished_at``). This matches what
    a user sees when they ``stat`` the file.
    """
    mgr = get_manager()
    out = []
    for job in mgr.list_jobs():
        if job.status != "completed":
            continue
        article = read_article_from_disk(job.output_dir, job.topic)
        if article:
            out.append(
                {
                    "id": job.id,
                    "topic": job.topic,
                    "pipeline": job.type,
                    "updated_at": _article_mtime(job.output_dir) or job.finished_at or job.created_at,
                }
            )
    return out


@app.get("/api/articles/{job_id}")
def get_article_by_id(job_id: str):
    """Return the article for any completed run."""
    job = get_manager().get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    article = read_article_from_disk(job.output_dir, job.topic)
    if not article:
        raise HTTPException(status_code=404, detail="Article not ready")
    return article


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _article_mtime(output_dir: str) -> Optional[str]:
    """Return the ISO mtime of the polished/draft article file, or ``None``.

    Mirrors :func:`read_article_from_disk`'s file preference (polished first,
    then draft) so the timestamp tracks the file the user actually sees.
    """
    article_dir = find_article_dir(output_dir)
    for fname in ("storm_gen_article_polished.txt", "storm_gen_article.txt"):
        p = Path(article_dir) / fname
        if p.exists():
            return datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()
    return None


def _secret_error(e: Exception) -> Dict[str, Any]:
    if isinstance(e, MissingSecretError):
        return {
            "error": "MissingSecretError",
            "retriever": e.retriever,
            "key": e.key,
        }
    if isinstance(e, UnsupportedRetrieverError):
        return {"error": "UnsupportedRetrieverError", "retriever": str(e)}
    return {"error": str(e)}


# ---------------------------------------------------------------------------
# Static SPA (mounted last so API routes win)
# ---------------------------------------------------------------------------

_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class _SPAStaticFiles(StaticFiles):
    """The built SPA with history-API fallback: a client route (no file
    extension, not under ``/api``) serves ``index.html``, so reloading or opening
    ``/runs/<id>`` or ``/settings`` loads the app instead of a 404. Missing files
    (``/assets/x.js``) and unknown API paths still answer 404."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            last = path.rsplit("/", 1)[-1]
            if e.status_code != 404 or path == "api" or path.startswith("api/") or "." in last:
                raise
            return await super().get_response("index.html", scope)


def _mount_static() -> None:
    if _FRONTEND_DIST.exists():
        app.mount("/", _SPAStaticFiles(directory=str(_FRONTEND_DIST), html=True), name="spa")


_mount_static()