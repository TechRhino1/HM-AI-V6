import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ParityNote, ScalpConditions, StrategyRecord } from "./CalibrationTables";

const rec = { n: 12, mean_r: -0.2, t: -1.1, win_rate: 0.25 };

describe("Calibration tables", () => {
  it("marks a paper-only strategy and lists its record", () => {
    const html = renderToStaticMarkup(<StrategyRecord paperOnly={["CHOCH_STRUCTURAL_REVERSAL"]}
      rows={[{ style: "DAY_TRADING", strategy: "CHOCH_STRUCTURAL_REVERSAL", ...rec }, { style: "SWING", strategy: "TREND_PULLBACK", ...rec, mean_r: 0.3 }]} />);
    expect(html).toContain("Paper · choch structural reversal");
    expect(html).toContain("trend pullback");
    expect(html).toContain("25%");
  });
  it("names the paper-only strategies before any is scored", () => {
    const html = renderToStaticMarkup(<StrategyRecord paperOnly={["BEAR_MARKET_SHORT"]} />);
    expect(html).toContain("Paper · bear market short");
    expect(html).toContain("No scored setups per strategy yet");
  });
  it("splits Scalp by session, regime and news, and says so when there is nothing", () => {
    const html = renderToStaticMarkup(<ScalpConditions cond={{ session: [{ label: "ASIA", ...rec }], news: [{ label: "within 1 hour after a release", ...rec }], regime: [], strategy: [] }} />);
    expect(html).toContain("Session (UTC)");
    expect(html).toContain("asia");
    expect(html).not.toContain("Market regime");
    expect(renderToStaticMarkup(<ScalpConditions />)).toContain("No scored Scalp setups yet");
  });
});

describe("Replay matches live", () => {
  const mix = (strategies: Record<string, number>) => ({ strategies, buy_pct: 50 });
  it("shows the share, warns when it is low and lists each style", () => {
    const html = renderToStaticMarkup(<ParityNote parity={{ status: "OK", window: "2026-11-18..2026-12-03", live: 30, replay: 87, matched: 1, match_pct: 3.3,
      by_style: { DAY_TRADING: { live: 30, replay: 87, matched: 1, match_pct: 3.3, live_mix: mix({ TREND_FOLLOWING: 17, CHOCH_STRUCTURAL_REVERSAL: 5 }), replay_mix: mix({ TREND_PULLBACK: 65 }) } } }} />);
    expect(html).toContain("Replay matches live: 3%");
    expect(html).toContain("1 of 30 live would-send setups");
    expect(html).toContain("mostly not the trades the live engine sends");
    expect(html).toContain("trend following 17");
  });
  it("says not measured before the first report", () => {
    expect(renderToStaticMarkup(<ParityNote />)).toContain("not measured yet");
    expect(renderToStaticMarkup(<ParityNote parity={{ status: "NO_LIVE", match_pct: null }} />)).toContain("not measured yet (no live)");
  });
});
