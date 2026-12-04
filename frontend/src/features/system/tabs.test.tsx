import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ModuleCard } from "./Strategies";
import { CheckTile, Machine } from "./Health";
import { Feed, SymbolChips } from "./AiGovernor";
import { SymbolCard } from "./SymbolUniverse";
import { autopilotItems, countByStatus, feedLine, groupChecks, moduleState } from "./logic";
import type { Check, ModuleRow, StrategiesPayload } from "./types";
import type { SymbolIntel } from "../../lib/types";

const mod = (over: Partial<ModuleRow> = {}): ModuleRow => ({
  module: "gold_asia", real_now: true, why: "", strategy: "GOLD_ASIA_SESSION", mode: "real", gate: "PASSED", needs_equity: 440, note: "",
  kill_switch: null, evidence: { verdict: "undecided", trades: 3, llr: 0.1 }, shadow: { trades: 3, sum_pct: 0.4, curve: [0.5, 0.3, 0.4] },
  real: { closed: 2, pnl: -1.5, open: 1 }, allocator: { state: null, p_positive: 0.69, trades: 3, validated: false }, ...over,
});
const noop = () => undefined;

describe("Strategies", () => {
  it("a module card shows its state, the chance of an edge and the shadow curve", () => {
    const html = renderToStaticMarkup(<ModuleCard m={mod()} autoLive onMode={noop} onReset={noop} />);
    expect(html).toContain("Gold Asia session");
    expect(html).toContain("Sending real orders");
    expect(html).toContain("69%");
    expect(html).toContain("<polyline");
    expect(html).toContain("2 closed · −$1.50 · 1 open");
  });
  it("a tripped kill switch outranks the mode and offers the reset", () => {
    const m = mod({ kill_switch: { reason: "losing streak 15", tripped_utc: "t" }, real_now: false });
    expect(moduleState(m).text).toBe("Stopped by kill switch");
    expect(renderToStaticMarkup(<ModuleCard m={m} autoLive={false} onMode={noop} onReset={noop} />)).toContain("Reset");
  });
  it("a module with no shadow trades says so instead of drawing a line", () => {
    const html = renderToStaticMarkup(<ModuleCard m={mod({ shadow: { trades: 0, sum_pct: 0 } })} autoLive onMode={noop} onReset={noop} />);
    expect(html).toContain("no data");
  });
});

describe("Autopilot strip", () => {
  const strat = { modules: [mod({ mode: "auto" }), mod({ module: "index_ibs", mode: "real" }), mod({ module: "index_dipbuy", mode: "off" })], auto_live: false } as StrategiesPayload;
  it("reports each area as Auto, Manual or Mixed and flags a shadow-only Auto", () => {
    const [s, sym, style, risk] = autopilotItems(strat, { governor: { risk_multiplier: 0.85, paused: ["XAUUSD"], throttled: [], activity: [] } }, { mode: "dynamic" }, "AUTO");
    expect([s.state, s.text]).toEqual(["Mixed", "1 of 2 on Auto (shadow only)"]);
    expect(sym.state).toBe("Auto");
    expect(style.text).toBe("picked per symbol");
    expect(risk.text).toBe("0.85× risk · 1 paused");
  });
  it("is all Manual when nothing is automatic, and survives missing data", () => {
    const items = autopilotItems(undefined, undefined, { mode: "off" }, "DAY_TRADING");
    expect(items.map((i) => i.state)).toEqual(["Manual", "Manual", "Manual", "Auto"]);
    expect(items[2].text).toBe("day trading");
  });
});

describe("Health", () => {
  const checks: Record<string, Check> = {
    loop_heartbeat: { status: "OK", value: 4.9, detail: "heartbeat age" }, auto_style: { status: "WARN", value: 217, detail: "no style" },
    resources: { status: "WARN", detail: "memory 92%", cpu_pct: 21, mem_pct: 92, disk_free_gb: 207 },
    brand_new_check: { status: "CRITICAL", detail: "x" },
  };
  it("groups checks by area with problems first, and keeps unknown checks", () => {
    const g = groupChecks(checks);
    expect(g.map((x) => x.group)).toEqual(["Engine", "Machine", "Other"]);
    expect(g[0].rows.map(([n]) => n)).toEqual(["auto_style", "loop_heartbeat"]);
    expect(countByStatus(checks)).toEqual({ OK: 1, WARN: 2, CRITICAL: 1 });
  });
  it("a tile names the check, states its status in words and draws its history", () => {
    const html = renderToStaticMarkup(<CheckTile name="auto_style" c={checks.auto_style} history={[{ t: 1, checks: { auto_style: "OK" } }, { t: 2, checks: { auto_style: "WARN" } }]} />);
    expect(html).toContain("Automatic style picker");
    expect(html).toContain("warning");
    expect(html).toContain("last 2 checks, 1 not ok");
  });
  it("machine dials render from numbers and are omitted on an engine that sends none", () => {
    expect(renderToStaticMarkup(<Machine resources={checks.resources} />)).toContain("Memory: 92%");
    expect(renderToStaticMarkup(<Machine resources={{ status: "OK", detail: "CPU 20%" }} />)).toBe("");
  });
});

describe("AI governor", () => {
  it("writes each kind of audit row as one sentence", () => {
    expect(feedLine({ ts: "t", event: "allocator_transition", module: "gold_asia", old: "real", new: "shadow", reason: "demoted: P(edge) 0.15" }).text)
      .toBe("Gold Asia session: real → shadow. demoted: P(edge) 0.15");
    expect(feedLine({ ts: "t", source: "LLM", posture: "DEFENSIVE", risk_multiplier: 0.5, paused: ["XAUUSD"], throttled: ["EURUSD"] }))
      .toMatchObject({ kind: "AI", text: "Risk 0.50×, defensive; paused XAUUSD; caution on EURUSD" });
    expect(feedLine({ ts: "t", event: "activate", version: "v30", reason: "persist trading.auto_tune" }).kind).toBe("Settings");
  });
  it("shows the feed and the per-symbol chips, including on an engine that sends only the lists", () => {
    expect(renderToStaticMarkup(<Feed rows={[{ ts: "2026-12-04T10:00:00Z", event: "kill_switch_reset", name: "index_ibs", user: "admin" }]} />))
      .toContain("Index IBS (D1): kill switch reset by admin");
    const html = renderToStaticMarkup(<SymbolChips g={{ paused: ["XAUUSD"], throttled: ["EURUSD"], activity: [] }} />);
    expect(html).toContain("paused");
    expect(html).toContain("caution");
  });
});

describe("Symbol universe", () => {
  const sym = { symbol: "EURUSD", canonical: "EURUSD", asset_class: "FOREX", is_enabled: true, is_open: true, session_name: "LONDON",
    spread_pips: 3.1, max_spread_pips: 2.5, orders: { real: false, via: [], why: ["Main engine: order switch is off"] } } as unknown as SymbolIntel;
  it("a symbol card flags a wide spread, shadow-only routing and the demo override", () => {
    const html = renderToStaticMarkup(<SymbolCard s={sym} overrides={2} onToggle={noop} />);
    expect(html).toContain("too wide");
    expect(html).toContain("Shadow only");
    expect(html).toContain("Evidence says off for 2 styles; trading on your demo override.");
    expect(html).toContain("Why not more (1)");
  });
});
