"""HTTP backend for ``storm-research-mcp``: drives a running STORM Web server instead of an in-process manager.

Selected by ``STORM_WEB_URL`` (for example ``http://127.0.0.1:8881``).  Runs started this way appear in the web
UI, and Co-STORM sessions survive the MCP server's restarts, because the web server owns them.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List

import httpx

from . import service as S


class ProxyBackend:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base, timeout=httpx.Timeout(30.0, read=900.0))

    async def _req(self, method: str, path: str, **kw) -> Any:
        r = await self.client.request(method, path, **kw)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise RuntimeError(f"STORM Web {method} {path} -> HTTP {r.status_code}: {detail}")
        return r.json()

    async def list_providers(self) -> List[Dict[str, Any]]:
        return S.list_providers()

    async def list_retrievers(self) -> List[Dict[str, Any]]:
        return S.list_retrievers()

    async def check_secrets(self) -> Dict[str, Any]:
        keys = await self._req("GET", "/api/secrets/redacted")
        local = S.check_secrets()
        local["keys"] = keys
        local["secrets_path"] = f"{self.base} (web server's secrets.toml)"
        return local

    async def research_start(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        d = await self._req("POST", "/api/runs", json={**fields, "pipeline": "storm"})
        return {"job_id": d["job_id"], "status": "queued", "web_url": f"{self.base}/runs/{d['job_id']}"}

    async def costorm_start(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        d = await self._req("POST", "/api/runs", json={**fields, "pipeline": "costorm"})
        return {"job_id": d["job_id"], "status": "queued", "web_url": f"{self.base}/runs/{d['job_id']}"}

    async def run_status(self, job_id: str, last_events: int) -> Dict[str, Any]:
        d = await self._req("GET", f"/api/runs/{job_id}", params={"last_events": max(last_events, 0)})
        d["recent_events"] = d.pop("events", [])[-last_events:] if last_events > 0 else []
        return d

    async def list_runs(self) -> List[Dict[str, Any]]:
        runs = await self._req("GET", "/api/runs")
        return [{k: r.get(k) for k in ("id", "type", "topic", "status", "progress_pct", "created_at")} for r in runs]

    async def cancel_run(self, job_id: str) -> Dict[str, Any]:
        d = await self._req("DELETE", f"/api/runs/{job_id}")
        return {"job_id": job_id, "cancelled": bool(d.get("cancelled"))}

    async def get_article(self, job_id: str, inline: bool) -> Dict[str, Any]:
        run = await self._req("GET", f"/api/runs/{job_id}", params={"last_events": 0})
        art = await self._req("GET", f"/api/runs/{job_id}/article")
        out: Dict[str, Any] = {"job_id": job_id, "topic": run.get("topic"), "output_dir": run.get("output_dir"),
                               "citations": art.get("references", [])}
        if inline:
            out["article_markdown"] = art.get("body", "")
        return out

    async def costorm_step(self, job_id: str, user_utterance: str, simulate_user: bool) -> Dict[str, Any]:
        return await self._req("POST", f"/api/runs/{job_id}/step",
                               json={"user_utterance": user_utterance, "simulate_user": simulate_user})

    async def costorm_report(self, job_id: str, inline: bool) -> Dict[str, Any]:
        d = await self._req("GET", f"/api/runs/{job_id}/report")
        out: Dict[str, Any] = {"job_id": job_id}
        if inline:
            out["report_markdown"] = d.get("report", "")
        return out

    async def costorm_mindmap(self, job_id: str, reorganize: bool) -> Dict[str, Any]:
        if reorganize:
            await self._req("POST", f"/api/runs/{job_id}/knowledge-base/reorganize")
        return await self._req("GET", f"/api/runs/{job_id}/mindmap")


def from_env() -> "ProxyBackend | None":
    url = os.environ.get("STORM_WEB_URL", "").strip()
    return ProxyBackend(url) if url else None
