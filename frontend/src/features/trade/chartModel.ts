// Pure chart logic for the Trade chart: bar snapping, live-tick merge, EMA, trade overlays, forecast band lines.
import type { SeriesMarker, Time } from "lightweight-charts";
import type { Candle, ChartLine, PriceLevel } from "../../components/Chart";
import type { BestTrade, ClosedTrade, Opportunity, PendingOrder, Position } from "../../lib/types";
import { cleanSymbol, exitReason, isNum, parseTime, price, signedMoney } from "../../lib/format";

export const TF_SEC: Record<string, number> = { M1: 60, M5: 300, M15: 900, H1: 3600, H4: 14400, D1: 86400 };

/** The broker's last tick from /api/quote. bid and ask are null when the broker returned none. */
export interface Quote { symbol: string; bid: number | null; ask: number | null; time: number | null }

/** Open time of the last bar that started at or before t; null when t is before the first bar. */
export function snapToBar(times: number[], t: number): number | null {
  let lo = 0, hi = times.length - 1, at = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= t) { at = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return at < 0 ? null : times[at];
}

/** Move the forming bar with a real tick. A tick outside the last bar's time span changes nothing: no bar is invented here. */
export function mergeTick(candles: Candle[], bid: number | null | undefined, tickTime: number | null | undefined, tfSec: number): Candle[] {
  const last = candles[candles.length - 1];
  if (!last || !isNum(bid) || !isNum(tickTime) || bid <= 0 || bid === last.close) return candles;
  if (tickTime < last.time || tickTime >= last.time + tfSec) return candles;
  return [...candles.slice(0, -1), { ...last, close: bid, high: Math.max(last.high, bid), low: Math.min(last.low, bid) }];
}

/** Index in `next` from which bars can be sent as updates, when `next` only moves or extends the end of `old`;
 *  -1 when the series must be loaded whole (another symbol, a gap, changed history). */
export function appendFrom(old: Candle[], next: Candle[], maxNew = 5): number {
  const lastOld = old[old.length - 1];
  if (!lastOld || !next.length) return -1;
  let i = next.length - 1;
  while (i >= 0 && next[i].time > lastOld.time) i--;
  if (i < 0 || next[i].time !== lastOld.time || next.length - 1 - i > maxNew) return -1;
  for (let a = i - 1, b = old.length - 2; a >= 0 && b >= 0; a--, b--)
    if (next[a].time !== old[b].time || next[a].close !== old[b].close) return -1;
  return i;
}

/** EMA of closes, seeded with the mean of the first n bars; empty with fewer than n bars. */
export function emaLine(candles: Candle[], n: number): { time: number; value: number }[] {
  if (candles.length < n) return [];
  let e = 0;
  for (let i = 0; i < n; i++) e += candles[i].close / n;
  const k = 2 / (n + 1), out = [{ time: candles[n - 1].time, value: e }];
  for (let i = n; i < candles.length; i++) {
    e += k * (candles[i].close - e);
    out.push({ time: candles[i].time, value: e });
  }
  return out;
}

export interface BandPoint { time: number; p10: number; p25: number; p50: number; p75: number; p90: number }

/** The range past moves covered, from the last closed bar: only its 80% edges, so it does not read as several predictions. */
export function bandLines(band: BandPoint[], lastClose: number | undefined): ChartLine[] {
  if (band.length < 2 || !isNum(lastClose)) return [];
  const t0 = band[0].time - (band[1].time - band[0].time);
  const line = (k: "p10" | "p90", label: string): ChartLine => ({
    id: `fc-${k}`, tone: "flat", dashed: true, label, data: [{ time: t0, value: lastClose }, ...band.map((p) => ({ time: p.time, value: p[k] }))],
  });
  return [line("p90", "Expected range high"), line("p10", "Expected range low")];
}

/** The engine's best trade as dotted lines from the bar it was found on to 12 bars ahead, each named with its timeframe. */
export function bestTradeLines(b: BestTrade | undefined, times: number[], sec: number): { lines: ChartLine[]; markers: SeriesMarker<Time>[] } {
  const last = times[times.length - 1];
  if (!b || last === undefined) return { lines: [], markers: [] };
  const from = snapToBar(times, b.found_at) ?? times[0], buy = b.side === "BUY";
  const line = (id: string, label: string, value: number, tone: ChartLine["tone"]): ChartLine => ({
    id: `bt-${id}`, tone, dotted: true, label: `${label} · ${b.timeframe}`, data: [{ time: from, value }, { time: last + 12 * sec, value }] });
  return {
    lines: [line("entry", `${b.side} entry`, b.entry, "accent"), line("stop", "Stop", b.stop, "down"), line("target", "Target", b.target, "up")],
    markers: [{ time: from as Time, position: buy ? "belowBar" : "aboveBar", color: buy ? "#22c58b" : "#f2555a",
      shape: buy ? "arrowUp" : "arrowDown", text: `${b.side} found · ${b.timeframe}` }],
  };
}

/** The engine's check names in plain words; any other check shows its own name. */
const CHECK: Record<string, string> = {
  "Positive Expected Value": "expected profit too low", "Calibrated Win Prob >= 50%": "win chance too low", "Honest Base Rate + 5%": "win chance too low",
  "SCALP Spread/Stop Cost": "spread too high for this stop", "Risk/Reward >= 1.5": "target too close", "Macro MTF Alignment": "timeframes disagree",
  "BTC/ETH Direction Agreement": "BTC and ETH point opposite ways",
};
export const plainCheck = (c?: string) => (c ? CHECK[c] || `failed check: ${c.split(":")[0].toLowerCase()}` : "not all checks passed");
/** The chart each trade style reads its setups on ("primary" in jarvis/market/data_feed.py STYLE_TIMEFRAMES). */
export const STYLE_TF: Record<string, string> = { SCALP: "M5", DAY_TRADING: "M15", SWING: "H1", H4_SWING: "H4", D1_SWING: "D1" };

export interface SetupRow { symbol: string; timeframe: string; side: string; state: "Trading" | "Waiting" | "Needs"; note: string; best: boolean }
/** The three rows of "Best setups now": the engine's best trades first, then the nearest setups that failed a check, with the reason. */
export function setupRows(best: BestTrade[] = [], radar: Opportunity[] = []): SetupRow[] {
  const rows: SetupRow[] = [...best].sort((a, b) => Number(b.status === "opened") - Number(a.status === "opened")).map((b) => ({
    symbol: b.symbol, timeframe: b.timeframe, side: b.side, best: true, note: b.note,
    state: b.status === "opened" ? "Trading" : b.status === "too_small" ? "Needs" : "Waiting" }));
  for (const o of radar) {
    if (rows.length >= 3) break;
    if ((o.bias !== "BUY" && o.bias !== "SELL") || rows.some((r) => r.symbol === o.symbol)) continue;
    rows.push({ symbol: o.symbol, timeframe: STYLE_TF[o.trade_style] ?? o.timeframe, side: o.bias, best: false, state: "Waiting", note: plainCheck(o.failing_reasons?.[0]) });
  }
  return rows.slice(0, 3);
}

const PENDING: Record<string, string> = { "2": "Buy limit", "3": "Sell limit", "4": "Buy stop", "5": "Sell stop" };
const isBuy = (v: unknown) => String(v ?? "").toUpperCase().includes("BUY");
const secOf = (v: unknown) => {
  const d = parseTime(v);
  return d ? Math.floor(d.getTime() / 1000) : null;
};
export const closedPnl = (t: ClosedTrade) => (isNum(t.realized_pnl) ? t.realized_pnl : isNum(t.profit) ? t.profit : undefined);

/** Price lines, markers and hover text for this symbol's open, pending and closed trades.
 *  perLot: money for a move of 1.0 in price on 1 lot (tick value / tick size). */
export function tradeOverlays(a: {
  symbol: string; times: number[]; positions?: Position[]; pending?: PendingOrder[]; closed?: ClosedTrade[];
  perLot?: number; since?: number; digits?: number;
}): { levels: PriceLevel[]; markers: SeriesMarker<Time>[]; tips: Map<number, string> } {
  const levels: PriceLevel[] = [];
  const markers: SeriesMarker<Time>[] = [];
  const tips = new Map<number, string>();
  const tip = (t: number, s: string) => tips.set(t, tips.has(t) ? `${tips.get(t)}\n${s}` : s);
  const own = <T extends { symbol: string }>(list?: T[]) => (list || []).filter((x) => cleanSymbol(x.symbol) === a.symbol);

  for (const p of own(a.positions)) {
    const buy = isBuy(p.type), dir = buy ? 1 : -1;
    const at = (px: number) => (a.perLot ? ` ${signedMoney((px - p.open_price) * dir * a.perLot * p.volume)}` : "");
    const r = isNum(p.current_r) ? ` · ${p.current_r >= 0 ? "+" : ""}${p.current_r.toFixed(2)}R` : "";
    levels.push({ price: p.open_price, label: `${buy ? "Buy" : "Sell"} ${p.volume} · ${signedMoney(p.profit)}${r}`, tone: "accent" });
    if (p.sl > 0) levels.push({ price: p.sl, label: `${p.is_be_locked ? "SL (BE)" : "SL"}${at(p.sl)}`, tone: "down" });
    if (p.tp > 0) levels.push({ price: p.tp, label: `TP${at(p.tp)}`, tone: "up" });
    ([["TP1", p.tp1], ["TP2", p.tp2], ["TP3", p.tp3]] as const).forEach(([name, v]) => {
      if (isNum(v) && v > 0 && v !== p.tp) levels.push({ price: v, label: `${name}${at(v)}`, tone: "up", dashed: true });
    });
    const t = secOf(p.open_time), bar = t === null ? null : snapToBar(a.times, t);
    if (bar !== null) {
      markers.push({ time: bar as Time, position: buy ? "belowBar" : "aboveBar", color: buy ? "#22c58b" : "#f2555a", shape: buy ? "arrowUp" : "arrowDown", text: `${buy ? "Buy" : "Sell"} ${p.volume}` });
      tip(bar, `Open ${buy ? "buy" : "sell"} ${p.volume} at ${price(p.open_price, a.digits)} · now ${signedMoney(p.profit)}`);
    }
  }

  for (const o of own(a.pending)) {
    const name = PENDING[String(o.type)] || String(o.type).replace(/_/g, " ");
    if (o.price > 0) levels.push({ price: o.price, label: `Pending ${name.toLowerCase()} ${o.volume}`, tone: "warn", dashed: true });
  }

  for (const c of own(a.closed)) {
    const out = secOf(c.closed_at || c.exit_time);
    // A row with no exit price is an order that never filled (the journal closes those too): not a trade.
    if (out === null || !isNum(c.exit_price) || (a.since !== undefined && out < a.since)) continue;
    const buy = isBuy(c.action || c.type), pnl = closedPnl(c), why = exitReason(c.exit_reason);
    const tin = secOf(c.timestamp), barIn = tin === null ? null : snapToBar(a.times, tin), barOut = snapToBar(a.times, out);
    if (barIn !== null) markers.push({ time: barIn as Time, position: buy ? "belowBar" : "aboveBar", color: "#8a94a6", shape: "square", text: buy ? "B" : "S" });
    if (barOut !== null) {
      markers.push({ time: barOut as Time, position: buy ? "aboveBar" : "belowBar", color: (pnl ?? 0) >= 0 ? "#22c58b" : "#f2555a", shape: "circle", text: `${pnl === undefined ? "closed" : signedMoney(pnl)}${c.exit_reason ? ` · ${why.label}` : ""}` });
      tip(barOut, `Closed ${buy ? "buy" : "sell"} ${c.volume}: ${price(c.entry_price, a.digits)} to ${price(c.exit_price, a.digits)} · ${pnl === undefined ? "profit not recorded" : signedMoney(pnl)}${c.exit_reason ? ` · ${why.label}: ${why.why}` : ""}`);
    }
  }
  markers.sort((x, y) => (x.time as number) - (y.time as number));
  return { levels, markers, tips };
}
