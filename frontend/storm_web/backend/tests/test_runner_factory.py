"""Tests for ``backend.runner_factory``.

These tests do not make live LLM or search calls. Heavy optional imports
inside retriever constructors (``duckduckgo_search``, ``tavily``,
``googleapiclient``, ``azure.search.documents``) are stubbed via
``sys.modules`` so every retriever class can be exercised.
"""

from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock

# dspy.dsp compatibility shim for knowledge_storm (must be before knowledge_storm imports)
import dspy
dspy_dsp = types.ModuleType("dspy.dsp")
dspy_dsp.LM = dspy.LM
dspy_dsp.HFModel = getattr(dspy, "HFModel", MagicMock())
dspy_dsp.Signature = dspy.Signature
dspy_dsp.Module = dspy.Module
dspy_dsp.InputField = dspy.InputField
dspy_dsp.OutputField = dspy.OutputField
dspy_dsp.ERRORS = ()
dspy_dsp.backoff_hdlr = MagicMock()
dspy_dsp.giveup_hdlr = MagicMock()
dspy_dsp.modules = MagicMock()
dspy_dsp.modules.hf = MagicMock()
dspy_dsp.modules.hf.openai_to_hf = MagicMock()
sys.modules["dspy.dsp"] = dspy_dsp

import pytest

from backend.config import (
    CoSTORMRunRequest,
    RETRIEVERS,
    Secrets,
    STORMRunRequest,
)
from backend.runner_factory import (
    MissingSecretError,
    UnsupportedRetrieverError,
    build_costorm_runner,
    build_storm_runner,
    rm_retriever_classes,
    supported_retriever_classes,
)

# ---------------------------------------------------------------------------
# Fixtures: stub heavy optional packages so retriever constructors succeed
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _stub_optional_imports():
    """Inject fake modules for optional retriever dependencies."""
    fakes = {}

    def _add(name, attrs=None):
        mod = types.ModuleType(name)
        for k, v in (attrs or {}).items():
            setattr(mod, k, v)
        sys.modules[name] = mod
        fakes[name] = mod

    # duckduckgo_search
    _add("duckduckgo_search", {"DDGS": MagicMock()})

    # tavily
    _add("tavily", {"TavilyClient": MagicMock()})

    # googleapiclient + submodules
    _add("googleapiclient")
    _add("googleapiclient.discovery", {"build": MagicMock()})

    # azure
    _add("azure")
    _add("azure.core")
    _add("azure.core.credentials", {"AzureKeyCredential": MagicMock()})
    _add("azure.search")
    _add("azure.search.documents", {"SearchClient": MagicMock()})

    yield

    for name in fakes:
        sys.modules.pop(name, None)

@pytest.fixture
def base_secrets():
    """Secrets with every retriever key set."""
    return Secrets(
        **{
            "OPENAI_API_KEY": "test-openai",
            "YDC_API_KEY": "test-ydc",
            "BING_SEARCH_API_KEY": "test-bing",
            "SERPER_API_KEY": "test-serper",
            "BRAVE_API_KEY": "test-brave",
            "SEARXNG_API_URL": "http://localhost:8080",
            "SEARXNG_API_KEY": "test-searxng",
            "TAVILY_API_KEY": "test-tavily",
            "GOOGLE_SEARCH_API_KEY": "test-google",
            "GOOGLE_CSE_ID": "test-cse",
            "AZURE_AI_SEARCH_API_KEY": "test-azure",
            "AZURE_AI_SEARCH_URL": "https://example.search.windows.net",
            "AZURE_AI_SEARCH_INDEX_NAME": "test-index",
        }
    )


# ---------------------------------------------------------------------------
# Retriever construction: every supported retriever returns the right class
# ---------------------------------------------------------------------------


def _retriever_class(retriever_key):
    from knowledge_storm import rm

    return getattr(rm, RETRIEVERS[retriever_key]["class"])


@pytest.mark.parametrize("retriever_key", list(RETRIEVERS.keys()))
def test_build_retriever_returns_correct_class(retriever_key, base_secrets):
    """Every retriever key builds into its declared class."""
    from backend.runner_factory import _build_retriever

    if retriever_key == "vector":
        # VectorRM requires uploaded docs; factory raises a specific error.
        with pytest.raises(MissingSecretError):
            _build_retriever(retriever_key, base_secrets, k=3)
        return

    obj = _build_retriever(retriever_key, base_secrets, k=3)
    assert isinstance(obj, _retriever_class(retriever_key))


# ---------------------------------------------------------------------------
# Missing secret handling
# ---------------------------------------------------------------------------


_KEYLESS_RETRIEVERS = [k for k in RETRIEVERS if RETRIEVERS[k]["keys"]]


@pytest.mark.parametrize("retriever_key", _KEYLESS_RETRIEVERS)
def test_missing_secret_raises(retriever_key):
    """Each key-requiring retriever raises MissingSecretError when its key is absent."""
    from backend.runner_factory import _build_retriever

    empty = Secrets()
    with pytest.raises(MissingSecretError) as exc_info:
        _build_retriever(retriever_key, empty, k=3)
    assert exc_info.value.retriever == retriever_key
    # the first required key should be named in the error
    assert exc_info.value.key in RETRIEVERS[retriever_key]["keys"]


def test_unsupported_retriever_raises():
    from backend.runner_factory import _build_retriever

    with pytest.raises(UnsupportedRetrieverError):
        _build_retriever("nonexistent", Secrets(), k=3)


# ---------------------------------------------------------------------------
# STORM runner wiring
# ---------------------------------------------------------------------------


def test_build_storm_runner_wires_lm_roles(base_secrets, monkeypatch):
    """The STORM runner should have all five LM roles populated."""
    from backend import runner_factory

    sentinel = MagicMock(name="LitellmModel")
    monkeypatch.setattr(runner_factory, "_build_lm", lambda *a, **kw: sentinel)

    req = STORMRunRequest(topic="banana", retriever="duckduckgo", lm_provider="openai")
    runner = build_storm_runner(req, base_secrets)

    from knowledge_storm.storm_wiki.engine import STORMWikiLMConfigs

    assert isinstance(runner.lm_configs, STORMWikiLMConfigs)
    for role in ["conv_simulator_lm", "question_asker_lm", "outline_gen_lm", "article_gen_lm", "article_polish_lm"]:
        assert getattr(runner.lm_configs, role) is sentinel


def test_build_storm_runner_sets_retriever(base_secrets, monkeypatch):
    from backend import runner_factory

    monkeypatch.setattr(runner_factory, "_build_lm", lambda *a, **kw: MagicMock())
    req = STORMRunRequest(topic="banana", retriever="bing", lm_provider="openai")
    runner = build_storm_runner(req, base_secrets)
    from knowledge_storm.rm import BingSearch

    assert isinstance(runner.retriever.rm, BingSearch)


# ---------------------------------------------------------------------------
# Co-STORM runner wiring
# ---------------------------------------------------------------------------


def test_build_costorm_runner_wires_lm_roles(base_secrets, monkeypatch):
    from backend import runner_factory

    sentinel = MagicMock(name="LitellmModel")
    monkeypatch.setattr(runner_factory, "_build_lm", lambda *a, **kw: sentinel)

    # CoStormRunner.__init__ creates an Encoder + KnowledgeBase which pull in
    # heavy collaborative_storm modules. Stub the Encoder where the engine
    # module actually looks it up (imported via ``from ..encoder import Encoder``).
    import knowledge_storm.collaborative_storm.engine as costorm_engine

    monkeypatch.setattr(
        costorm_engine, "Encoder", lambda *a, **kw: MagicMock()
    )


    req = CoSTORMRunRequest(
        topic="llm interpretability", retriever="duckduckgo", lm_provider="openai"
    )
    runner = build_costorm_runner(req, base_secrets)

    from knowledge_storm.collaborative_storm.engine import CollaborativeStormLMConfigs

    assert isinstance(runner.lm_config, CollaborativeStormLMConfigs)
    for role in [
        "question_answering_lm",
        "discourse_manage_lm",
        "utterance_polishing_lm",
        "warmstart_outline_gen_lm",
        "question_asking_lm",
        "knowledge_base_lm",
    ]:
        assert getattr(runner.lm_config, role) is sentinel


# ---------------------------------------------------------------------------
# Registry-driven coverage: catch new retrievers in rm.py not in the factory
# ---------------------------------------------------------------------------

# StanfordOvalArxivRM is explicitly internal/alpha and excluded from the UI.
_EXCLUDED_RM_CLASSES = {"StanfordOvalArxivRM"}


def test_factory_covers_all_rm_retrievers():
    """Every retriever class in rm.py must be in the factory (or explicitly excluded)."""
    factory_classes = set(supported_retriever_classes())
    rm_classes = set(rm_retriever_classes())
    uncovered = (rm_classes - factory_classes) - _EXCLUDED_RM_CLASSES
    assert not uncovered, (
        f"New retriever(s) in knowledge_storm.rm not handled by the factory: {uncovered}. "
        f"Add them to RETRIEVERS in backend/config.py."
    )


def test_factory_does_not_reference_nonexistent_classes():
    """Every factory retriever class must exist in rm.py."""
    rm_classes = set(rm_retriever_classes())
    factory_classes = set(supported_retriever_classes())
    missing = factory_classes - rm_classes
    assert not missing, (
        f"Factory references retriever classes not in knowledge_storm.rm: {missing}"
    )