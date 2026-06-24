"""JSON-safe serializers for STORM / Co-STORM objects.

Reuses the codebase's own serialization methods (``StormArticle.to_string``,
``KnowledgeBase.to_dict``, ``ConversationTurn.to_dict``) rather than
re-serializing from raw text.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# STORM Wiki article
# ---------------------------------------------------------------------------


def serialize_storm_article(article) -> Dict[str, Any]:
    """Serialize a ``StormArticle`` to ``{topic, body, references}``.

    Uses ``article.to_string()`` for the markdown body and reads the
    ``reference`` dict for citations.
    """
    body = article.to_string()

    refs: List[Dict[str, Any]] = []
    url_to_unified = article.reference.get("url_to_unified_index", {})
    url_to_info = article.reference.get("url_to_info", {})

    # sort by unified index so references are in order of appearance
    sorted_urls = sorted(url_to_unified.items(), key=lambda x: x[1])
    for url, idx in sorted_urls:
        info = url_to_info.get(url)
        title = getattr(info, "title", "") if info else ""
        description = getattr(info, "description", "") if info else ""
        refs.append(
            {"index": idx, "url": url, "title": title or "", "description": description or ""}
        )

    return {
        "topic": article.root.section_name if hasattr(article, "root") else "",
        "body": body,
        "references": refs,
    }


def read_article_from_disk(output_dir: str, topic: str = "") -> Optional[Dict[str, Any]]:
    """Read the latest article from ``output_dir`` on disk.

    Checks for ``storm_gen_article_polished.txt`` (polished) falling back to
    ``storm_gen_article.txt`` (draft). Reads references from ``url_to_info.json``.
    """
    polished = os.path.join(output_dir, "storm_gen_article_polished.txt")
    draft = os.path.join(output_dir, "storm_gen_article.txt")
    refs_path = os.path.join(output_dir, "url_to_info.json")

    body = None
    for path in [polished, draft]:
        if os.path.exists(path):
            with open(path, "r") as f:
                body = f.read()
            break

    if body is None:
        return None

    refs: List[Dict[str, Any]] = []
    if os.path.exists(refs_path):
        try:
            with open(refs_path, "r") as f:
                ref_data = json.load(f)
            url_to_unified = ref_data.get("url_to_unified_index", {})
            url_to_info = ref_data.get("url_to_info", {})
            sorted_urls = sorted(url_to_unified.items(), key=lambda x: x[1])
            for url, idx in sorted_urls:
                info = url_to_info.get(url, {})
                if isinstance(info, dict):
                    refs.append(
                        {
                            "index": idx,
                            "url": url,
                            "title": info.get("title", ""),
                            "description": info.get("description", ""),
                        }
                    )
                else:
                    refs.append(
                        {
                            "index": idx,
                            "url": url,
                            "title": getattr(info, "title", ""),
                            "description": getattr(info, "description", ""),
                        }
                    )
        except (json.JSONDecodeError, KeyError):
            pass

    return {"topic": topic, "body": body, "references": refs}


# ---------------------------------------------------------------------------
# Co-STORM knowledge base / conversation turns
# ---------------------------------------------------------------------------


def serialize_mindmap(knowledge_base) -> Dict[str, Any]:
    """Serialize a ``KnowledgeBase`` to ``{root: MindMapNode}``.

    Uses ``knowledge_base.to_dict()`` which returns the full tree under
    ``data["tree"]``.
    """
    data = knowledge_base.to_dict()
    return {"root": data["tree"]}


def serialize_conversation_turn(turn) -> Dict[str, Any]:
    """Serialize a ``ConversationTurn`` to a JSON-safe dict."""
    return turn.to_dict()


def read_runner_state(output_dir: str) -> Optional[Dict[str, Any]]:
    """Read ``runner_state.json`` from ``output_dir`` if it exists."""
    path = os.path.join(output_dir, "runner_state.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None