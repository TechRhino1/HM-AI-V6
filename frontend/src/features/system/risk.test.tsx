import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { RiskView } from "./Risk";
import type { RiskStatus } from "../../lib/types";

const base = {
  circuit_breaker_active: false, circuit_breaker_reason: "", allow_new_risk: true, paused_symbols: [], daily_start_equity: 433.98, peak_equity: 483.25,
} as unknown as RiskStatus;

describe("Risk page", () => {
  it("lists each limit with its value, limit and state, and the size reductions", () => {
    const html = renderToStaticMarkup(<RiskView risk={{ ...base,
      limits: [{ name: "Daily loss", value: 4, limit: 5, unit: "%", state: "near", note: "resets each day (UTC)" },
        { name: "Open positions", value: 3, limit: 3, unit: "count", state: "over" }],
      sizing: { drawdown: 0.55, daily: 1, streak: 1, heat: 1, combined: 0.55, per_trade_risk_pct: 1, min_lot_allowance_pct: 1.38,
        lookback_days: 90, rolling_peak: 483.25, rolling_drawdown_pct: 10.2 } }} />);
    expect(html).toContain("Daily loss");
    expect(html).toContain("4.00%");
    expect(html).toContain("Close");
    expect(html).toContain("1 at limit");
    expect(html).toContain("0.55×");
    expect(html).toContain("Below the 90-day peak");
  });
  it("says so when the engine has not reported limits yet", () => {
    expect(renderToStaticMarkup(<RiskView risk={base} />)).toContain("No risk data yet");
    expect(renderToStaticMarkup(<RiskView />)).toContain("No risk data yet");
  });
});
