import { describe, expect, it } from "vitest";
import { appendFrom, bandLines, bestTradeLines, emaLine, mergeTick, setupRows, snapToBar, tradeOverlays } from "./chartModel";
import type { BestTrade, ClosedTrade, Opportunity, PendingOrder, Position } from "../../lib/types";

const bar = (time: number, close: number, o = close, h = Math.max(o, close), l = Math.min(o, close)) => ({ time, open: o, high: h, low: l, close });
const M1 = [bar(600, 10), bar(660, 11), bar(720, 12)];

describe("snapToBar", () => {
  it("returns the bar a time falls in, and null before the first bar", () => {
    expect(snapToBar([600, 660, 720], 660)).toBe(660);
    expect(snapToBar([600, 660, 720], 719)).toBe(660);
    expect(snapToBar([600, 660, 720], 9999)).toBe(720);
    expect(snapToBar([600, 660, 720], 599)).toBeNull();
    expect(snapToBar([], 5)).toBeNull();
  });
});

describe("mergeTick", () => {
  it("moves only the forming bar's close, high and low", () => {
    const out = mergeTick(M1, 12.5, 750, 60);
    expect(out).not.toBe(M1);
    expect(out[2]).toMatchObject({ time: 720, open: 12, close: 12.5, high: 12.5, low: 12 });
    expect(out.slice(0, 2)).toEqual(M1.slice(0, 2));
    expect(mergeTick(M1, 11.5, 750, 60)[2]).toMatchObject({ close: 11.5, high: 12, low: 11.5 });
  });
  it("draws nothing for a tick outside the last bar, or with no tick", () => {
    expect(mergeTick(M1, 12.5, 780, 60)).toBe(M1); // next bar has started: the server sends it
    expect(mergeTick(M1, 12.5, 700, 60)).toBe(M1);
    expect(mergeTick(M1, null, 750, 60)).toBe(M1);
    expect(mergeTick(M1, 12.5, null, 60)).toBe(M1);
    expect(mergeTick([], 12.5, 750, 60)).toEqual([]);
  });
});

describe("appendFrom", () => {
  it("updates from the old last bar when the end moved or grew", () => {
    expect(appendFrom(M1, [bar(600, 10), bar(660, 11), bar(720, 12.4)])).toBe(2);
    expect(appendFrom(M1, [bar(660, 11), bar(720, 12.4), bar(780, 13)])).toBe(1); // window slid by one bar
  });
  it("asks for a full load on another symbol, a gap or no history", () => {
    expect(appendFrom(M1, [bar(600, 50), bar(660, 51), bar(720, 52)])).toBe(-1);
    expect(appendFrom(M1, [bar(9000, 1), bar(9060, 1)])).toBe(-1);
    expect(appendFrom([], M1)).toBe(-1);
    expect(appendFrom(M1, [...M1, ...[1, 2, 3, 4, 5, 6].map((i) => bar(720 + 60 * i, 12))])).toBe(-1);
  });
});

describe("emaLine", () => {
  it("is empty below n bars and flat on a flat series", () => {
    expect(emaLine(M1, 5)).toEqual([]);
    const flat = [1, 2, 3, 4, 5, 6].map((i) => bar(i * 60, 7));
    expect(emaLine(flat, 3).map((p) => p.value)).toEqual([7, 7, 7, 7]);
    expect(emaLine(flat, 3)[0].time).toBe(180);
  });
  it("follows the standard recursion after the seed", () => {
    const e = emaLine([bar(60, 1), bar(120, 2), bar(180, 3), bar(240, 5)], 3);
    expect(e[0].value).toBeCloseTo(2, 10); // mean of 1, 2, 3
    expect(e[1].value).toBeCloseTo(2 + 0.5 * (5 - 2), 10);
  });
});

describe("bandLines", () => {
  it("starts every line at the last close, one bar before the band", () => {
    const band = [1, 2, 3].map((k) => ({ time: 720 + 60 * k, p10: 12 - k, p25: 12 - k / 2, p50: 12, p75: 12 + k / 2, p90: 12 + k }));
    const lines = bandLines(band, 12);
    expect(lines.map((l) => l.id)).toEqual(["fc-p90", "fc-p10"]);
    expect(lines[0].data[0]).toEqual({ time: 720, value: 12 });
    expect(lines[0].data[3]).toEqual({ time: 900, value: 15 });
    expect(lines[0].dashed).toBe(true);
    expect(bandLines([], 12)).toEqual([]);
    expect(bandLines(band, undefined)).toEqual([]);
  });
});

const BEST: BestTrade = { symbol: "ETHUSD", style: "DAY_TRADING", timeframe: "M15", side: "BUY", entry: 1470, stop: 1440, target: 1530, rr: 2,
  lots: 0.02, risk_usd: 0.6, needs_usd: null, status: "waiting", note: "high-impact news is close", found_at: 1000 };

describe("bestTradeLines", () => {
  it("draws dotted entry, stop and target from the bar it was found on, naming the timeframe", () => {
    const { lines, markers } = bestTradeLines(BEST, [0, 900, 1800], 900);
    expect(lines.map((l) => [l.label, l.dotted, l.data[0].value])).toEqual([["BUY entry · M15", true, 1470], ["Stop · M15", true, 1440], ["Target · M15", true, 1530]]);
    expect(lines[0].data.map((d) => d.time)).toEqual([900, 1800 + 12 * 900]);
    expect(markers[0]).toMatchObject({ time: 900, position: "belowBar", text: "BUY found · M15" });
  });
  it("draws nothing without a best trade or bars", () => {
    expect(bestTradeLines(undefined, [0, 900], 900).lines).toEqual([]);
    expect(bestTradeLines(BEST, [], 900).lines).toEqual([]);
  });
});

describe("setupRows", () => {
  const near = (symbol: string, bias: string) => ({ symbol, bias, trade_style: "DAY_TRADING", failing_reasons: ["Honest Base Rate + 5%"] }) as unknown as Opportunity;
  it("puts open and best trades first, then near misses with one plain reason, three at most", () => {
    const rows = setupRows([BEST, { ...BEST, symbol: "EURUSD", status: "opened" }], [near("ETHUSD", "SELL"), near("XAUUSD", "HOLD"), near("BTCUSD", "SELL"), near("GBPUSD", "BUY")]);
    expect(rows.map((r) => [r.symbol, r.timeframe, r.state, r.best])).toEqual([["EURUSD", "M15", "Trading", true], ["ETHUSD", "M15", "Waiting", true], ["BTCUSD", "M15", "Waiting", false]]);
    expect(rows[2].note).toBe("win chance too low");
  });
});

describe("tradeOverlays", () => {
  const pos = { ticket: 1, symbol: "AUDUSD#", type: "SELL", volume: 0.02, open_price: 0.65, current_price: 0.649, sl: 0.652, tp: 0.646,
    tp1: 0.648, tp2: 0.646, profit: 2, swap: 0, commission: 0, open_time: "1970-01-01 00:11:30", comment: "", magic: 0, current_r: 0.5 } as Position;
  const times = [600, 660, 720];

  it("labels an open trade with profit, R and the money at stop and target", () => {
    // 1.0 price move on 1 lot = 100,000 -> 0.002 on 0.02 lot = 4
    const o = tradeOverlays({ symbol: "AUDUSD", times, positions: [pos, { ...pos, symbol: "NZDUSD#" }], perLot: 100000 });
    expect(o.levels.map((l) => l.label)).toEqual(["Sell 0.02 · +$2.00 · +0.50R", "SL -$4.00", "TP +$8.00", "TP1 +$4.00"]);
    expect(o.markers).toHaveLength(1);
    expect(o.markers[0]).toMatchObject({ time: 660, shape: "arrowDown", position: "aboveBar" }); // 690 s snapped to its bar
  });

  it("keeps the lines when the entry is older than the bars on screen", () => {
    const o = tradeOverlays({ symbol: "AUDUSD", times: [6000, 6060], positions: [pos] });
    expect(o.markers).toHaveLength(0);
    expect(o.levels[1].label).toBe("SL");
  });

  it("draws pending orders dashed and closed trades as entry and exit markers", () => {
    const pending = [{ ticket: 2, symbol: "AUDUSD#", type: 2, volume: 0.01, price: 0.64, sl: 0, tp: 0 }] as PendingOrder[];
    const closed = [
      { ticket: 3, symbol: "AUDUSD#", action: "BUY", volume: 0.01, entry_price: 0.64, exit_price: 0.641, realized_pnl: 1.5, timestamp: "1970-01-01T00:10:05+00:00", closed_at: "1970-01-01T00:12:10+00:00", exit_reason: "TP_HIT" },
      { ticket: 4, symbol: "AUDUSD#", action: "BUY", volume: 0.01, entry_price: 0.64, timestamp: "1970-01-01T00:10:05+00:00" }, // still open in the journal
      { ticket: 5, symbol: "AUDUSD#", action: "SELL", volume: 0.01, entry_price: 0.64, exit_price: 0.65, realized_pnl: -3, timestamp: "1970-01-01T00:00:10+00:00", closed_at: "1970-01-01T00:00:20+00:00" }, // before `since`
      { ticket: 6, symbol: "AUDUSD#", action: "SELL", volume: 0.01, entry_price: 0.66, timestamp: "1970-01-01T00:10:05+00:00", closed_at: "1970-01-01T00:11:00+00:00", exit_reason: "UNFILLED" }, // never filled
    ] as ClosedTrade[];
    const o = tradeOverlays({ symbol: "AUDUSD", times, pending, closed, since: 600 });
    expect(o.levels).toEqual([{ price: 0.64, label: "Pending buy limit 0.01", tone: "warn", dashed: true }]);
    expect(o.markers.map((m) => [m.time, m.shape, m.text])).toEqual([[600, "square", "B"], [720, "circle", "+$1.50 · Take profit"]]);
    expect(o.tips.get(720)).toContain("Take profit: Price hit the take-profit");
  });
});

describe("exitReason", () => {
  it("explains engine codes and keeps unknown ones readable", async () => {
    const { exitReason } = await import("../../lib/format");
    expect(exitReason("WEEKEND_FLATTEN").label).toBe("Weekend close");
    expect(exitReason("REGIME_TIME_DECAY_RANGE").label).toBe("Market changed");
    expect(exitReason("FT_GAS_SESSION_EXIT").label).toBe("Forward-test exit");
    expect(exitReason("ENGINE").label).toBe("Closed by engine");
    expect(exitReason("SOMETHING_NEW")).toEqual({ label: "something new", why: "SOMETHING_NEW" });
    expect(exitReason(undefined).label).toBe("—");
  });
});
