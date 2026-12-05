---
name: storm-research
description: Deep, cited research reports with Stanford STORM through the storm-research MCP server. Use when the user asks to research a topic thoroughly, write a Wikipedia-style cited article or literature survey, or run /storm-research "TOPIC"; use Co-STORM when they want to explore a topic interactively, steer the discussion, or get a mind map of what is known.
---

# STORM research

The `storm-research` MCP server runs Stanford's STORM pipelines (`knowledge_storm`, repo
`/home/kp/thordrive/storm`, fork `KhryptorGraphics/storm-desk`). Runs take minutes and execute in the
background: start a run, poll it, then fetch the result.

## Which pipeline

| You want | Use | Calls |
|------|-----|-------|
| A finished cited article, hands-off | STORM Wiki | `storm_research_start` → poll `storm_run_status` → `storm_get_article` |
| To explore, ask questions, steer | Co-STORM | `storm_costorm_start` → poll to `completed` → `storm_costorm_step` (loop) → `storm_costorm_report` |

## Step 1 — check secrets first

Call `storm_check_secrets()`. It returns `ready_providers` and `ready_retrievers` (keys present) and never
returns key values. On this machine the defaults are ready:

- **provider `nvidia`** — NVIDIA NIM, default model `nvidia/nemotron-3-ultra-550b-a55b`
  (`storm_list_providers` lists the others and their models).
- **retriever `searxng`** — the shared SearXNG container at `http://127.0.0.1:8890` (`~/services/searxng`), no key, no quota. `tavily` is also
  ready; `duckduckgo` needs no key but often returns nothing.

If the user's choice is not ready, say which key is missing (`keys`) and where it goes: the secrets file named
in `secrets_path`, or the STORM web UI's Settings page.

## STORM Wiki (batch article)

1. `storm_research_start(topic, retriever="searxng", provider="nvidia", models?, ...)` → returns
   `{job_id, status}` **immediately** (the run executes in the background).
2. Runs take **minutes**. Poll `storm_run_status(job_id)` until
   `status == "completed"` (or `failed` — check `error`). `current_stage` moves
   research → outline → article → polish; `progress_pct` goes 25 → 100. Wait 30–60 s between polls, and do
   other work meanwhile.
3. `storm_get_article(job_id)` → `article_markdown`, `outline`, `citations` (`[{index, url, title}]`),
   `article_path`. For long articles pass `inline=False` and read `article_path`.

Knobs: `max_perspective` (personas, default 3), `max_conv_turn` (questions per persona, 3), `search_top_k`,
`retrieve_top_k`, `max_thread_num` (parallel calls, default 4). `models` overrides one role:
`{"article_gen_lm": "nvidia/nemotron-3.5-super-vl-120b-a12b"}` (roles: conv_simulator_lm,
question_asker_lm, outline_gen_lm, article_gen_lm, article_polish_lm).

### Failures

- `RateLimitError ... 429` — NVIDIA NIM throttles bursts. Retry with `max_thread_num=2`, fewer perspectives,
  or one run at a time (`storm_list_runs` shows what is running).
- `MissingSecretError ... key=X` — key X is not set; see Step 1.
- Many "Sorry, I cannot find information" dialogue turns — the retriever returned nothing. Switch retriever
  (`searxng` or `tavily`), not provider.

## Co-STORM (interactive)

See `references/costorm.md`. Short version: `storm_costorm_start(topic, ...)`, poll `storm_run_status` until
`completed` (the warm start), then call `storm_costorm_step(job_id)` repeatedly — empty `user_utterance` lets
the next AI expert speak, text steers the round table. `storm_costorm_mindmap` shows the knowledge base;
`storm_costorm_report` writes the report.

## Reporting back

Give the user the article's key findings in your own words with the citation numbers it uses, the
`article_path`, and how many sources it cites. Do not paste the whole article unless asked. Say which
provider, model and retriever produced it.

## Other ways in

- Web UI: `http://<this machine>:8881` (systemd user unit `storm-web`). It lists only the runs the web
  server itself started; runs from this MCP server write their files to the same
  `frontend/storm_web/runs/<job_id>/` folder but do not appear in the UI's lists.
- Shell: `storm-research research "TOPIC"` (conda env `storm`) blocks until done and prints the article path.
- `STORM_WEB_URL=http://127.0.0.1:8881` in the MCP server's environment makes it drive the web server
  instead of running jobs itself: runs then show live in the UI and Co-STORM sessions outlive the MCP server.
