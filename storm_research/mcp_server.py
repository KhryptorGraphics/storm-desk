"""``storm-research-mcp`` — MCP server exposing the STORM research pipelines.

Two pipelines from Stanford's STORM (knowledge_storm):

* **STORM Wiki** — hands-off: perspective-guided research, outline, a cited Wikipedia-style article, polish.
* **Co-STORM** — interactive: a warm-started round table of AI experts you can steer turn by turn, a live
  knowledge-base mind map, and a written report.

Runs take minutes and execute in the background: start tools return a ``job_id`` at once; poll
``storm_run_status`` and then fetch the result.  Secrets come from ``STORM_SECRETS_PATH`` (a secrets.toml) and
the environment; values are never returned.

Backends: in-process by default (this server owns its runs; their files land in the web UI's runs folder).
With ``STORM_WEB_URL`` set, every call goes to that running STORM Web server instead.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP

from . import service as S
from .proxy import from_env

mcp = FastMCP("storm-research")


class LocalBackend:
    """In-process ``JobManager`` (service.py). Blocking calls run in a worker thread."""

    @staticmethod
    async def _call(fn, *a):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    async def list_providers(self):
        return S.list_providers()

    async def list_retrievers(self):
        return S.list_retrievers()

    async def check_secrets(self):
        return S.check_secrets()

    async def research_start(self, fields):
        return {"job_id": S.start_storm(fields), "status": "queued"}

    async def costorm_start(self, fields):
        return {"job_id": S.start_costorm(fields), "status": "queued"}

    async def run_status(self, job_id, last_events):
        return S.run_status(job_id, last_events)

    async def list_runs(self):
        return S.list_runs()

    async def cancel_run(self, job_id):
        return S.cancel_run(job_id)

    async def get_article(self, job_id, inline):
        return S.get_article(job_id, inline)

    async def costorm_step(self, job_id, user_utterance, simulate_user):
        return await self._call(S.costorm_step, job_id, user_utterance, simulate_user)

    async def costorm_report(self, job_id, inline):
        return await self._call(S.costorm_report, job_id, inline)

    async def costorm_mindmap(self, job_id, reorganize):
        return await self._call(S.costorm_mindmap, job_id, reorganize)


_backend = None


def get_backend():
    """The proxy backend when ``STORM_WEB_URL`` is set, else the in-process one."""
    global _backend
    if _backend is None:
        _backend = from_env() or LocalBackend()
    return _backend


def _common(topic: str, retriever: str, provider: str, models: Optional[Dict[str, str]],
            search_top_k: int, retrieve_top_k: int, max_thread_num: int) -> Dict[str, Any]:
    return {
        "topic": topic,
        "retriever": retriever,
        "lm_provider": provider,
        "lm_models": dict(models or {}),
        "search_top_k": search_top_k,
        "retrieve_top_k": retrieve_top_k,
        "max_thread_num": max_thread_num,
    }


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def storm_list_providers() -> List[Dict[str, Any]]:
    """List available LLM providers, their default model, and required key env var."""
    return await get_backend().list_providers()


@mcp.tool()
async def storm_list_retrievers() -> List[Dict[str, Any]]:
    """List available search retrievers and the secret keys each needs (duckduckgo needs none)."""
    return await get_backend().list_retrievers()


@mcp.tool()
async def storm_check_secrets() -> Dict[str, Any]:
    """Report which API keys are set vs missing (redacted — never returns values).

    Call this before starting a run to confirm the chosen provider/retriever can run:
    ``ready_providers`` and ``ready_retrievers`` list the ones whose keys are all present.
    """
    return await get_backend().check_secrets()


@mcp.tool()
async def storm_research_start(
    topic: str,
    retriever: str = "searxng",
    provider: str = "nvidia",
    models: Optional[Dict[str, str]] = None,
    search_top_k: int = 3,
    retrieve_top_k: int = 3,
    max_conv_turn: int = 3,
    max_perspective: int = 3,
    max_thread_num: int = 4,
    do_research: bool = True,
    do_generate_outline: bool = True,
    do_generate_article: bool = True,
    do_polish_article: bool = True,
) -> Dict[str, Any]:
    """Start a STORM Wiki run (batch cited-article generation). Returns instantly.

    ``models`` is an optional ``{role: model_name}`` map (roles: conv_simulator_lm, question_asker_lm,
    outline_gen_lm, article_gen_lm, article_polish_lm); unset roles use the provider's default model.
    Poll ``storm_run_status`` until ``completed`` (minutes), then ``storm_get_article``. Keep
    ``max_thread_num`` low on rate-limited providers (NVIDIA NIM answers HTTP 429 to bursts).
    """
    fields = _common(topic, retriever, provider, models, search_top_k, retrieve_top_k, max_thread_num)
    fields.update(max_conv_turn=max_conv_turn, max_perspective=max_perspective, do_research=do_research,
                  do_generate_outline=do_generate_outline, do_generate_article=do_generate_article,
                  do_polish_article=do_polish_article)
    return await get_backend().research_start(fields)


@mcp.tool()
async def storm_run_status(job_id: str, last_events: int = 10) -> Dict[str, Any]:
    """Poll a run: status, current_stage, progress_pct, topic, error, recent_events."""
    return await get_backend().run_status(job_id, last_events)


@mcp.tool()
async def storm_get_article(job_id: str, inline: bool = True) -> Dict[str, Any]:
    """Fetch a completed STORM Wiki article.

    Returns ``article_path`` + ``output_dir`` + ``citations`` always; the article
    ``article_markdown`` and ``outline`` are included inline unless ``inline=False``
    (use that for long articles and read the file instead).
    """
    return await get_backend().get_article(job_id, inline)


@mcp.tool()
async def storm_list_runs() -> List[Dict[str, Any]]:
    """List all runs in this server with their status and progress."""
    return await get_backend().list_runs()


@mcp.tool()
async def storm_cancel_run(job_id: str) -> Dict[str, Any]:
    """Cancel a queued/running job."""
    return await get_backend().cancel_run(job_id)


@mcp.tool()
async def storm_costorm_start(
    topic: str,
    retriever: str = "searxng",
    provider: str = "nvidia",
    models: Optional[Dict[str, str]] = None,
    search_top_k: int = 3,
    retrieve_top_k: int = 3,
    max_thread_num: int = 4,
    warmstart_max_num_experts: int = 3,
    warmstart_max_turn_per_experts: int = 2,
    max_num_round_table_experts: int = 2,
) -> Dict[str, Any]:
    """Start a Co-STORM interactive research session (with warm start).

    ``models`` is an optional ``{role: model_name}`` map (roles: question_answering_lm,
    discourse_manage_lm, utterance_polishing_lm, warmstart_outline_gen_lm, question_asking_lm,
    knowledge_base_lm). Needs an embedding model (ENCODER_API_TYPE / ENCODER_MODEL) for the knowledge base.
    Poll ``storm_run_status`` until ``completed`` (the warm start), then call ``storm_costorm_step``.
    """
    fields = _common(topic, retriever, provider, models, search_top_k, retrieve_top_k, max_thread_num)
    fields.update(warm_start_first=True, warmstart_max_num_experts=warmstart_max_num_experts,
                  warmstart_max_turn_per_experts=warmstart_max_turn_per_experts,
                  max_num_round_table_experts=max_num_round_table_experts)
    return await get_backend().costorm_start(fields)


@mcp.tool()
async def storm_costorm_step(job_id: str, user_utterance: str = "", simulate_user: bool = False) -> Dict[str, Any]:
    """Advance a Co-STORM session one turn.

    Empty ``user_utterance`` ⇒ the next AI agent (moderator/expert) speaks. Provide
    text to inject your own question/steer. Returns ``{role, utterance, utterance_type, ...}``.
    """
    return await get_backend().costorm_step(job_id, user_utterance, simulate_user)


@mcp.tool()
async def storm_costorm_report(job_id: str, inline: bool = True) -> Dict[str, Any]:
    """Generate the Co-STORM report from the current knowledge base.

    Writes ``report.md`` in the run's folder (in-process backend) and returns its path; the Markdown is
    included inline unless ``inline=False``.
    """
    return await get_backend().costorm_report(job_id, inline)


@mcp.tool()
async def storm_costorm_mindmap(job_id: str, reorganize: bool = False) -> Dict[str, Any]:
    """Return the Co-STORM knowledge-base mind-map tree (optionally reorganize first)."""
    return await get_backend().costorm_mindmap(job_id, reorganize)


def main():
    # Build the backend before stdio starts, so an import or configuration error surfaces at once.
    if isinstance(get_backend(), LocalBackend):
        S.get_manager()
    mcp.run()


if __name__ == "__main__":
    main()
