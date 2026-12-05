// Pure display logic for the System tabs (no React, no fetching), so it can be tested directly.
import type { Health } from "../../components/viz";
import type { AutoTuneState } from "../../lib/types";
import type { AiStatus, Check, FeedRow, ModuleRow, StrategiesPayload, StyleCell } from "./types";

export const MODULE_LABEL: Record<string, string> = {
  gold_asia: "Gold Asia session", index_ibs: "Index IBS (D1)", usdjpy_carry: "USDJPY carry (H1)", index_dipbuy: "Index dip-buy (D1)",
};
export const moduleLabel = (m: string) => MODULE_LABEL[m] ?? m;

type Tone = "up" | "down" | "warn" | "accent" | "flat";
/** What one strategy module is doing right now, in two words. */
export function moduleState(m: ModuleRow): { tone: Tone; text: string } {
  if (m.kill_switch) return { tone: "down", text: "Stopped by kill switch" };
  if (m.mode === "off") return { tone: "flat", text: "Off" };
  return m.real_now ? { tone: "up", text: "Sending real orders" } : { tone: "flat", text: "Shadow only" };
}

export interface ApItem { to: string; label: string; state: "Auto" | "Manual" | "Mixed"; text: string }
/** The four areas the engine can run by itself, and whether each one does. */
export function autopilotItems(strat: StrategiesPayload | undefined, ai: AiStatus | undefined,
  autoTune: Pick<AutoTuneState, "mode">, tradeStyle: string | undefined): ApItem[] {
  const running = (strat?.modules || []).filter((m) => m.mode !== "off");
  const auto = running.filter((m) => m.mode === "auto").length;
  const g = ai?.governor;
  return [
    { to: "strategies", label: "Strategies", state: !auto ? "Manual" : auto === running.length ? "Auto" : "Mixed",
      text: !strat ? "loading" : `${auto} of ${running.length} on Auto${auto && !strat.auto_live ? " (shadow only)" : ""}` },
    { to: "symbols", label: "Symbols", state: autoTune.mode === "dynamic" ? "Auto" : "Manual",
      text: autoTune.mode === "dynamic" ? "list tuned every 30 min" : "your list" },
    { to: "controls", label: "Style", state: tradeStyle === "AUTO" ? "Auto" : "Manual",
      text: tradeStyle === "AUTO" ? "picked per symbol" : (tradeStyle || "loading").replace("_", " ").toLowerCase() },
    { to: "ai", label: "Risk", state: "Auto",
      text: g?.risk_multiplier == null ? "loading" : `${g.risk_multiplier.toFixed(2)}× risk${g.paused.length ? ` · ${g.paused.length} paused` : ""}` },
  ];
}

// ── Health ──────────────────────────────────────────────────────────────────
export const CHECK_LABEL: Record<string, string> = {
  loop_heartbeat: "Orchestration loop", position_monitor: "Position monitor (open trades)", no_trade: "Order flow", rejection_spike: "Rejection rate",
  analyst_fallbacks: "Analyst fallbacks", currency_exposure: "Correlated currency risk",
  stops_and_gap_risk: "Broker stops & gap risk", tail_risk: "Tail risk of the open book", verifier_health: "Pre-send verifier", forward_test_exposure: "Forward-test exposure",
  live_vs_calibrated: "Live vs validated expectancy", evidence: "Deployment evidence", exit_quality: "Exit quality (profit protection)", state_sync: "Broker state sync", symbol_feeds: "Market data per symbol",
  synthetic_bars: "Synthetic bars", news_calendar: "News calendar", timeouts: "Stuck broker calls",
  risk_guards: "Risk guards & daily loss", deployment_overrides: "Deployment overrides", resources: "Machine resources",
  broker_specs: "Broker symbol specs", broker_lock: "Broker call queue", broker_account: "Broker account",
  quarantine: "Quarantined strategies", auto_style: "Automatic style picker", gate_spikes: "Gate refusals",
  latency: "Response times", databases: "Databases", unmanaged_positions: "Positions under management",
};
const GROUPS: [string, string[]][] = [
  ["Engine", ["loop_heartbeat", "position_monitor", "no_trade", "rejection_spike", "analyst_fallbacks", "verifier_health", "timeouts", "auto_style", "gate_spikes"]],
  ["Risk", ["risk_guards", "currency_exposure", "stops_and_gap_risk", "tail_risk", "forward_test_exposure", "unmanaged_positions", "quarantine"]],
  ["Data", ["symbol_feeds", "synthetic_bars", "news_calendar", "state_sync", "broker_account", "broker_specs", "broker_lock"]],
  ["Evidence", ["live_vs_calibrated", "evidence", "exit_quality", "deployment_overrides"]],
  ["Machine", ["resources", "latency", "databases"]],
];
const RANK: Record<Health, number> = { CRITICAL: 0, WARN: 1, OK: 2 };

/** Checks grouped by area, problems first inside each group; a check the page does not know goes to "Other". */
export function groupChecks(checks: Record<string, Check>): { group: string; rows: [string, Check][] }[] {
  const known = new Set(GROUPS.flatMap(([, names]) => names));
  const other = Object.keys(checks).filter((n) => !known.has(n));
  return [...GROUPS, ["Other", other] as [string, string[]]]
    .map(([group, names]) => ({ group, rows: names.filter((n) => checks[n]).map((n) => [n, checks[n]] as [string, Check])
      .sort((a, b) => (RANK[a[1].status] ?? 3) - (RANK[b[1].status] ?? 3)) }))
    .filter((g) => g.rows.length);
}
export const countByStatus = (checks: Record<string, Check>) => {
  const c = { OK: 0, WARN: 0, CRITICAL: 0 };
  Object.values(checks).forEach((k) => { if (k.status in c) c[k.status] += 1; });
  return c;
};

// ── Activity feed ───────────────────────────────────────────────────────────
const names = (xs?: string[] | null) => (xs && xs.length ? xs.join(", ") : "");
/** One audit row as a kind and a plain sentence. */
const signedR = (v?: number) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}R`);
export const styleName = (s?: string) => (s || "").replace(/_/g, " ").toLowerCase();
/** One symbol's line under a main-engine style: its measured result and where it stands. */
export function cellNote(c: StyleCell, earnN = 40): string {
  if (c.state === "earned") return "real on demo (earned on paper, on probation)";
  const verdict = c.edge == null ? "too few trades for a verdict" : c.refuse ? "calibration says refuse" : "calibration allows";
  return `paper ${c.paper_n ?? 0} of ${earnN} · ${verdict}`;
}

export function feedLine(r: FeedRow): { kind: string; tone: Tone; text: string } {
  switch (r.event ?? "governor_directive") {
    case "allocator_transition":
      return { kind: "Auto", tone: "accent", text: `${moduleLabel(r.module || "")}: ${r.old} → ${r.new}. ${r.reason || ""}`.trim() };
    case "strategy_mode_changed":
      return { kind: "Mode", tone: "flat", text: `${r.name}: ${r.old} → ${r.new}${r.user ? ` (by ${r.user})` : ""}` };
    case "kill_switch_reset":
      return { kind: "Reset", tone: "warn", text: `${moduleLabel(r.name || "")}: kill switch reset${r.user ? ` by ${r.user}` : ""}` };
    case "calibration_switch":
      return { kind: "Calibration", tone: "accent", text: r.enforce
        ? `Switched on: ${r.trades} paper trades it would have refused averaged ${signedR(r.mean_r)} (t ${r.t}).`
        : `Switched off again: the last ${r.trades} refused paper trades averaged ${signedR(r.mean_r)} (t ${r.t}).` };
    case "cell_earned":
      return { kind: "Calibration", tone: "up", text: `${r.symbol} ${styleName(r.style)} earned real demo orders: ${r.trades} paper trades averaged ${signedR(r.mean_r)} (t ${r.t}).` };
    case "cell_stopped":
      return { kind: "Calibration", tone: "warn", text: `${r.symbol} ${styleName(r.style)} is back on paper: ${r.trades} real trades averaged ${signedR(r.mean_r)}.` };
    case "activate":
      return { kind: "Settings", tone: "flat", text: `${r.version}: ${r.reason || "settings saved"}${r.author ? ` (${r.author})` : ""}` };
    default: {
      const parts = [`Risk ${r.risk_multiplier == null ? "—" : `${r.risk_multiplier.toFixed(2)}×`}${r.posture ? `, ${r.posture.toLowerCase()}` : ""}`];
      if (names(r.paused)) parts.push(`paused ${names(r.paused)}`);
      if (names(r.throttled)) parts.push(`caution on ${names(r.throttled)}`);
      return { kind: r.source === "LLM" ? "AI" : "Rules", tone: r.source === "LLM" ? "accent" : "flat",
        text: parts.join("; ") + (r.reasoning ? `. ${r.reasoning}` : "") };
    }
  }
}
