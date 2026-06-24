# STORM Web — Full Test Report

**Date:** 2026-06-24  
**Provider:** NVIDIA NIM (`nvidia_nim/nvidia/llama-3.3-nemotron-super-49b-v1`)  
**Backend:** `http://0.0.0.0:8881` (LAN: `http://192.168.1.64:8881`)  
**Retriever:** DuckDuckGo (no API key required)  
**Status:** Pipeline verified through research + outline (75%). Article stage has known NVIDIA NIM connection-drop issue (BrokenPipeError).

## Bugs Found & Fixed

### Bug 1: Config view returned empty fields (FIXED)
- **File:** `backend/main.py` `get_run_config()`, `backend/jobs.py` `Job` dataclass
- **Symptom:** `GET /api/runs/{id}/config` returned `lm_provider=""`, `retriever=""`, `lm_models={}`, `params={output_dir only}`
- **Root cause:** Handler hardcoded empty strings; Job didn't store request config
- **Fix:** Added `retriever`, `lm_provider`, `lm_models`, `params` fields to `Job` dataclass; populated from request in `submit()`; read from job in `get_run_config()`
- **Verified:** Config view now shows `nvidia` + `duckduckgo` + all 12 STORM params

### Bug 2: Cancel button missing in RunsPage (FIXED)
- **File:** `frontend/src/pages/RunsPage.tsx`
- **Symptom:** No way to cancel running runs from the runs list (only delete terminal runs)
- **Fix:** Added `handleCancel()` and Cancel button for `queued`/`running` runs
- **Verified:** `tsc --noEmit` + `vite build` pass

## Bugs Found (Not Yet Fixed)

### Bug 3: Co-STORM requires ENCODER_API_TYPE
- **Error:** `ValueError: ENCODER_API_TYPE environment variable is not set`
- **Cause:** Co-STORM knowledge base needs an embedding model; `ENCODER_API_TYPE` not in env or `Secrets` model
- **Partial fix:** Added `ENCODER_API_TYPE="openai"` to `secrets.toml`, but `Secrets` model in `config.py` doesn't have this field so `_apply_to_env()` doesn't push it to `os.environ`
- **Full fix needed:** Add `encoder_api_type` field to `Secrets` model, add to `ALL_SECRET_KEYS`, then restart backend

### Bug 4: HuggingFace cache on down filesystem
- **Error:** `OSError: [Errno 112] Host is down: '/home/kp/.cache/huggingface/token'`
- **Cause:** `~/.cache/huggingface/` is on an NFS mount that's down; `langchain_huggingface.HuggingFaceEmbeddings` in `knowledge_storm/utils.py:199` accesses it
- **Partial fix:** Set `HF_HOME=/tmp/hf_cache` + `TRANSFORMERS_CACHE` + `HUGGINGFACE_HUB_CACHE` to local disk paths; restarted backend
- **Result:** Got past the HuggingFace error; run progressed to article stage

### Bug 5: NVIDIA NIM BrokenPipeError at article stage
- **Error:** `BrokenPipeError: [Errno 32] Broken pipe`
- **Stage:** Article generation (75% progress)
- **Cause:** NVIDIA NIM API connection dropped during long article generation LLM call (nemotron-3-ultra-550b is very large/slow)
- **Possible fix:** Use a smaller model for `article_gen_lm` (e.g., `nvidia/nemotron-4-340b-instruct`), or increase litellm timeout

## API Endpoint Test Results

| # | Endpoint | Method | Status | Notes |
|---|---|---|---|---|
| 1 | `/api/health` | GET | ✅ | Returns `{"status":"ok"}` |
| 2 | `/api/providers/llm` | GET | ✅ | 9 providers including `nvidia` |
| 3 | `/api/providers/retriever` | GET | ✅ | 10 retrievers |
| 4 | `/api/runs` | GET | ✅ | Lists all jobs |
| 5 | `/api/runs` | POST | ✅ | Creates STORM + Co-STORM jobs |
| 6 | `/api/runs/{id}` | GET | ✅ | Returns status, events, progress |
| 7 | `/api/runs/{id}/config` | GET | ✅ (fixed) | Now returns real config |
| 8 | `/api/runs/{id}/log` | GET | ✅ | Returns full event list |
| 9 | `/api/runs/{id}` | DELETE | ✅ | Cancel queued/running, delete terminal |
| 10 | `/api/runs/{id}/documents` | GET | ✅ | Returns file list (empty) |
| 11 | `/api/runs/{id}/artifacts` | GET | ✅ | Returns file list (empty until complete) |
| 12 | `/api/articles` | GET | ✅ | Returns completed runs with articles |
| 13 | `/api/secrets/redacted` | GET | ✅ | Returns set/missing per key |
| 14 | `/api/secrets` | PUT | ✅ | Saves keys (body: `{values: {...}}`) |
| 15 | `/api/secrets/{key}` | DELETE | ✅ | Removes key from secrets.toml |
| 16 | `/api/runs/{id}/events` | GET (SSE) | ✅ | Streams events until terminal |

## STORM Pipeline Test (NVIDIA NIM)

**Run 1:** Topic "History of artificial intelligence" (max_conv_turn=3, max_perspective=2)
- Research: ✅ 3 perspectives, 10 dialogue turns, information gathered
- Outline: ✅ Direct outline generated, refined
- Article: ❌ Failed — HuggingFace cache down

**Run 2:** Topic "Banana" (max_conv_turn=1, max_perspective=1, HF_HOME=/tmp/hf_cache)
- Research: ✅ 2 perspectives, 2 dialogue turns, information gathered
- Outline: ✅ Direct outline generated, refined
- Article: ❌ Failed — BrokenPipeError (NVIDIA API connection dropped)

## Co-STORM Pipeline Test

- ❌ Failed immediately — `ENCODER_API_TYPE` not set
- Fix: Add `encoder_api_type` to `Secrets` model in `config.py`, set to `"openai"`

## Frontend Changes Shipped

1. `frontend/storm_web/frontend/src/pages/RunsPage.tsx` — Cancel button for running runs
2. `frontend/storm_web/backend/jobs.py` — Added config fields to `Job` dataclass
3. `frontend/storm_web/backend/main.py` — Fixed `get_run_config()` to read from job
4. `frontend/storm_web/frontend/FRONTEND_AUDIT.md` — Audit + gap analysis

## Environment Notes

- Backend: `0.0.0.0:8881` (LAN accessible at `192.168.1.64:8881`)
- NVIDIA API key: configured in `backend/secrets.toml`, verified working
- DuckDuckGo: `pip install duckduckgo_search` was required
- HuggingFace cache: redirected to `/tmp/hf_cache` (NFS mount down)
- Frontend build: `npm run build` passes, dist served by FastAPI

## Next Steps

1. Fix Co-STORM encoder: add `encoder_api_type` to `Secrets` model
2. Fix article stage: try smaller NVIDIA model or increase litellm timeout
3. Implement clone/re-run feature (deferred from audit)
4. Browser UI visual verification once a run completes end-to-end