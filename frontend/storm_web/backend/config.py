"""Config + request models for the STORM Web backend.

Precedence for secret values (highest first):
  1. per-request values submitted through the API
  2. secrets.toml at ``STORM_SECRETS_PATH`` or
     ``frontend/storm_web/backend/secrets.toml``
  3. process environment
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import toml
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Static provider / retriever registries
# ---------------------------------------------------------------------------

# LLM provider -> (litellm prefix, default model, env var holding the key)
LLM_PROVIDERS: Dict[str, Dict[str, Any]] = {
    "openai": {
        "prefix": "openai/",
        "default_model": "gpt-4o",
        "key_env": "OPENAI_API_KEY",
        "key_field": "openai_api_key",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
    },
    "anthropic": {
        "prefix": "anthropic/",
        "default_model": "claude-3-5-sonnet-latest",
        "key_env": "ANTHROPIC_API_KEY",
        "key_field": "anthropic_api_key",
        "models": [
            "claude-3-5-sonnet-latest",
            "claude-3-5-haiku-latest",
            "claude-3-opus-latest",
        ],
    },
    "gemini": {
        "prefix": "gemini/",
        "default_model": "gemini-1.5-pro",
        "key_env": "GEMINI_API_KEY",
        "key_field": "gemini_api_key",
        "models": ["gemini-1.5-pro", "gemini-1.5-flash", "gemini-2.0-flash-exp"],
    },
    "deepseek": {
        "prefix": "deepseek/",
        "default_model": "deepseek-chat",
        "key_env": "DEEPSEEK_API_KEY",
        "key_field": "deepseek_api_key",
        "models": ["deepseek-chat", "deepseek-coder", "deepseek-reasoner"],
    },
    "groq": {
        "prefix": "groq/",
        "default_model": "groq/llama-3.3-70b-versatile",
        "key_env": "GROQ_API_KEY",
        "key_field": "groq_api_key",
        "models": [
            "groq/llama-3.3-70b-versatile",
            "groq/llama-3.1-8b-instant",
            "groq/mixtral-8x7b-32768",
        ],
    },
    "mistral": {
        "prefix": "mistral/",
        "default_model": "mistral-large-latest",
        "key_env": "MISTRAL_API_KEY",
        "key_field": "mistral_api_key",
        "models": [
            "mistral-large-latest",
            "mistral-small-latest",
            "open-mixtral-8x22b",
        ],
    },
    "ollama": {
        "prefix": "ollama/",
        "default_model": "ollama/llama3.1",
        "key_env": None,
        "key_field": "ollama_api_base",
        "models": ["ollama/llama3.1", "ollama/qwen2.5", "ollama/mistral"],
    },
    "azure": {
        "prefix": "azure/",
        "default_model": "azure/gpt-4o",
        "key_env": "AZURE_API_KEY",
        "key_field": "azure_api_key",
        "models": ["azure/gpt-4o", "azure/gpt-4o-mini", "azure/gpt-35-turbo"],
    },
    "nvidia": {
        "prefix": "nvidia_nim/",
        "default_model": "nvidia/nemotron-3-ultra-550b-a55b",
        "key_env": "NVIDIA_API_KEY",
        "key_field": "nvidia_api_key",
        # The NIM catalog retires models; these were listed by
        # https://integrate.api.nvidia.com/v1/models on 2026-12-05.
        "models": [
            "nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "mistralai/mistral-large-4-1t-a52b",
            "moonshotai/kimi-k3.1-pro",
            "z-ai/glm-5.3-flash",
        ],
        "api_base": "https://integrate.api.nvidia.com/v1",
        "timeout": 600,
        # Auto-routing: NVIDIA NIM drops connections on long generations.
        # These roles are routed to a fallback provider when nvidia is selected
        # and the fallback model is actually available (runner_factory checks
        # Ollama's model list; a missing model keeps the role on nvidia).
        "fallback_provider": "ollama",
        "fallback_model": "ollama/qwen3.6:27b",
        "fallback_roles": ["article_gen_lm", "article_polish_lm", "utterance_polishing_lm", "question_answering_lm"],
    },
}

# retriever key -> (class name in rm.py, list of required env-var keys)
RETRIEVERS: Dict[str, Dict[str, Any]] = {
    "you": {
        "class": "YouRM",
        "keys": ["YDC_API_KEY"],
    },
    "bing": {
        "class": "BingSearch",
        "keys": ["BING_SEARCH_API_KEY"],
    },
    "serper": {
        "class": "SerperRM",
        "keys": ["SERPER_API_KEY"],
    },
    "brave": {
        "class": "BraveRM",
        "keys": ["BRAVE_API_KEY"],
    },
    "searxng": {
        "class": "SearXNG",
        "keys": ["SEARXNG_API_URL"],  # SEARXNG_API_KEY optional
    },
    "duckduckgo": {
        "class": "DuckDuckGoSearchRM",
        "keys": [],
    },
    "tavily": {
        "class": "TavilySearchRM",
        "keys": ["TAVILY_API_KEY"],
    },
    "google": {
        "class": "GoogleSearch",
        "keys": ["GOOGLE_SEARCH_API_KEY", "GOOGLE_CSE_ID"],
    },
    "azure_ai_search": {
        "class": "AzureAISearch",
        "keys": [
            "AZURE_AI_SEARCH_API_KEY",
            "AZURE_AI_SEARCH_URL",
            "AZURE_AI_SEARCH_INDEX_NAME",
        ],
    },
    "vector": {
        "class": "VectorRM",
        "keys": [],  # requires uploaded docs; handled separately
    },
}

# All env-var keys the Secrets model tracks (LLM + retriever).
ALL_SECRET_KEYS: List[str] = sorted(
    {
        *[v["key_env"] for v in LLM_PROVIDERS.values() if v["key_env"]],
        *[
            k
            for r in RETRIEVERS.values()
            for k in r["keys"]
        ],
        "SEARXNG_API_KEY",
        "OLLAMA_API_BASE",
        "AZURE_API_BASE",
        "AZURE_API_VERSION",
        "QDRANT_API_KEY",
        "QDRANT_URL",
        "ENCODER_API_TYPE",
        "ENCODER_MODEL",
    }
)


# ---------------------------------------------------------------------------
# Secrets model — every supported key as optional str
# ---------------------------------------------------------------------------


class Secrets(BaseModel):
    """Holds every supported secret as an optional string.

    Fields are deliberately named to mirror the env-var names so that
    merging secrets.toml / env / per-request is a single dict overlay.
    """

    # LLM providers
    OPENAI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    DEEPSEEK_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None
    MISTRAL_API_KEY: Optional[str] = None
    OLLAMA_API_BASE: Optional[str] = None
    AZURE_API_KEY: Optional[str] = None
    AZURE_API_BASE: Optional[str] = None
    AZURE_API_VERSION: Optional[str] = None
    NVIDIA_API_KEY: Optional[str] = None
    ENCODER_API_TYPE: Optional[str] = None
    ENCODER_MODEL: Optional[str] = None
    # Retrievers
    YDC_API_KEY: Optional[str] = None
    BING_SEARCH_API_KEY: Optional[str] = None
    SERPER_API_KEY: Optional[str] = None
    BRAVE_API_KEY: Optional[str] = None
    SEARXNG_API_URL: Optional[str] = None
    SEARXNG_API_KEY: Optional[str] = None
    TAVILY_API_KEY: Optional[str] = None
    GOOGLE_SEARCH_API_KEY: Optional[str] = None
    GOOGLE_CSE_ID: Optional[str] = None
    AZURE_AI_SEARCH_API_KEY: Optional[str] = None
    AZURE_AI_SEARCH_URL: Optional[str] = None
    AZURE_AI_SEARCH_INDEX_NAME: Optional[str] = None
    QDRANT_API_KEY: Optional[str] = None
    QDRANT_URL: Optional[str] = None

    def to_env(self) -> Dict[str, str]:
        """Return non-None secrets as a dict suitable for os.environ overlay."""
        return {k: v for k, v in self.model_dump().items() if v}

    def redacted(self) -> Dict[str, str]:
        """Return ``{key: "set" | "missing"}`` — never the literal value."""
        return {k: ("set" if v else "missing") for k, v in self.model_dump().items()}


# ---------------------------------------------------------------------------
# secrets.toml loading
# ---------------------------------------------------------------------------

_DEFAULT_SECRETS_PATH = Path(__file__).resolve().parent / "secrets.toml"


def load_secrets(secrets_path: Optional[str] = None) -> Secrets:
    """Merge secrets.toml + process env into a :class:`Secrets` instance.

    Args:
        secrets_path: explicit path to a secrets.toml. When ``None`` the path
            is taken from the ``STORM_SECRETS_PATH`` env var, falling back to
            ``backend/secrets.toml`` when it exists.
    """
    path = Path(secrets_path) if secrets_path else None
    if path is None:
        env_path = os.environ.get("STORM_SECRETS_PATH")
        if env_path:
            path = Path(env_path)
        elif _DEFAULT_SECRETS_PATH.exists():
            path = _DEFAULT_SECRETS_PATH
    if path is None:
        path = _DEFAULT_SECRETS_PATH

    data: Dict[str, Any] = {}
    if path and path.exists():
        try:
            data = toml.load(path)
        except Exception:
            data = {}

    # env overrides file
    for key in ALL_SECRET_KEYS:
        env_val = os.environ.get(key)
        if env_val:
            data[key] = env_val

    # only keep known keys
    known = set(Secrets.model_fields.keys())
    data = {k: v for k, v in data.items() if k in known}
    return Secrets(**data)


# ---------------------------------------------------------------------------
# secrets.toml writing
# ---------------------------------------------------------------------------


def _resolve_secrets_path(secrets_path: Optional[str] = None) -> Path:
    """Resolve the secrets.toml path the same way :func:`load_secrets` does."""
    if secrets_path:
        return Path(secrets_path)
    env_path = os.environ.get("STORM_SECRETS_PATH")
    if env_path:
        return Path(env_path)
    return _DEFAULT_SECRETS_PATH


def _atomic_write_toml(path: Path, data: Dict[str, Any]) -> None:
    """Write ``data`` as TOML to ``path`` via a temp file + ``os.replace``.

    Sets mode 0o600 on the final file. Never downgrades a stricter permission
    that may already be present.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        toml.dump(data, f)
    # replace is atomic on POSIX; sets the file mode fresh
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        # best-effort chmod; filesystem may not support it
        pass


def save_secrets(values: Dict[str, str], secrets_path: Optional[str] = None) -> None:
    """Overlay non-empty ``values`` onto the secrets.toml file.

    Only keys that are both present in ``values`` and truthy (non-empty after
    stripping) are written — this is the same guard as the load-bearing
    ``_merge_secrets`` path so a null/empty value on the wire can never wipe a
    previously-saved key. Unknown keys raise ``ValueError``.

    The write is atomic (temp file + ``os.replace``) and the resulting file is
    chmod'd to 0o600. Existing keys not mentioned in ``values`` are preserved.
    """
    known = set(Secrets.model_fields.keys())
    for k in values:
        if k not in known:
            raise ValueError(f"Unknown secret key: {k}")

    path = _resolve_secrets_path(secrets_path)
    existing: Dict[str, Any] = {}
    if path.exists():
        try:
            existing = toml.load(path)
        except Exception:
            existing = {}

    for k, v in values.items():
        if isinstance(v, str) and v.strip():
            existing[k] = v
        # empty/None/whitespace values are intentionally skipped — never clear

    _atomic_write_toml(path, existing)


def delete_secret(key: str, secrets_path: Optional[str] = None) -> bool:
    """Remove ``key`` from the secrets.toml file.

    Returns ``True`` if the key was present and removed, ``False`` otherwise.
    Unknown keys raise ``ValueError``. The write is atomic + chmod 0o600.
    """
    known = set(Secrets.model_fields.keys())
    if key not in known:
        raise ValueError(f"Unknown secret key: {key}")

    path = _resolve_secrets_path(secrets_path)
    if not path.exists():
        return False
    try:
        existing = toml.load(path)
    except Exception:
        existing = {}
    if key not in existing:
        return False
    existing.pop(key, None)
    _atomic_write_toml(path, existing)
    return True

# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

STORM_ROLES = [
    "conv_simulator_lm",
    "question_asker_lm",
    "outline_gen_lm",
    "article_gen_lm",
    "article_polish_lm",
]
COSTORM_ROLES = [
    "question_answering_lm",
    "discourse_manage_lm",
    "utterance_polishing_lm",
    "warmstart_outline_gen_lm",
    "question_asking_lm",
    "knowledge_base_lm",
]


class RunRequestBase(BaseModel):
    topic: str = Field(..., description="Topic to research")
    retriever: str = Field(..., description="Retriever key from RETRIEVERS")
    lm_provider: str = Field(..., description="LLM provider key from LLM_PROVIDERS")
    # optional per-role model overrides keyed by role name
    lm_models: Dict[str, str] = Field(
        default_factory=dict,
        description="Override the litellm model for specific roles",
    )
    # per-request secret overrides (password inputs from the UI)
    secrets: Dict[str, str] = Field(
        default_factory=dict,
        description="Per-request secret overrides keyed by env-var name",
    )
    search_top_k: int = 3
    retrieve_top_k: int = 3
    max_thread_num: int = 10


class STORMRunRequest(RunRequestBase):
    pipeline: Literal["storm"] = "storm"
    do_research: bool = True
    do_generate_outline: bool = True
    do_generate_article: bool = True
    do_polish_article: bool = True
    remove_duplicate: bool = False
    max_conv_turn: int = 3
    max_perspective: int = 3
    max_search_queries_per_turn: int = 3
    disable_perspective: bool = False


class CoSTORMRunRequest(RunRequestBase):
    pipeline: Literal["costorm"] = "costorm"
    warm_start_first: bool = True
    max_turns: int = 20
    rag_only_baseline_mode: bool = False
    max_search_queries: int = 2
    max_search_queries_per_turn: int = 3
    warmstart_max_num_experts: int = 3
    warmstart_max_turn_per_experts: int = 2
    warmstart_max_thread: int = 3
    node_expansion_trigger_count: int = 10
    disable_moderator: bool = False
    disable_multi_experts: bool = False
    max_num_round_table_experts: int = 2
    moderator_override_N_consecutive_answering_turn: int = 3


RunRequest = STORMRunRequest | CoSTORMRunRequest


class RunConfigView(BaseModel):
    """Redacted view of the effective config used for a run."""

    pipeline: str
    topic: str
    retriever: str
    lm_provider: str
    lm_models: Dict[str, str]
    secrets: Dict[str, str]
    params: Dict[str, Any]