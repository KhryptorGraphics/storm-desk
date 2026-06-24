# STORM Web — Frontend Audit

Cross-reference of `App.tsx` routes, `src/pages/*`, `api.ts` endpoints, and
`backend/main.py` routes. Every endpoint in `api.ts` has a matching backend
handler — no dead endpoints. No `TODO`/`FIXME`/stub returns found in `src`.

## Route → Page → Endpoints → Status

| Route | Page | Endpoints used | Status |
|---|---|---|---|
| `/` | `Navigate → /runs` | — | OK |
| `/runs` | `RunsPage` | `listRuns`, `cancelRun(purge)` | **Gap: no Cancel for running runs** |
| `/runs/new` | `NewRunPage` | `getLlmProviders`, `submitRun`, `saveStoredSecrets` | OK (all params persisted); **no clone/prefill** |
| `/runs/:id` | `RunDetailPage` | `getRun`, `getRunConfig`, `cancelRun`, `subscribeEvents` + child panels | OK; **no clone/re-run** |
| `/articles` | `ArticleListPage` | `listArticles` | OK |
| `/articles/:id` | `ArticleViewPage` | `getArticleById` | OK (copy/download) |
| `/settings` | `SettingsPage` | `getLlmProviders`, `getRetrievers`, `getStoredSecrets`, `putSecrets`, `deleteSecret` | OK (edit/delete end-to-end) |

## Component endpoint wiring

| Component | Endpoints | Status |
|---|---|---|
| `CostormChat` | `stepCoStorm`, `getConversation`, `getReport` | OK — supports `simulate_user`/`simulate_user_intent` |
| `ExpertsPanel` | `getExperts` | OK |
| `KbSummaryPanel` | `getKBSummary`, `reorganizeKB`, `getMindMap` | OK — reorganize wired |
| `MindMap` | `getMindMap` | OK |
| `ArticleView` | `getArticle` | **Gap: no copy/download controls** (parity with `ArticleViewPage`) |
| `LogsPanel` | `getRunLog` | OK |
| `ArtifactsPanel` | `listArtifacts`, `downloadArtifact` | OK |
| `ArticleView` | `getArticle` | OK — **already has** Copy Markdown / Download .md / Copy as text / Refresh |

1. **`RunsPage` has no Cancel action for queued/running runs.** The list only
   shows Delete for terminal runs. A running run can only be cancelled from the
   detail page. Backend `DELETE /api/runs/{id}` already cancels queued/running
   jobs when `purge_files=false`.
2. **`RunDetailPage` has no clone/re-run.** Config is rendered read-only as JSON;
## Status

- **#1 Cancel button in `RunsPage` — SHIPPED.** `npm run build` passes.
- **#3 ArticleView copy/download — already present** (audit corrected).
- **#2 Clone/re-run — DEFERRED.** Requires `NewRunPage` to accept router-state
  prefill and `RunDetailPage` to pass the config. Higher risk; flagged as next.
   row.
2. `RunDetailPage.tsx` + `NewRunPage.tsx` — add a **Clone run** button on the
   detail page that navigates to `/runs/new` with the run config as router
   state; `NewRunPage` hydrates its fields from that state on mount.
3. `ArticleView.tsx` — add **Copy Markdown** and **Download .md** buttons
   (reuse `lib/clipboard` helpers) to match `ArticleViewPage`.