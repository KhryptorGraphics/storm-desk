# Co-STORM

Co-STORM is STORM's collaborative mode: a moderator and a few AI experts discuss the topic, searching as they
go, while a knowledge base (a mind map of everything found) grows. The user can watch or steer.

## Flow

1. `storm_costorm_start(topic, retriever="searxng", provider="nvidia", ...)` → `{job_id}` at once. The run
   does the **warm start**: a short background investigation that seeds the knowledge base and picks the
   round-table experts.
2. Poll `storm_run_status(job_id)` until `status == "completed"` (the warm start is done; usually 1–5
   minutes). `failed` → read `error`.
3. Loop `storm_costorm_step(job_id, user_utterance="", simulate_user=False)`:
   - empty `user_utterance` → the next AI participant speaks (moderator or an expert);
   - text in `user_utterance` → the user's own question or steer, then the experts answer it;
   - `simulate_user=True` → STORM invents a plausible user turn.
   Each call returns the turn: `role`, `utterance`, `utterance_type`, and the sources it cited.
   A step takes 10–60 s.
4. `storm_costorm_mindmap(job_id, reorganize=False)` → the knowledge-base tree (`root` with `children`);
   `reorganize=True` restructures it first (slower).
5. `storm_costorm_report(job_id)` → `report_markdown` and `report_path` (`report.md` in the run's folder): a
   written synthesis of the conversation so far.

## Notes

- Requires an embedding model (`ENCODER_API_TYPE` / `ENCODER_MODEL`) for the
  knowledge base, in addition to the chat LLM. Here: `ENCODER_API_TYPE="openai"`,
  `ENCODER_MODEL="nvidia_nim/nvidia/nemotron-3.5-embed-1b"` in the secrets file.
- The session lives in the MCP server's memory: steps, mind map and report work until that server restarts.
  For a session that survives, set `STORM_WEB_URL` so the web server owns it.
- Roles for `models`: question_answering_lm, discourse_manage_lm, utterance_polishing_lm,
  warmstart_outline_gen_lm, question_asking_lm, knowledge_base_lm.
