"""In-process STORM / Co-STORM service on top of the STORM Web backend's ``JobManager``.

The backend (``frontend/storm_web/backend``) is a package named ``backend`` beside ``frontend/storm_web``;
it is imported from there, so the web server, this service and the MCP server share one implementation
(provider registry, secrets precedence, runner construction, run directories).

``JobManager`` hands worker-thread events to an asyncio loop.  Here that loop runs on a private daemon
thread, so the service works the same under the MCP server's event loop and in the blocking CLI.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = REPO_ROOT / "frontend" / "storm_web"
if str(WEB_ROOT) not in sys.path:
    sys.path.insert(0, str(WEB_ROOT))

from backend.config import (  # noqa: E402
    COSTORM_ROLES,
    LLM_PROVIDERS,
    RETRIEVERS,
    STORM_ROLES,
    CoSTORMRunRequest,
    STORMRunRequest,
    load_secrets,
)
from backend.jobs import JobManager  # noqa: E402
from backend.serializers import (  # noqa: E402
    find_article_dir,
    read_article_from_disk,
    serialize_conversation_turn,
    serialize_mindmap,
)

TERMINAL = ("completed", "failed", "cancelled")

_manager: Optional[JobManager] = None
_lock = threading.Lock()


def get_manager() -> JobManager:
    """The process-wide job manager, its event loop running on a daemon thread.

    Runs go to ``STORM_RUNS_DIR`` when set, else the web backend's ``frontend/storm_web/runs`` (the
    directory the web UI reads), so articles made here can be opened there.
    """
    global _manager
    with _lock:
        if _manager is None:
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="storm-research-loop", daemon=True).start()
            mgr = JobManager(output_root=os.environ.get("STORM_RUNS_DIR") or None)
            mgr.set_loop(loop)
            _manager = mgr
        return _manager


# ---------------------------------------------------------------------------
# Registries and secrets
# ---------------------------------------------------------------------------


def list_providers() -> List[Dict[str, Any]]:
    return [
        {
            "provider": key,
            "default_model": info["default_model"],
            "models": list(info["models"]),
            "key_env": info["key_env"],
            "auto_routing": (
                {"roles": info["fallback_roles"], "to": info["fallback_model"]} if info.get("fallback_roles") else None
            ),
        }
        for key, info in LLM_PROVIDERS.items()
    ]


def list_retrievers() -> List[Dict[str, Any]]:
    return [{"retriever": key, "class": info["class"], "keys": list(info["keys"])} for key, info in RETRIEVERS.items()]


def check_secrets() -> Dict[str, Any]:
    """Which keys are set (never their values), and which providers / retrievers can run now."""
    secrets = load_secrets()
    status = secrets.redacted()
    have = {k for k, v in status.items() if v == "set"}
    providers = [k for k, info in LLM_PROVIDERS.items() if not info["key_env"] or info["key_env"] in have]
    retrievers = [k for k, info in RETRIEVERS.items() if k != "vector" and all(x in have for x in info["keys"])]
    return {
        "secrets_path": os.environ.get("STORM_SECRETS_PATH") or str(WEB_ROOT / "backend" / "secrets.toml"),
        "keys": status,
        "ready_providers": providers,
        "ready_retrievers": retrievers,
    }


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def _job(job_id: str):
    job = get_manager().get(job_id)
    if job is None:
        raise KeyError(f"unknown job_id {job_id!r} (runs live in this server's memory; a restarted server only "
                       "keeps their files - storm_get_article still reads a finished STORM article from disk)")
    return job


def start_storm(fields: Dict[str, Any]) -> str:
    return get_manager().submit(STORMRunRequest(**fields))


def start_costorm(fields: Dict[str, Any]) -> str:
    return get_manager().submit(CoSTORMRunRequest(**fields))


def run_status(job_id: str, last_events: int = 10) -> Dict[str, Any]:
    d = _job(job_id).to_dict()
    events = d.pop("events")
    d["recent_events"] = events[-last_events:] if last_events > 0 else []
    return d


def list_runs() -> List[Dict[str, Any]]:
    return [
        {"id": j.id, "type": j.type, "topic": j.topic, "status": j.status, "progress_pct": j.progress_pct,
         "created_at": j.created_at}
        for j in get_manager().list_jobs()
    ]


def cancel_run(job_id: str) -> Dict[str, Any]:
    job = _job(job_id)
    ok = get_manager().cancel(job_id)
    return {"job_id": job_id, "cancelled": ok, "status": job.status}


def get_article(job_id: str, inline: bool = True) -> Dict[str, Any]:
    """A finished STORM Wiki article: paths and citations, plus the text and outline when ``inline``."""
    job = get_manager().get(job_id)
    output_dir = job.output_dir if job else os.path.join(get_manager().output_root, job_id)
    topic = job.topic if job else ""
    article = read_article_from_disk(output_dir, topic)
    if article is None:
        state = job.status if job else "unknown job"
        raise LookupError(f"no article yet for {job_id} ({state}); poll storm_run_status until 'completed'")
    article_dir = find_article_dir(output_dir)
    polished = os.path.join(article_dir, "storm_gen_article_polished.txt")
    out: Dict[str, Any] = {
        "job_id": job_id,
        "topic": topic or os.path.basename(article_dir).replace("_", " "),
        "output_dir": output_dir,
        "article_dir": article_dir,
        "article_path": polished if os.path.exists(polished) else os.path.join(article_dir, "storm_gen_article.txt"),
        "citations": article["references"],
    }
    if inline:
        out["article_markdown"] = article["body"]
        outline = os.path.join(article_dir, "storm_gen_outline.txt")
        if os.path.exists(outline):
            with open(outline, encoding="utf-8") as f:
                out["outline"] = f.read()
    return out


# ---------------------------------------------------------------------------
# Co-STORM
# ---------------------------------------------------------------------------


def _costorm_runner(job_id: str):
    job = _job(job_id)
    if job.type != "costorm":
        raise ValueError(f"{job_id} is a {job.type} run, not Co-STORM")
    runner = get_manager().get_runner(job_id)
    if runner is None or job.status != "completed":
        raise RuntimeError(f"Co-STORM session {job_id} is {job.status}; wait for the warm start to complete "
                           f"(storm_run_status) before stepping{': ' + job.error if job.error else ''}")
    return job, runner


def costorm_step(job_id: str, user_utterance: str = "", simulate_user: bool = False) -> Dict[str, Any]:
    _, runner = _costorm_runner(job_id)
    turn = runner.step(user_utterance=user_utterance, simulate_user=simulate_user)
    return serialize_conversation_turn(turn)


def costorm_report(job_id: str, inline: bool = True) -> Dict[str, Any]:
    job, runner = _costorm_runner(job_id)
    report = runner.generate_report()
    os.makedirs(job.output_dir, exist_ok=True)
    path = os.path.join(job.output_dir, "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(report)
    out: Dict[str, Any] = {"job_id": job_id, "report_path": path}
    if inline:
        out["report_markdown"] = report
    return out


def costorm_mindmap(job_id: str, reorganize: bool = False) -> Dict[str, Any]:
    _, runner = _costorm_runner(job_id)
    if reorganize:
        runner.knowledge_base.reorganize()
    return serialize_mindmap(runner.knowledge_base)


__all__ = [
    "COSTORM_ROLES", "STORM_ROLES", "TERMINAL", "cancel_run", "check_secrets", "costorm_mindmap", "costorm_report",
    "costorm_step", "get_article", "get_manager", "list_providers", "list_retrievers", "list_runs", "run_status",
    "start_costorm", "start_storm",
]
