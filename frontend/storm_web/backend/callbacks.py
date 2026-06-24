"""Callback handlers that bridge STORM / Co-STORM pipeline hooks to job events.

The handlers are constructed with a callable ``emit`` that pushes a
:class:`~backend.jobs.JobEvent` into the job manager. Because the pipeline runs
in a worker thread, ``emit`` must be thread-safe (the :class:`JobManager`
uses ``loop.call_soon_threadsafe`` internally).
"""

from __future__ import annotations

from typing import Any, Callable, Dict


class StocCallbackHandler:
    """Unified callback handler for STORM Wiki + Co-STORM pipelines.

    Implements every method declared on both
    ``knowledge_storm.storm_wiki.modules.callback.BaseCallbackHandler`` and
    ``knowledge_storm.collaborative_storm.modules.callback.BaseCallbackHandler``.

    ``emit`` is a callable ``(stage: str, message: str, data: dict | None) -> None``
    that is thread-safe.
    """

    def __init__(self, emit: Callable[..., None]):
        self._emit = emit

    # -- STORM Wiki hooks ----------------------------------------------------

    def on_identify_perspective_start(self, **kwargs):
        self._emit("research", "Identifying perspectives…", None)

    def on_identify_perspective_end(self, perspectives: list[str], **kwargs):
        self._emit(
            "research",
            f"Identified {len(perspectives)} perspectives",
            {"perspectives": perspectives},
        )

    def on_information_gathering_start(self, **kwargs):
        self._emit("research", "Gathering information…", None)

    def on_dialogue_turn_end(self, dlg_turn, **kwargs):
        self._emit(
            "research",
            "Dialogue turn completed",
            {"turn": _safe_dialogue_turn(dlg_turn)},
        )

    def on_information_gathering_end(self, **kwargs):
        self._emit("research", "Information gathering complete", None)

    def on_information_organization_start(self, **kwargs):
        self._emit("outline", "Organizing information…", None)

    def on_direct_outline_generation_end(self, outline: str, **kwargs):
        self._emit("outline", "Direct outline generated", {"outline": outline})

    def on_outline_refinement_end(self, outline: str, **kwargs):
        self._emit("outline", "Outline refined", {"outline": outline})

    # -- Co-STORM hooks ------------------------------------------------------

    def on_turn_policy_planning_start(self, **kwargs):
        self._emit("discourse", "Planning turn policy…", None)

    def on_expert_action_planning_start(self, **kwargs):
        self._emit("discourse", "Planning expert actions…", None)

    def on_expert_action_planning_end(self, **kwargs):
        self._emit("discourse", "Expert actions planned", None)

    def on_expert_information_collection_start(self, **kwargs):
        self._emit("discourse", "Collecting expert information…", None)

    def on_expert_information_collection_end(self, info, **kwargs):
        count = len(info) if info is not None else 0
        self._emit("discourse", f"Collected {count} information pieces", None)

    def on_expert_utterance_generation_end(self, **kwargs):
        self._emit("discourse", "Expert utterance generated", None)

    def on_expert_utterance_polishing_start(self, **kwargs):
        self._emit("discourse", "Polishing utterance…", None)

    def on_mindmap_insert_start(self, **kwargs):
        self._emit("mindmap", "Inserting into mind map…", None)

    def on_mindmap_insert_end(self, **kwargs):
        self._emit("mindmap", "Mind map updated", None)

    def on_mindmap_reorg_start(self, **kwargs):
        self._emit("mindmap", "Reorganizing mind map…", None)

    def on_expert_list_update_start(self, **kwargs):
        self._emit("discourse", "Updating expert list…", None)

    def on_article_generation_start(self, **kwargs):
        self._emit("article", "Generating article…", None)

    def on_warmstart_update(self, message, **kwargs):
        self._emit("warmstart", str(message), None)


def _safe_dialogue_turn(dlg_turn) -> Dict[str, Any]:
    """Best-effort serialization of a STORM DialogueTurn for event data."""
    try:
        if hasattr(dlg_turn, "log"):
            return {"log": str(dlg_turn.log())[:500]}
        return {"repr": repr(dlg_turn)[:500]}
    except Exception:
        return {"repr": "<unreadable>"}