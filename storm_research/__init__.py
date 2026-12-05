"""storm_research — STORM / Co-STORM research for coding agents.

``storm-research-mcp`` serves the pipelines over MCP (stdio); ``storm-research`` is the command line.
Both drive the STORM Web backend's job manager (frontend/storm_web/backend) in-process, or the running
web server when ``STORM_WEB_URL`` is set.
"""

__all__ = ["service"]
