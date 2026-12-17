import type { Health, Pass } from "../../components/viz";

// ── /api/strategies ─────────────────────────────────────────────────────────
export type Mode = "off" | "shadow" | "real" | "auto";
export interface Evidence { verdict: "edge" | "no_edge" | "undecided"; trades: number; llr: number }
export interface ModuleRow {
  module: string; real_now?: boolean; why?: string; strategy: string; mode: Mode; gate: "PASSED" | "FAILED"; needs_equity: number | null; note: string;
  kill_switch: { reason: string; tripped_utc: string } | null; evidence: Evidence;
  shadow: { trades: number; sum_pct: number; curve?: number[] }; real: { closed?: number; pnl?: number; open?: number; error?: string };
  allocator: { state: "real" | "shadow" | null; p_positive: number; trades: number; validated: boolean; live?: boolean; explanation?: string } | null;
}
export interface CfStats { n: number; mean_R: number; win_pct: number }
/** One symbol's measured record in a style, from the daily calibration (absent before its first run). */
export interface StyleCell { symbol: string; n: number; mean_r: number; win_rate?: number | null; edge: number | null;
  refuse: boolean; paper_n?: number | null; paper_mean_r?: number | null; paper_t?: number | null; state: "paper" | "earned" }
export interface LegacyRow { module: string; mode: Mode; gate: string; note: string;
  counterfactual?: { engine_ready?: CfStats; engine_rejected?: CfStats } | null; cells?: StyleCell[] }
export interface Version { version: string; active: boolean; created?: string; reason?: string; author?: string }
export interface StrategiesPayload {
  modules: ModuleRow[]; legacy: LegacyRow[]; max_real_positions: number; settings_versions: Version[];
  allocator_validated: boolean;
  /** Auto may send real orders: a validated allocator, or a demo engine. Absent on an engine not yet restarted. */
  auto_live?: boolean;
}

// ── /api/features ───────────────────────────────────────────────────────────
export interface FeatureRow { key: string; label: string; group: "entries" | "safety" | "exits"; on: boolean; note: string;
  /** Turning it on needs a yes: it adds orders, loosens a gate or failed its test. */
  confirm: boolean;
  /** Saved, but the running engine still uses the old value. */
  restart_needed: boolean }
export interface FeaturesPayload { features: FeatureRow[] }

// ── /api/ai/status ──────────────────────────────────────────────────────────
export interface GovernorAi {
  provider?: string | null; model?: string | null; enabled?: boolean; refreshing?: boolean;
  calls?: number; failures?: number; last_ok_at?: string | null; last_error?: string | null;
  last_error_at?: string | null; last_latency_ms?: number | null; backoff_until?: string | null;
}
/** One row of the audit log: a governor change, an allocator move, a mode change, a reset or a settings version. */
export interface FeedRow {
  ts: string; event?: string; source?: string | null; posture?: string | null; risk_multiplier?: number | null;
  paused?: string[] | null; throttled?: string[] | null; reasoning?: string | null;
  module?: string; name?: string; old?: string; new?: string; reason?: string; user?: string; version?: string; author?: string;
  symbol?: string; style?: string; enforce?: boolean; trades?: number; mean_r?: number; t?: number;
}
export interface Governor {
  source?: string | null; risk_posture?: string | null; risk_multiplier?: number | null;
  reasoning?: string | null; updated_at?: string | null; paused: string[]; throttled: string[];
  ai?: GovernorAi | null; activity: FeedRow[];
  feed?: FeedRow[]; risk_history?: { ts: string; risk_multiplier: number | null }[];
  symbols?: Record<string, { status?: string | null; reason?: string | null }>;
}
export interface ModelHealth { model: string; state: "ok" | "busy" | "quota" | "retired"; until?: number | null; last_ok_at?: number | null; last_status?: number | string | null }
export interface AiStatus {
  provider?: string | null; model?: string | null; available?: boolean; busy?: boolean; governor?: Governor; models?: ModelHealth[];
  /** Risk multiplier on a symbol the governor marks "throttled"; 1 = the flag is advice only. */
  throttle_mult?: number;
}

// ── /api/monitor ────────────────────────────────────────────────────────────
export interface Check {
  status: Health; value?: number | null; threshold?: unknown; detail: string;
  cpu_pct?: number | null; mem_pct?: number | null; disk_free_gb?: number | null; p95?: Record<string, number | null>; escalated?: boolean;
}
export interface Advisory { ts: string; recommendations: { area: string; finding: string; recommendation: string; priority: string }[] }
export interface MonitorAction { ts: string; ticket: number; symbol: string; side: string; rule: string; action: string;
  status: string; detail?: string; old_sl?: number | null; new_sl?: number | null; reason?: string }
export interface MonitorResp {
  monitor: { status?: Health; checked_at?: string; checks?: Record<string, Check> };
  advisory?: Advisory | null;
  monitor_actions?: MonitorAction[];
  config: { verifier: Record<string, unknown>; gates: Record<string, unknown>; forward_tests: Record<string, unknown> };
  history?: Pass[];
}
export interface VerifierRow { ts: string; symbol: string; side: string; origin: string; outcome: string; ms: number; mode: string;
  reasons: { rule: string; ok: boolean; detail?: string }[] }
