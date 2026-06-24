"""Tests for ``backend.config.save_secrets`` / ``delete_secret``.

Covers: atomic write, chmod 0o600, overlay-only semantics (empty/null never
wipes a previously-saved key), unknown-key rejection, and the load-bearing
null guard in ``runner_factory._merge_secrets``.
"""

from __future__ import annotations

import stat
import sys
import types
from unittest.mock import MagicMock

# dspy.dsp compatibility shim (must come before any knowledge_storm import).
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

from backend.config import Secrets, delete_secret, load_secrets, save_secrets


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def secrets_path(tmp_path, monkeypatch):
    """Point STORM_SECRETS_PATH at a temp file and clear every secret env var
    so the file is the only source for ``load_secrets()``.
    """
    path = tmp_path / "secrets.toml"
    monkeypatch.setenv("STORM_SECRETS_PATH", str(path))
    from backend.config import ALL_SECRET_KEYS

    for k in ALL_SECRET_KEYS:
        monkeypatch.delenv(k, raising=False)
    return path


# ---------------------------------------------------------------------------
# save_secrets
# ---------------------------------------------------------------------------


def test_save_creates_file_with_600(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-test"})
    assert secrets_path.exists()
    mode = stat.S_IMODE(secrets_path.stat().st_mode)
    assert mode == 0o600


def test_save_overlays_only_provided_keys(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-first", "ANTHROPIC_API_KEY": "sk-ant"})
    save_secrets({"OPENAI_API_KEY": "sk-second"})
    loaded = load_secrets()
    assert loaded.OPENAI_API_KEY == "sk-second"
    # the untouched key must survive the second write
    assert loaded.ANTHROPIC_API_KEY == "sk-ant"


def test_save_empty_value_does_not_clear(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-keep"})
    # empty string, whitespace-only, and None must all be no-ops
    save_secrets({"OPENAI_API_KEY": ""})
    save_secrets({"OPENAI_API_KEY": "   "})
    save_secrets({"OPENAI_API_KEY": None})  # type: ignore[dict-item]
    assert load_secrets().OPENAI_API_KEY == "sk-keep"


def test_save_unknown_key_raises(secrets_path):
    with pytest.raises(ValueError, match="Unknown secret key"):
        save_secrets({"DEFINITELY_NOT_A_REAL_KEY": "x"})


def test_save_atomic_temp_file_cleaned(secrets_path):
    # a leftover .tmp file from a prior crash must not block the write
    leftover = secrets_path.with_suffix(".toml.tmp")
    leftover.write_text("garbage")
    save_secrets({"OPENAI_API_KEY": "sk-test"})
    assert not leftover.exists()
    assert load_secrets().OPENAI_API_KEY == "sk-test"


# ---------------------------------------------------------------------------
# delete_secret
# ---------------------------------------------------------------------------


def test_delete_removes_key(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-a", "GEMINI_API_KEY": "gem-b"})
    assert delete_secret("OPENAI_API_KEY") is True
    loaded = load_secrets()
    assert loaded.OPENAI_API_KEY is None
    # other key untouched
    assert loaded.GEMINI_API_KEY == "gem-b"


def test_delete_missing_key_returns_false(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-a"})
    assert delete_secret("GEMINI_API_KEY") is False


def test_delete_unknown_key_raises(secrets_path):
    with pytest.raises(ValueError, match="Unknown secret key"):
        delete_secret("NOPE")


def test_delete_preserves_600(secrets_path):
    save_secrets({"OPENAI_API_KEY": "sk-a"})
    delete_secret("OPENAI_API_KEY")
    if secrets_path.exists():
        mode = stat.S_IMODE(secrets_path.stat().st_mode)
        assert mode == 0o600


# ---------------------------------------------------------------------------
# _merge_secrets null guard (load-bearing for per-request overrides)
# ---------------------------------------------------------------------------


def test_merge_secrets_ignores_none():
    from backend.runner_factory import _merge_secrets

    base = Secrets(OPENAI_API_KEY="sk-saved")
    # a null/empty value on the wire must never wipe the saved key
    merged = _merge_secrets(base, {"OPENAI_API_KEY": None})  # type: ignore[dict-item]
    assert merged.OPENAI_API_KEY == "sk-saved"
    merged = _merge_secrets(base, {"OPENAI_API_KEY": ""})
    assert merged.OPENAI_API_KEY == "sk-saved"
    merged = _merge_secrets(base, {"OPENAI_API_KEY": "   "})
    assert merged.OPENAI_API_KEY == "sk-saved"


def test_merge_secrets_applies_truthy_string():
    from backend.runner_factory import _merge_secrets

    base = Secrets(OPENAI_API_KEY="sk-old")
    merged = _merge_secrets(base, {"OPENAI_API_KEY": "sk-new"})
    assert merged.OPENAI_API_KEY == "sk-new"


def test_merge_secrets_ignores_unknown_key():
    from backend.runner_factory import _merge_secrets

    base = Secrets()
    merged = _merge_secrets(base, {"DEFINITELY_NOT_A_FIELD": "x"})
    # unknown keys are silently dropped (no crash, no attribute set)
    assert not hasattr(merged, "DEFINITELY_NOT_A_FIELD")