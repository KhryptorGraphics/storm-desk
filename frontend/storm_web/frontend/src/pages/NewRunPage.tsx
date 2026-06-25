import { useNavigate, useLocation } from "react-router-dom";
import { useState, useEffect } from "react";
import { submitRun, ApiError, getLlmProviders } from "../api";
import { saveStoredSecrets } from "../lib/secretStore";
import PipelinePicker from "../components/PipelinePicker";
import LlmPicker from "../components/LlmPicker";
import RetrieverPicker from "../components/RetrieverPicker";
import type { Pipeline, LlmProvider } from "../types";

const STORM_ROLES = [
  "question_asker_lm",
  "outline_gen_lm",
  "article_gen_lm",
  "article_polish_lm",
];
const COSTORM_ROLES = [
  "question_answering_lm",
  "discourse_manage_lm",
  "utterance_polishing_lm",
  "warmstart_outline_gen_lm",
  "question_asking_lm",
  "knowledge_base_lm",
];

export default function NewRunPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [pipeline, setPipeline] = useState<Pipeline>("storm");
  const [topic, setTopic] = useState("");
  const [lmProvider, setLmProvider] = useState("openai");
  const [lmModels, setLmModels] = useState<Record<string, string>>({});
  const [retriever, setRetriever] = useState("duckduckgo");
  const [retrieverSecrets, setRetrieverSecrets] = useState<Record<string, string>>({});
  const [lmSecret, setLmSecret] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [providers, setProviders] = useState<LlmProvider[]>([]);

  // STORM flags
  const [doResearch, setDoResearch] = useState(true);
  const [doGenerateOutline, setDoGenerateOutline] = useState(true);
  const [doGenerateArticle, setDoGenerateArticle] = useState(true);
  const [doPolishArticle, setDoPolishArticle] = useState(true);
  const [removeDuplicate, setRemoveDuplicate] = useState(false);

  // STORM advanced params
  const [maxConvTurn, setMaxConvTurn] = useState(5);
  const [maxPerspective, setMaxPerspective] = useState(3);
  const [maxSearchQueriesPerTurn, setMaxSearchQueriesPerTurn] = useState(3);
  const [disablePerspective, setDisablePerspective] = useState(false);
  const [searchTopK, setSearchTopK] = useState(10);
  const [retrieveTopK, setRetrieveTopK] = useState(10);
  const [maxThreadNum, setMaxThreadNum] = useState(10);

  // Co-STORM flags
  const [warmStartFirst, setWarmStartFirst] = useState(true);
  const [maxTurns, setMaxTurns] = useState(20);
  const [ragOnly, setRagOnly] = useState(false);

  // Co-STORM advanced params
  const [warmstartMaxNumExperts, setWarmstartMaxNumExperts] = useState(3);
  const [warmstartMaxTurnPerExperts, setWarmstartMaxTurnPerExperts] = useState(2);
  const [warmstartMaxThread, setWarmstartMaxThread] = useState(3);
  const [maxSearchQueries, setMaxSearchQueries] = useState(2);
  const [nodeExpansionTriggerCount, setNodeExpansionTriggerCount] = useState(10);
  const [disableModerator, setDisableModerator] = useState(false);
  const [disableMultiExperts, setDisableMultiExperts] = useState(false);
  const [maxNumRoundTableExperts, setMaxNumRoundTableExperts] = useState(2);
  const [moderatorOverrideNConsecutiveAnsweringTurn, setModeratorOverrideNConsecutiveAnsweringTurn] = useState(3);

  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [remember, setRemember] = useState(false);

  const roles = pipeline === "storm" ? STORM_ROLES : COSTORM_ROLES;

  useEffect(() => {
    getLlmProviders().then(setProviders).catch(() => {});
  }, []);

  // Prefill form from cloned run config (passed via router state)
  useEffect(() => {
    const st = location.state as { cloneConfig?: Record<string, unknown> } | null;
    if (!st?.cloneConfig) return;
    const c = st.cloneConfig;
    if (c.pipeline) setPipeline(c.pipeline as Pipeline);
    if (c.topic) setTopic(c.topic as string);
    if (c.retriever) setRetriever(c.retriever as string);
    if (c.lm_provider) setLmProvider(c.lm_provider as string);
    if (c.lm_models) setLmModels(c.lm_models as Record<string, string>);
    const p = c.params as Record<string, unknown> | undefined;
    if (p) {
      if (p.do_research !== undefined) setDoResearch(p.do_research as boolean);
      if (p.do_generate_outline !== undefined) setDoGenerateOutline(p.do_generate_outline as boolean);
      if (p.do_generate_article !== undefined) setDoGenerateArticle(p.do_generate_article as boolean);
      if (p.do_polish_article !== undefined) setDoPolishArticle(p.do_polish_article as boolean);
      if (p.remove_duplicate !== undefined) setRemoveDuplicate(p.remove_duplicate as boolean);
      if (p.max_conv_turn !== undefined) setMaxConvTurn(p.max_conv_turn as number);
      if (p.max_perspective !== undefined) setMaxPerspective(p.max_perspective as number);
      if (p.max_search_queries_per_turn !== undefined) setMaxSearchQueriesPerTurn(p.max_search_queries_per_turn as number);
      if (p.disable_perspective !== undefined) setDisablePerspective(p.disable_perspective as boolean);
      if (p.search_top_k !== undefined) setSearchTopK(p.search_top_k as number);
      if (p.retrieve_top_k !== undefined) setRetrieveTopK(p.retrieve_top_k as number);
      if (p.max_thread_num !== undefined) setMaxThreadNum(p.max_thread_num as number);
      if (p.warm_start_first !== undefined) setWarmStartFirst(p.warm_start_first as boolean);
      if (p.max_turns !== undefined) setMaxTurns(p.max_turns as number);
      if (p.rag_only_baseline_mode !== undefined) setRagOnly(p.rag_only_baseline_mode as boolean);
      if (p.warmstart_max_num_experts !== undefined) setWarmstartMaxNumExperts(p.warmstart_max_num_experts as number);
      if (p.warmstart_max_turn_per_experts !== undefined) setWarmstartMaxTurnPerExperts(p.warmstart_max_turn_per_experts as number);
      if (p.warmstart_max_thread !== undefined) setWarmstartMaxThread(p.warmstart_max_thread as number);
      if (p.max_search_queries !== undefined) setMaxSearchQueries(p.max_search_queries as number);
      if (p.node_expansion_trigger_count !== undefined) setNodeExpansionTriggerCount(p.node_expansion_trigger_count as number);
      if (p.disable_moderator !== undefined) setDisableModerator(p.disable_moderator as boolean);
      if (p.disable_multi_experts !== undefined) setDisableMultiExperts(p.disable_multi_experts as boolean);
      if (p.max_num_round_table_experts !== undefined) setMaxNumRoundTableExperts(p.max_num_round_table_experts as number);
      if (p.moderator_override_N_consecutive_answering_turn !== undefined) setModeratorOverrideNConsecutiveAnsweringTurn(p.moderator_override_N_consecutive_answering_turn as number);
    }
  }, [location.state]);

  const handleSubmit = async () => {
    if (!topic.trim()) {
      setError("Topic is required.");
      return;
    }
    setSubmitting(true);
    setError(null);

    const secrets: Record<string, string> = { ...retrieverSecrets };
    if (lmSecret.trim()) {
      const currentProvider = providers.find((p) => p.key === lmProvider);
      const keyEnv = currentProvider?.key_env;
      if (keyEnv) {
        secrets[keyEnv] = lmSecret;
      }
    }

    const base: Record<string, unknown> = {
      topic,
      pipeline,
      retriever,
      lm_provider: lmProvider,
      lm_models: lmModels,
      secrets,
    };

    if (pipeline === "storm") {
      Object.assign(base, {
        do_research: doResearch,
        do_generate_outline: doGenerateOutline,
        do_generate_article: doGenerateArticle,
        do_polish_article: doPolishArticle,
        remove_duplicate: removeDuplicate,
        max_conv_turn: maxConvTurn,
        max_perspective: maxPerspective,
        max_search_queries_per_turn: maxSearchQueriesPerTurn,
        disable_perspective: disablePerspective,
        search_top_k: searchTopK,
        retrieve_top_k: retrieveTopK,
        max_thread_num: maxThreadNum,
      });
    } else {
      Object.assign(base, {
        warm_start_first: warmStartFirst,
        max_turns: maxTurns,
        rag_only_baseline_mode: ragOnly,
        warmstart_max_num_experts: warmstartMaxNumExperts,
        warmstart_max_turn_per_experts: warmstartMaxTurnPerExperts,
        warmstart_max_thread: warmstartMaxThread,
        max_search_queries: maxSearchQueries,
        node_expansion_trigger_count: nodeExpansionTriggerCount,
        disable_moderator: disableModerator,
        disable_multi_experts: disableMultiExperts,
        max_num_round_table_experts: maxNumRoundTableExperts,
        moderator_override_N_consecutive_answering_turn: moderatorOverrideNConsecutiveAnsweringTurn,
        search_top_k: searchTopK,
        retrieve_top_k: retrieveTopK,
        max_thread_num: maxThreadNum,
      });
    }

    try {
      const { job_id } = await submitRun(base);
      // Persist every displayed secret (LLM + retriever) to localStorage so the
      // next run pre-fills. Aggregates both lmSecret and retrieverSecrets so a
      // user who saves OpenAI also keeps their Brave/Tavily key.
      if (remember) {
        const toStore: Record<string, string> = { ...retrieverSecrets };
        if (lmSecret.trim()) {
          const currentProvider = providers.find((p) => p.key === lmProvider);
          const keyEnv = currentProvider?.key_env;
          if (keyEnv) toStore[keyEnv] = lmSecret;
        }
        saveStoredSecrets(toStore);
      }
      navigate(`/runs/${job_id}`);
    } catch (e) {
      const err = e as ApiError;
      setError(err.message);
      setSubmitting(false);
    }
  };

  return (
    <div>
      <h1>New Run</h1>
      {error && <div className="panel" style={{ color: "var(--err)" }}>{error}</div>}
      <div className="panel">
        <div className="form-row">
          <label>Pipeline</label>
          <PipelinePicker value={pipeline} onChange={setPipeline} />
        </div>
        <div className="form-row">
          <label>Topic</label>
          <input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. banana" />
        </div>
        <div className="form-row">
          <label>LLM Provider</label>
          <LlmPicker value={lmProvider} onChange={setLmProvider} secret={lmSecret} onSecretChange={setLmSecret} roles={roles} lmModels={lmModels} setLmModels={setLmModels} />
        </div>
        {lmProvider === "nvidia" && (
          <div className="panel" style={{ padding: "0.75rem", fontSize: "0.85rem", color: "var(--muted)" }}>
            ⚡ Auto-routing: article generation roles will use a local fallback provider (Ollama) to avoid NVIDIA NIM connection drops on long generations.
          </div>
        )}
        <div className="form-row">
          <label>Retriever</label>
          <RetrieverPicker value={retriever} onChange={setRetriever} secrets={retrieverSecrets} setSecrets={setRetrieverSecrets} />
        </div>

        {pipeline === "storm" ? (
          <div className="form-row">
            <label>STORM stages</label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "1rem" }}>
              <label><input type="checkbox" style={{ width: "auto" }} checked={doResearch} onChange={(e) => setDoResearch(e.target.checked)} /> Research</label>
              <label><input type="checkbox" style={{ width: "auto" }} checked={doGenerateOutline} onChange={(e) => setDoGenerateOutline(e.target.checked)} /> Outline</label>
              <label><input type="checkbox" style={{ width: "auto" }} checked={doGenerateArticle} onChange={(e) => setDoGenerateArticle(e.target.checked)} /> Article</label>
              <label><input type="checkbox" style={{ width: "auto" }} checked={doPolishArticle} onChange={(e) => setDoPolishArticle(e.target.checked)} /> Polish</label>
              <label><input type="checkbox" style={{ width: "auto" }} checked={removeDuplicate} onChange={(e) => setRemoveDuplicate(e.target.checked)} /> Remove duplicate</label>
            </div>
          </div>
        ) : (
          <div className="form-row">
            <label>Co-STORM options</label>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              <label><input type="checkbox" style={{ width: "auto" }} checked={warmStartFirst} onChange={(e) => setWarmStartFirst(e.target.checked)} /> Warm start first</label>
              <label>Max turns <input type="number" style={{ width: "100px" }} value={maxTurns} onChange={(e) => setMaxTurns(Number(e.target.value))} /></label>
              <label><input type="checkbox" style={{ width: "auto" }} checked={ragOnly} onChange={(e) => setRagOnly(e.target.checked)} /> RAG-only baseline mode</label>
            </div>
          </div>
        )}

        <button onClick={() => setShowAdvanced((v) => !v)} className="secondary">
          {showAdvanced ? "Hide" : "Show"} advanced
        </button>

        {showAdvanced && (
          <div style={{ marginTop: "1rem", padding: "1rem", border: "1px solid var(--border)", borderRadius: "4px" }}>
            {pipeline === "storm" ? (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <label>Max Conv Turn <input type="number" style={{ width: "100px" }} value={maxConvTurn} onChange={(e) => setMaxConvTurn(Number(e.target.value))} /></label>
                <label>Max Perspective <input type="number" style={{ width: "100px" }} value={maxPerspective} onChange={(e) => setMaxPerspective(Number(e.target.value))} /></label>
                <label>Max Search Queries Per Turn <input type="number" style={{ width: "100px" }} value={maxSearchQueriesPerTurn} onChange={(e) => setMaxSearchQueriesPerTurn(Number(e.target.value))} /></label>
                <label><input type="checkbox" style={{ width: "auto" }} checked={disablePerspective} onChange={(e) => setDisablePerspective(e.target.checked)} /> Disable Perspective</label>
                <label>Search Top K <input type="number" style={{ width: "100px" }} value={searchTopK} onChange={(e) => setSearchTopK(Number(e.target.value))} /></label>
                <label>Retrieve Top K <input type="number" style={{ width: "100px" }} value={retrieveTopK} onChange={(e) => setRetrieveTopK(Number(e.target.value))} /></label>
                <label>Max Thread Num <input type="number" style={{ width: "100px" }} value={maxThreadNum} onChange={(e) => setMaxThreadNum(Number(e.target.value))} /></label>
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                <label>Warmstart Max Num Experts <input type="number" style={{ width: "100px" }} value={warmstartMaxNumExperts} onChange={(e) => setWarmstartMaxNumExperts(Number(e.target.value))} /></label>
                <label>Warmstart Max Turn Per Experts <input type="number" style={{ width: "100px" }} value={warmstartMaxTurnPerExperts} onChange={(e) => setWarmstartMaxTurnPerExperts(Number(e.target.value))} /></label>
                <label>Warmstart Max Thread <input type="number" style={{ width: "100px" }} value={warmstartMaxThread} onChange={(e) => setWarmstartMaxThread(Number(e.target.value))} /></label>
                <label>Max Search Queries <input type="number" style={{ width: "100px" }} value={maxSearchQueries} onChange={(e) => setMaxSearchQueries(Number(e.target.value))} /></label>
                <label>Node Expansion Trigger Count <input type="number" style={{ width: "100px" }} value={nodeExpansionTriggerCount} onChange={(e) => setNodeExpansionTriggerCount(Number(e.target.value))} /></label>
                <label><input type="checkbox" style={{ width: "auto" }} checked={disableModerator} onChange={(e) => setDisableModerator(e.target.checked)} /> Disable Moderator</label>
                <label><input type="checkbox" style={{ width: "auto" }} checked={disableMultiExperts} onChange={(e) => setDisableMultiExperts(e.target.checked)} /> Disable Multi Experts</label>
                <label>Max Num Round Table Experts <input type="number" style={{ width: "100px" }} value={maxNumRoundTableExperts} onChange={(e) => setMaxNumRoundTableExperts(Number(e.target.value))} /></label>
                <label>Moderator Override N Consecutive Answering Turn <input type="number" style={{ width: "100px" }} value={moderatorOverrideNConsecutiveAnsweringTurn} onChange={(e) => setModeratorOverrideNConsecutiveAnsweringTurn(Number(e.target.value))} /></label>
                <label>Search Top K <input type="number" style={{ width: "100px" }} value={searchTopK} onChange={(e) => setSearchTopK(Number(e.target.value))} /></label>
                <label>Retrieve Top K <input type="number" style={{ width: "100px" }} value={retrieveTopK} onChange={(e) => setRetrieveTopK(Number(e.target.value))} /></label>
                <label>Max Thread Num <input type="number" style={{ width: "100px" }} value={maxThreadNum} onChange={(e) => setMaxThreadNum(Number(e.target.value))} /></label>
              </div>
            )}
          </div>
        )}

        <div style={{ marginTop: "1.5rem", display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <label title="Stores the API keys you entered in this browser (localStorage). Not encrypted at rest.">
            <input
              type="checkbox"
              style={{ width: "auto", marginRight: "0.5rem" }}
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
            />
            Remember API keys in this browser
          </label>
          <button onClick={handleSubmit} disabled={submitting}>
            {submitting ? "Submitting…" : "Submit run"}
          </button>
        </div>
      </div>
    </div>
  );
}
