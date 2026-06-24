# STORM Full-Featured Web Interface

A FastAPI + React web interface that exposes the full capabilities of Stanford's STORM project: both pipelines (STORM Wiki and Co-STORM), all retrievers, all LLM providers routed through `litellm`, and per-run configuration through a UI form.

## Architecture

```
frontend/storm_web/
├── backend/              # FastAPI backend wrapping knowledge_storm
│   ├── main.py           # FastAPI app + all routes
│   ├── config.py         # secrets.toml loader + Pydantic request models
│   ├── jobs.py           # in-process job manager + SSE broadcaster
│   ├── runner_factory.py # builds STORMWikiRunner / CoStormRunner from config
│   ├── callbacks.py      # BaseCallbackHandler → job event sink
│   ├── serializers.py    # JSON-safe dumpers for articles, mind maps
│   └── tests/            # pytest (no live LLM calls)
├── frontend/             # Vite + React + TypeScript SPA
│   ├── src/
│   │   ├── api.ts        # fetch + SSE client
│   │   ├── types.ts      # mirrors backend Pydantic models
│   │   ├── components/   # RunConfigForm, JobProgress, ArticleView, CostormChat, …
│   │   └── pages/        # NewRunPage, RunsPage, RunDetailPage, ArticleViewPage, ArticleListPage
│   └── dist/            # production build (served by FastAPI)
└── runs/                 # output directory for completed runs (per-job subdirs)
```

### How it works

1. **Submit**: The user picks a pipeline (STORM / Co-STORM), enters a topic, selects an LLM provider + retriever, and optionally provides API keys. The frontend POSTs to `/api/runs`.

2. **Execute**: The backend creates a `Job`, starts a background worker thread, and builds the runner via `runner_factory.py`. The worker thread runs the synchronous STORM pipeline, streaming progress events back to the asyncio event loop via `loop.call_soon_threadsafe`.

3. **Stream**: The frontend subscribes to `/api/runs/{job_id}/events` (SSE) and renders progress in real time. Multiple clients can subscribe to the same job.

4. **Interact**: For Co-STORM, the user can step through discourse turns via `POST /api/runs/{job_id}/step`, view the mind map, and generate a report.

5. **Persist**: Each run writes to `runs/<job_id>/`. STORM Wiki writes `storm_gen_article_polished.txt` + `url_to_info.json`. Co-STORM writes `runner_state.json`. The API reads these from disk for completed runs.

## Quick start

### Prerequisites

- Python 3.10+ with `knowledge_storm` dependencies installed (`pip install -r requirements.txt` from repo root)
- Node.js 18+ for frontend development

### Development

1. **Install backend deps**:
   ```bash
   pip install -r frontend/storm_web/backend/requirements.txt
   ```

2. **Set up secrets**:
   ```bash
   cp frontend/storm_web/backend/secrets.toml.example frontend/storm_web/backend/secrets.toml
   # Edit secrets.toml with your API keys
   ```

3. **Start the backend** (from repo root):
   ```bash
   cd frontend/storm_web
   uvicorn backend.main:app --reload --host 0.0.0.0 --port 8881
   ```

4. **Start the frontend** (in another terminal):
   ```bash
   cd frontend/storm_web/frontend
   npm install
   npm run dev
   ```
   Open http://localhost:5173

### Production build

```bash
cd frontend/storm_web/frontend
npm run build    # outputs to frontend/storm_web/frontend/dist/
cd ..
uvicorn backend.main:app --host 0.0.0.0 --port 8881
```
The FastAPI app serves the built SPA at `http://<your-ip>:8881/` (accessible from the local network).

## Secrets resolution

Secrets are resolved in order of precedence (highest first):

1. **Per-request**: Keys submitted through the UI form (password inputs)
2. **secrets.toml**: At the path in `STORM_SECRETS_PATH` env var, or `backend/secrets.toml` if it exists
3. **Process environment**: Standard env vars (`OPENAI_API_KEY`, etc.)

Keys are never echoed back in API responses. `GET /api/runs/{id}/config` returns each key as `"set"` or `"missing"`.

## Supported pipeline / retriever / LLM matrix

### Pipelines
| Pipeline | Description |
|---|---|
| STORM Wiki | Autonomous: research → outline → article → polish |
| Co-STORM | Collaborative: warm start → step-by-step discourse → report |

### LLM providers (via litellm)
| Provider | Default model | Key env var |
|---|---|---|
| openai | gpt-4o | `OPENAI_API_KEY` |
| anthropic | claude-3-5-sonnet-latest | `ANTHROPIC_API_KEY` |
| gemini | gemini-1.5-pro | `GEMINI_API_KEY` |
| deepseek | deepseek-chat | `DEEPSEEK_API_KEY` |
| groq | groq/llama-3.3-70b-versatile | `GROQ_API_KEY` |
| mistral | mistral-large-latest | `MISTRAL_API_KEY` |
| ollama | ollama/llama3.1 | (no key; set `OLLAMA_API_BASE`) |
| azure | azure/gpt-4o | `AZURE_API_KEY` + `AZURE_API_BASE` + `AZURE_API_VERSION` |

Each LLM role (5 for STORM, 6 for Co-STORM) can be overridden with a specific model via the UI's per-role model override expander.

### Retrievers
| Key | Class | Required keys |
|---|---|---|
| you | YouRM | `YDC_API_KEY` |
| bing | BingSearch | `BING_SEARCH_API_KEY` |
| serper | SerperRM | `SERPER_API_KEY` |
| brave | BraveRM | `BRAVE_API_KEY` |
| searxng | SearXNG | `SEARXNG_API_URL` (key optional) |
| duckduckgo | DuckDuckGoSearchRM | (none) |
| tavily | TavilySearchRM | `TAVILY_API_KEY` |
| google | GoogleSearch | `GOOGLE_SEARCH_API_KEY` + `GOOGLE_CSE_ID` |
| azure_ai_search | AzureAISearch | `AZURE_AI_SEARCH_API_KEY` + `AZURE_AI_SEARCH_URL` + `AZURE_AI_SEARCH_INDEX_NAME` |
| vector | VectorRM | (requires uploaded documents; see notes below) |

### VectorRM notes

`VectorRM` requires user-uploaded documents and Qdrant initialization. When `retriever=vector` is selected, the factory raises `MissingSecretError(key="VectorRMRequiresDocuments")`. To use VectorRM, you must:
1. Initialize the collection in Qdrant (online or offline)
2. Upload documents as a CSV with fields: `content`, `title`, `url`, `description` (optional)

This is documented as a limitation; the UI shows a warning when vector is selected.

## API reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness check |
| GET | `/api/providers/llm` | List LLM providers + default models |
| GET | `/api/providers/retriever` | List retrievers + required keys |
| POST | `/api/runs` | Submit a new run |
| GET | `/api/runs` | List all jobs (most recent first) |
| GET | `/api/runs/{job_id}` | Full job snapshot (events paginated) |
| GET | `/api/runs/{job_id}/events` | SSE stream of job events |
| POST | `/api/runs/{job_id}/step` | Co-STORM: advance discourse one turn |
| GET | `/api/runs/{job_id}/article` | Article text + references |
| GET | `/api/runs/{job_id}/mindmap` | Co-STORM: knowledge-base tree |
| GET | `/api/runs/{job_id}/report` | Co-STORM: generate and return report |
| GET | `/api/runs/{job_id}/config` | Effective config (keys redacted) |
| GET | `/api/articles` | All completed runs with articles |
| GET | `/api/articles/{job_id}` | Article for any completed run |
| DELETE | `/api/runs/{job_id}` | Cancel a queued/running job |

## Testing

```bash
cd frontend/storm_web
PYTHONPATH=. pytest backend/tests -v
```

All tests run without live LLM calls. They cover:
- **Factory wiring**: every retriever class, missing-secret handling, LM role wiring
- **Job lifecycle**: submit, complete, subscribe, cancel, missing-secret failure
- **API surface**: health, providers, runs CRUD, SSE, key redaction, step, 404s
- **Registry-driven coverage**: a new retriever added to `knowledge_storm.rm` that is not in the factory causes a test failure

No end-to-end live LLM test is included (cost/latency). To run a live test:
1. Set `OPENAI_API_KEY` in `secrets.toml`
2. Submit a STORM run on topic `"banana"` with `gpt-4o-mini`
3. Verify SSE emits ≥ 4 stage events and `/api/runs/{id}/article` returns Markdown with citations

## Extending

### Adding a new retriever

1. Add the class to `knowledge_storm/rm.py`
2. Add an entry to `RETRIEVERS` in `backend/config.py` with the class name and required env-var keys
3. Add a construction branch in `_build_retriever()` in `backend/runner_factory.py`
4. The registry-driven test (`test_factory_covers_all_rm_retrievers`) will automatically catch the addition

### Adding a new LLM provider

1. Add an entry to `LLM_PROVIDERS` in `backend/config.py` with the litellm prefix, default model, key env var, and supported models
2. Add the key field to the `Secrets` model
3. No other changes needed — `_build_lm()` uses the registry generically

## Limitations & design decisions

- **Single-process deployment**: The job manager is in-memory. Restarting the backend forgets running jobs; completed runs survive on disk. For multi-worker, swap `JobManager` for a Redis-backed queue (RQ/Celery) without changing the route surface.
- **SSE over WebSockets**: One-way SSE is sufficient for progress streaming. Co-STORM `step()` is a separate POST. If sub-second typing indicators are needed later, add a WS endpoint.
- **No authentication**: The API is designed for localhost. Add `Depends(get_api_key)` middleware if needed.
- **Mind-map rendering**: Plain indented bullet list. The data shape (`{root, children}`) is stable; a force-graph view (d3) can replace it later.
- **Provider key validation at construction time**: A STORM run with `do_research=False` and a bad retriever key still submits. The factory raises immediately; the worker captures it and marks the job `failed`.
- **No cost/length controls**: Production LLM usage is unconstrained by the UI. `max_tokens` and per-run budget caps can be added as a follow-up.