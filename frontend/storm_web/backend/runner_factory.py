"""Factory that builds ``STORMWikiRunner`` / ``CoStormRunner`` from a request.

The factory is the single place that knows how to turn a UI request + a
:class:`~backend.config.Secrets` blob into the concrete runner objects used by
the ``knowledge_storm`` library. It reuses the existing retriever classes in
``knowledge_storm.rm`` and ``LitellmModel`` from ``knowledge_storm.lm`` — no new
retrieval or LM implementations are created here.
"""

from __future__ import annotations

import functools
import json
import os
import urllib.request
from typing import Any, Dict, List, Optional

from .config import (
    COSTORM_ROLES,
    LLM_PROVIDERS,
    RETRIEVERS,
    STORM_ROLES,
    CoSTORMRunRequest,
    Secrets,
    STORMRunRequest,
)


class MissingSecretError(Exception):
    """Raised when a retriever or LLM is selected without its required key."""

    def __init__(self, retriever: Optional[str], key: str):
        self.retriever = retriever
        self.key = key
        super().__init__(f"Missing required secret: {key}")


class UnsupportedRetrieverError(Exception):
    """Raised when the retriever key is not in the registry."""


class UnsupportedProviderError(Exception):
    """Raised when the LLM provider key is not in the registry."""


# ---------------------------------------------------------------------------
# Secret resolution
# ---------------------------------------------------------------------------


def _merge_secrets(base: Secrets, per_request: Dict[str, str]) -> Secrets:
    """Overlay per-request secrets onto the base secrets model.

    Only string values that are non-empty after stripping are applied. A
    ``None`` or empty value coming from the wire must never wipe a
    previously-saved key — the load-bearing guard for accidental secret loss.
    """
    merged = base.model_dump()
    for k, v in per_request.items():
        if isinstance(v, str) and v.strip() and k in merged:
            merged[k] = v
    return Secrets(**merged)


def _apply_to_env(secrets: Secrets) -> None:
    """Push non-None secrets into ``os.environ`` so library code can read them."""
    for k, v in secrets.to_env().items():
        os.environ.setdefault(k, v)
        # setdefault avoids clobbering an explicit env override; but library
        # code checks os.environ directly so we also overwrite when the value
        # came from per-request. Use plain assignment to guarantee presence.
        os.environ[k] = v
    # litellm's nvidia_nim provider (chat and the Co-STORM encoder's
    # embeddings) reads NVIDIA_NIM_API_KEY; the registry calls it NVIDIA_API_KEY.
    if secrets.NVIDIA_API_KEY and not os.environ.get("NVIDIA_NIM_API_KEY"):
        os.environ["NVIDIA_NIM_API_KEY"] = secrets.NVIDIA_API_KEY


def _get_secret(secrets: Secrets, key: str) -> Optional[str]:
    return getattr(secrets, key, None) or os.environ.get(key)


# ---------------------------------------------------------------------------
# LLM construction
# ---------------------------------------------------------------------------


def _litellm_model_name(provider_key: str, model: str) -> str:
    info = LLM_PROVIDERS[provider_key]
    prefix = info["prefix"]
    return model if model.startswith(prefix) else prefix + model


def _build_lm(provider_key: str, model_override: Optional[str], secrets: Secrets) -> Any:
    """Construct a ``LitellmModel`` for the given provider."""
    from knowledge_storm.lm import LitellmModel

    if provider_key not in LLM_PROVIDERS:
        raise UnsupportedProviderError(provider_key)

    info = LLM_PROVIDERS[provider_key]
    model = model_override or info["default_model"]
    full_model = _litellm_model_name(provider_key, model)

    kwargs: Dict[str, Any] = {}
    key_env = info["key_env"]
    if key_env:
        api_key = _get_secret(secrets, key_env)
        if not api_key:
            raise MissingSecretError(retriever=None, key=key_env)
        kwargs["api_key"] = api_key

    # provider-specific extras
    if provider_key == "ollama":
        base = _get_secret(secrets, "OLLAMA_API_BASE")
        if base:
            kwargs["api_base"] = base
        kwargs["timeout"] = 300
        kwargs["max_tokens"] = 4000
    elif provider_key == "azure":
        base = _get_secret(secrets, "AZURE_API_BASE")
        ver = _get_secret(secrets, "AZURE_API_VERSION")
        if base:
            kwargs["api_base"] = base
        if ver:
            kwargs["api_version"] = ver
        kwargs["model_type"] = "chat"
    elif provider_key == "nvidia":
        base = info.get("api_base")
        if base:
            kwargs["api_base"] = base
        kwargs["model_type"] = "chat"
        timeout = info.get("timeout")
        if timeout:
            kwargs["timeout"] = timeout
        kwargs["num_retries"] = 2
        # NIM's catalog models reason before answering, and the reasoning counts
        # against max_tokens: at 2000 the lead section spent every token thinking.
        kwargs["max_tokens"] = 8192

    return LitellmModel(model=full_model, **kwargs)


@functools.lru_cache(maxsize=8)
def _ollama_has_model(api_base: str, model: str) -> bool:
    """True when the Ollama server at ``api_base`` lists ``model`` (``name:tag``).

    Read once per process (``/api/tags``, 3 s timeout); an unreachable server
    counts as "no".
    """
    try:
        with urllib.request.urlopen(api_base.rstrip("/") + "/api/tags", timeout=3) as r:
            names = {m.get("name") for m in json.load(r).get("models", [])}
    except (OSError, ValueError):
        return False
    want = model if ":" in model else model + ":latest"
    return want in names


def _get_fallback_override(provider_key: str, role: str, secrets: Secrets) -> Optional[str]:
    """If the provider has auto-routing config and the role is a fallback role,
    return (fallback_provider, fallback_model) if the fallback is available:
    its key is set, and for Ollama the model is pulled on the server."""
    info = LLM_PROVIDERS.get(provider_key, {})
    fallback_roles = info.get("fallback_roles", [])
    if role not in fallback_roles:
        return None
    fb_provider = info.get("fallback_provider")
    fb_model = info.get("fallback_model")
    if not fb_provider or not fb_model:
        return None
    fb_info = LLM_PROVIDERS.get(fb_provider, {})
    fb_key_env = fb_info.get("key_env")
    if fb_key_env and not _get_secret(secrets, fb_key_env):
        return None  # fallback key not available, can't auto-route
    if fb_provider == "ollama":
        base = _get_secret(secrets, "OLLAMA_API_BASE") or "http://localhost:11434"
        if not _ollama_has_model(base, fb_model.removeprefix(fb_info.get("prefix", ""))):
            return None  # model not pulled: keep the role on the selected provider
    return (fb_provider, fb_model)


def _build_storm_lm_configs(req: STORMRunRequest, secrets: Secrets):
    from knowledge_storm.storm_wiki.engine import STORMWikiLMConfigs

    cfg = STORMWikiLMConfigs()
    for role in STORM_ROLES:
        override = req.lm_models.get(role)
        provider = req.lm_provider
        if not override:
            fb = _get_fallback_override(provider, role, secrets)
            if fb:
                provider, override = fb
        lm = _build_lm(provider, override, secrets)
        setter = getattr(cfg, f"set_{role}")
        setter(lm)
    return cfg

def _build_costorm_lm_configs(req: CoSTORMRunRequest, secrets: Secrets):
    from knowledge_storm.collaborative_storm.engine import CollaborativeStormLMConfigs

    cfg = CollaborativeStormLMConfigs()
    for role in COSTORM_ROLES:
        override = req.lm_models.get(role)
        provider = req.lm_provider
        if not override:
            fb = _get_fallback_override(provider, role, secrets)
            if fb:
                provider, override = fb
        lm = _build_lm(provider, override, secrets)
        setter = getattr(cfg, f"set_{role}")
        setter(lm)
    return cfg


# ---------------------------------------------------------------------------
# Retriever construction
# ---------------------------------------------------------------------------


def _build_retriever(retriever_key: str, secrets: Secrets, k: int = 3):
    """Construct the retriever object for ``retriever_key``.

    Raises :class:`UnsupportedRetrieverError` for unknown keys and
    :class:`MissingSecretError` when a required key is absent.
    """
    if retriever_key not in RETRIEVERS:
        raise UnsupportedRetrieverError(retriever_key)

    from knowledge_storm import rm

    info = RETRIEVERS[retriever_key]
    cls = getattr(rm, info["class"])

    # each retriever has a different constructor signature
    if retriever_key == "you":
        key = _get_secret(secrets, "YDC_API_KEY")
        if not key:
            raise MissingSecretError(retriever="you", key="YDC_API_KEY")
        return cls(ydc_api_key=key, k=k)
    if retriever_key == "bing":
        key = _get_secret(secrets, "BING_SEARCH_API_KEY")
        if not key:
            raise MissingSecretError(retriever="bing", key="BING_SEARCH_API_KEY")
        return cls(bing_search_api_key=key, k=k)
    if retriever_key == "serper":
        key = _get_secret(secrets, "SERPER_API_KEY")
        if not key:
            raise MissingSecretError(retriever="serper", key="SERPER_API_KEY")
        return cls(serper_search_api_key=key, k=k)
    if retriever_key == "brave":
        key = _get_secret(secrets, "BRAVE_API_KEY")
        if not key:
            raise MissingSecretError(retriever="brave", key="BRAVE_API_KEY")
        return cls(brave_search_api_key=key, k=k)
    if retriever_key == "searxng":
        url = _get_secret(secrets, "SEARXNG_API_URL")
        if not url:
            raise MissingSecretError(retriever="searxng", key="SEARXNG_API_URL")
        api_key = _get_secret(secrets, "SEARXNG_API_KEY")
        return cls(searxng_api_url=url, searxng_api_key=api_key, k=k)
    if retriever_key == "duckduckgo":
        return cls(k=k)
    if retriever_key == "tavily":
        key = _get_secret(secrets, "TAVILY_API_KEY")
        if not key:
            raise MissingSecretError(retriever="tavily", key="TAVILY_API_KEY")
        return cls(tavily_search_api_key=key, k=k)
    if retriever_key == "google":
        key = _get_secret(secrets, "GOOGLE_SEARCH_API_KEY")
        cse = _get_secret(secrets, "GOOGLE_CSE_ID")
        if not key:
            raise MissingSecretError(retriever="google", key="GOOGLE_SEARCH_API_KEY")
        if not cse:
            raise MissingSecretError(retriever="google", key="GOOGLE_CSE_ID")
        return cls(google_search_api_key=key, google_cse_id=cse, k=k)
    if retriever_key == "azure_ai_search":
        key = _get_secret(secrets, "AZURE_AI_SEARCH_API_KEY")
        url = _get_secret(secrets, "AZURE_AI_SEARCH_URL")
        idx = _get_secret(secrets, "AZURE_AI_SEARCH_INDEX_NAME")
        if not key:
            raise MissingSecretError(
                retriever="azure_ai_search", key="AZURE_AI_SEARCH_API_KEY"
            )
        if not url:
            raise MissingSecretError(
                retriever="azure_ai_search", key="AZURE_AI_SEARCH_URL"
            )
        if not idx:
            raise MissingSecretError(
                retriever="azure_ai_search", key="AZURE_AI_SEARCH_INDEX_NAME"
            )
        return cls(
            azure_ai_search_api_key=key,
            azure_ai_search_url=url,
            azure_ai_search_index_name=idx,
            k=k,
        )
    if retriever_key == "vector":
        # VectorRM requires uploaded documents + collection init; the factory
        # only constructs the bare object. The caller is responsible for
        # calling init_offline_vector_db / init_online_vector_db afterwards.
        raise MissingSecretError(retriever="vector", key="VectorRMRequiresDocuments")

    raise UnsupportedRetrieverError(retriever_key)  # pragma: no cover


# ---------------------------------------------------------------------------
# Public factory functions
# ---------------------------------------------------------------------------


def build_storm_runner(req: STORMRunRequest, secrets: Secrets):
    """Build a :class:`STORMWikiRunner` from a request + resolved secrets."""
    from knowledge_storm.storm_wiki.engine import (
        STORMWikiRunner,
        STORMWikiRunnerArguments,
    )

    merged = _merge_secrets(secrets, req.secrets)
    _apply_to_env(merged)

    lm_configs = _build_storm_lm_configs(req, merged)
    rm = _build_retriever(req.retriever, merged, k=req.search_top_k)

    args = STORMWikiRunnerArguments(
        output_dir="",  # set by the job worker before run()
        max_conv_turn=req.max_conv_turn,
        max_perspective=req.max_perspective,
        max_search_queries_per_turn=req.max_search_queries_per_turn,
        disable_perspective=req.disable_perspective,
        search_top_k=req.search_top_k,
        retrieve_top_k=req.retrieve_top_k,
        max_thread_num=req.max_thread_num,
    )
    return STORMWikiRunner(args=args, lm_configs=lm_configs, rm=rm)


def build_costorm_runner(req: CoSTORMRunRequest, secrets: Secrets):
    """Build a :class:`CoStormRunner` from a request + resolved secrets."""
    from knowledge_storm.collaborative_storm.engine import (
        CoStormRunner,
        RunnerArgument,
    )
    from knowledge_storm.logging_wrapper import LoggingWrapper

    merged = _merge_secrets(secrets, req.secrets)
    _apply_to_env(merged)

    lm_config = _build_costorm_lm_configs(req, merged)
    rm = _build_retriever(req.retriever, merged, k=req.retrieve_top_k)

    runner_arg = RunnerArgument(
        topic=req.topic,
        retrieve_top_k=req.retrieve_top_k,
        max_search_queries=req.max_search_queries,
        total_conv_turn=req.max_turns,
        max_search_thread=req.max_thread_num,
        max_search_queries_per_turn=req.max_search_queries_per_turn,
        warmstart_max_num_experts=req.warmstart_max_num_experts,
        warmstart_max_turn_per_experts=req.warmstart_max_turn_per_experts,
        warmstart_max_thread=req.warmstart_max_thread,
        max_thread_num=req.max_thread_num,
        node_expansion_trigger_count=req.node_expansion_trigger_count,
        disable_moderator=req.disable_moderator,
        disable_multi_experts=req.disable_multi_experts,
        rag_only_baseline_mode=req.rag_only_baseline_mode,
        max_num_round_table_experts=req.max_num_round_table_experts,
        moderator_override_N_consecutive_answering_turn=req.moderator_override_N_consecutive_answering_turn,
    )

    logging_wrapper = LoggingWrapper(lm_config)
    return CoStormRunner(
        lm_config=lm_config,
        runner_argument=runner_arg,
        logging_wrapper=logging_wrapper,
        rm=rm,
    )


# ---------------------------------------------------------------------------
# Registry-driven coverage (used by tests)
# ---------------------------------------------------------------------------


def supported_retriever_classes() -> List[str]:
    """Return the class names the factory knows how to build."""
    return [info["class"] for info in RETRIEVERS.values()]


def rm_retriever_classes() -> List[str]:
    """Return the class names actually defined in ``knowledge_storm.rm``.

    Used by the registry-driven test to catch new retrievers added to ``rm.py``
    that the factory does not yet support.
    """
    from knowledge_storm import rm

    classes: List[str] = []
    for name in dir(rm):
        obj = getattr(rm, name)
        if isinstance(obj, type) and issubclass(obj, __import__("dspy").Retrieve):
            if obj is __import__("dspy").Retrieve:
                continue
            classes.append(name)
    return classes