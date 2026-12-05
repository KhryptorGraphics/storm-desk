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


_ARTICLE_FILES = ("storm_gen_article_polished.txt", "storm_gen_article.txt")


def find_article_dir(output_dir: str) -> str:
    """Return the directory that holds the run's article files.

    ``STORMWikiRunner`` writes into ``<output_dir>/<Topic_Name>/`` (its
    ``article_output_dir``), not into ``output_dir`` itself. Older layouts kept
    the files directly in ``output_dir``; that is checked first. Falls back to
    ``output_dir`` when no article exists yet.
    """
    if any(os.path.exists(os.path.join(output_dir, f)) for f in _ARTICLE_FILES):
        return output_dir
    try:
        subdirs = sorted(
            e.path for e in os.scandir(output_dir) if e.is_dir(follow_symlinks=False)
        )
    except OSError:
        return output_dir
    for sub in subdirs:
        if any(os.path.exists(os.path.join(sub, f)) for f in _ARTICLE_FILES):
            return sub
    return output_dir


def read_article_from_disk(output_dir: str, topic: str = "") -> Optional[Dict[str, Any]]:
    """Read the latest article from ``output_dir`` on disk.

    Looks in the run's article directory (:func:`find_article_dir`) for
    ``storm_gen_article_polished.txt`` (polished) falling back to
    ``storm_gen_article.txt`` (draft). Reads references from ``url_to_info.json``.
    """
    article_dir = find_article_dir(output_dir)
    polished = os.path.join(article_dir, "storm_gen_article_polished.txt")
    draft = os.path.join(article_dir, "storm_gen_article.txt")
    refs_path = os.path.join(article_dir, "url_to_info.json")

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