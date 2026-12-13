import { useEffect, useMemo, useRef, useState } from "react";
import type { SeriesMarker, Time } from "lightweight-charts";
import { useStore } from "../../state/store";
import { usePoll, useLocalStorage } from "../../lib/hooks";
import { cleanSymbol, price, signedMoney, tone } from "../../lib/format";
import type { ClosedTrade, PendingOrder } from "../../lib/types";
import { CandleChart, Candle, ChartLine, PriceLevel } from "../../components/Chart";
import { Badge, Card, ErrorNote, Seg } from "../../components/ui";
import { ChartRead, DEFAULT_LAYERS, DirectionLine, ForecastStrip, LayerBar, Layers, LevelList, useChartIntel, useForecast } from "../../components/ChartIntel";
import { useSignal } from "./SignalPanel";
import { BestSetups } from "./BestSetups";
import { bandLines, bestTradeLines, emaLine, mergeTick, Quote, TF_SEC, tradeOverlays } from "./chartModel";

const TFS = ["M1", "M5", "M15", "H1", "H4", "D1"] as const;
const MTF = ["D1", "H4", "H1", "M15", "M5"];
const NONE: Candle[] = [];
/** First view: price, direction, the best setup and your trades. Everything else is one click away under Layers. */
const SIMPLE: Layers = { ...DEFAULT_LAYERS, levels: false, patterns: false, history: false };

/** Candles moved by the broker's live tick, plus real overlays only: measured levels, patterns, the engine's plan,
 *  your open, pending and closed trades, moving averages and the measured forecast. */
export function ChartPanel({ quote }: { quote?: Quote }) {
  const { symbol, symbols, telemetry, setDraft, tf: savedTf, setTf } = useStore();
  const tf = (TFS as readonly string[]).includes(savedTf) ? savedTf : "H1";
  const sec = TF_SEC[tf];
  const [saved, setLayers] = useLocalStorage<Layers>("hm.chart.simple", SIMPLE);
  const layers = useMemo<Layers>(() => ({ ...SIMPLE, ...saved }), [saved]); // choices saved before the newer layers existed
  const [full, setFull] = useState(false);
  const [pick, setPick] = useState<"sl" | "tp" | null>(null);
  const res = usePoll<{ candles: Candle[]; symbol?: string; timeframe?: string }>(`/api/candles?symbol=${encodeURIComponent(symbol)}&tf=${tf}&bars=500`, sec <= 300 ? 5000 : 20000);
  const hist = usePoll<ClosedTrade[]>(layers.history ? "/api/history?days=30&limit=2000" : null, 60000);
  const pend = usePoll<PendingOrder[] | { orders?: PendingOrder[] }>(layers.positions ? "/api/pending_orders" : null, 10000);
  const spec = symbols.find((s) => s.symbol === symbol);
  const intel = useChartIntel(symbol, "FX", tf, layers);
  const fc = useForecast(symbol, "FX", tf, layers.forecast);
  const sig = useSignal(symbol);
  const eng = sig.data?.engine;

  // usePoll keeps the last answer while the next loads: bars of another symbol or timeframe are not drawn.
  const base = res.data?.symbol === symbol && res.data?.timeframe === tf ? res.data.candles : NONE;
  const candles = useMemo(() => mergeTick(base, quote?.bid, quote?.time, sec), [base, quote?.bid, quote?.time, sec]);
  const last = candles[candles.length - 1];
  const prev = candles[candles.length - 2];

  // A tick past the last bar means the broker has started a new bar: fetch it, never draw one here.
  const reloadAt = useRef(0);
  const reload = res.reload;
  useEffect(() => {
    if (last && quote?.time && quote.time >= last.time + sec && Date.now() - reloadAt.current > 2000) {
      reloadAt.current = Date.now();
      reload();
    }
  }, [quote?.time, last?.time, sec, reload]);

  useEffect(() => {
    if (!full && !pick) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setPick(null); setFull(false); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [full, pick]);

  const mine = useMemo(() => (telemetry?.positions || []).filter((p) => cleanSymbol(p.symbol) === symbol), [telemetry?.positions, symbol]);
  const times = useMemo(() => base.map((k) => k.time), [base]);
  const pending = Array.isArray(pend.data) ? pend.data : pend.data?.orders;
  const closed = Array.isArray(hist.data) ? hist.data : undefined;
  const perLot = spec?.tick_value && spec?.tick_size ? spec.tick_value / spec.tick_size : undefined;
  const trades = useMemo(() => tradeOverlays({
    symbol, times, digits: spec?.digits, perLot,
    positions: layers.positions ? mine : undefined,
    pending: layers.positions ? pending : undefined,
    closed: layers.history ? closed : undefined,
    since: Date.now() / 1000 - 30 * 86400,
  }), [symbol, times, spec?.digits, perLot, mine, pending, closed, layers.positions, layers.history]);

  const best = telemetry?.best_trades?.find((b) => b.symbol === symbol);
  const bestKey = best && JSON.stringify(best);
  const bestDraw = useMemo(() => bestTradeLines(layers.signal ? best : undefined, times, sec), [bestKey, layers.signal, times, sec]); // eslint-disable-line react-hooks/exhaustive-deps

  const levels = useMemo<PriceLevel[]>(() => {
    const out: PriceLevel[] = [...intel.lines, ...trades.levels];
    // The engine's plan only when it has no best trade here: two sets of entry lines read as two predictions.
    if (layers.signal && !best && eng && isFinite(eng.entry) && eng.entry > 0) {
      out.push({ price: eng.entry, label: `Engine ${eng.side} entry`, tone: "flat", dashed: true });
      out.push({ price: eng.stop_loss, label: "Engine SL", tone: "down", dashed: true });
      out.push({ price: eng.take_profit, label: "Engine TP", tone: "up", dashed: true });
    }
    return out;
  }, [intel.lines, trades.levels, eng, best, layers.signal]);

  const markers = useMemo<SeriesMarker<Time>[]>(
    () => [...trades.markers, ...intel.markers, ...bestDraw.markers].sort((a, b) => (a.time as number) - (b.time as number)), [trades.markers, intel.markers, bestDraw]);

  const tips = useMemo(() => {
    const m = new Map(intel.tips);
    trades.tips.forEach((v, k) => m.set(k, m.has(k) ? `${m.get(k)}\n${v}` : v));
    return m;
  }, [intel.tips, trades.tips]);

  const lines = useMemo<ChartLine[]>(() => {
    const out: ChartLine[] = [];
    if (layers.ema20) out.push({ id: "ema20", tone: "accent", label: "EMA 20", data: emaLine(candles, 20) });
    if (layers.ema50) out.push({ id: "ema50", tone: "warn", label: "EMA 50", data: emaLine(candles, 50) });
    if (layers.ema200) out.push({ id: "ema200", tone: "flat", label: "EMA 200", data: emaLine(candles, 200) });
    if (fc.f?.status === "ok") out.push(...bandLines(fc.f.band, fc.f.last_close));
    return [...out, ...bestDraw.lines];
  }, [candles, layers.ema20, layers.ema50, layers.ema200, fc.f, bestDraw]);

  const onPick = pick ? (p: number) => {
    const v = Number(p.toFixed(spec?.digits ?? 5));
    setDraft({ symbol, ...(pick === "sl" ? { sl: v } : { tp: v }), partial: true });
    setPick(null);
  } : undefined;

  const chg = last && prev ? ((last.close - prev.close) / prev.close) * 100 : undefined;
  const floating = mine.reduce((a, p) => a + (p.profit || 0), 0);
  const tickAge = quote?.time ? Date.now() / 1000 - quote.time : undefined;
  const barsProv = (res.data as { prov?: { kind?: string; note?: string } } | undefined)?.prov;
  const tool = (k: "sl" | "tp", label: string) => (
    <button type="button" className={`chip ${pick === k ? "on" : ""}`} aria-pressed={pick === k}
      title="Then click the chart at the price. It fills the order ticket; nothing is sent until you press the ticket's own button."
      onClick={() => setPick(pick === k ? null : k)}>{label}</button>
  );
  return (
    <>
    <BestSetups />
    <Card className={full ? "chart-card full" : "chart-card"}
      title={<span className="row" style={{ gap: 10 }}>{symbol}
        <span className="mono" style={{ fontWeight: 500 }}>{last ? price(last.close, spec?.digits) : ""}</span>
        {chg !== undefined && <span className={`mono ${tone(chg)}`} style={{ fontSize: 12.5 }}>{chg >= 0 ? "+" : ""}{chg.toFixed(2)}%</span>}
      </span>}
      sub={<span>
        {mine.length ? <>{mine.length} open · <span className={tone(floating)}>{signedMoney(floating)}</span></> : spec ? `${spec.asset_class.toLowerCase()} · ${spec.session_name}` : ""}
        {" · "}{tickAge === undefined ? "no live tick" : tickAge < 15 ? <span className="up">live tick</span>
          : `last tick ${new Date(quote!.time! * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}`}
      </span>}
      actions={<Seg value={tf} onChange={setTf} options={TFS.map((t) => ({ value: t, label: t }))} />}
      flush>
      <div className="chart-strip">
        <DirectionLine f={fc.f} />
        {best && best.timeframe !== tf && (
          <button type="button" className="btn sm" onClick={() => setTf(best.timeframe)}>{best.side} found on {best.timeframe} · Open</button>
        )}
        <div className="row wrap layer-bar" role="group" aria-label="Chart tools">
          {tool("sl", "Set stop")}
          {tool("tp", "Set target")}
          <button type="button" className={`chip ${full ? "on" : ""}`} aria-pressed={full} title={full ? "Esc also leaves full screen" : "Chart over the whole window"}
            onClick={() => setFull(!full)}>{full ? "Exit full screen" : "Full screen"}</button>
        </div>
        <details className="fold" style={{ flexBasis: "100%" }}>
          <summary>Layers and trend details</summary>
          <div className="stack" style={{ gap: 8, paddingTop: 6 }}>
          <LayerBar layers={layers} setLayers={setLayers} />
          {eng && <div className="row wrap" style={{ gap: 6 }}>
            {eng.regime && <Badge tone="accent">{String(eng.regime).replace(/_/g, " ").toLowerCase()}{eng.regime_confidence != null ? ` · ${Math.round(eng.regime_confidence * 100)}%` : ""}</Badge>}
            {MTF.filter((k) => eng.mtf?.[k]).map((k) => {
              const v = String(eng.mtf[k]).toUpperCase();
              return <span key={k} className={`badge ${v.includes("BULL") ? "up" : v.includes("BEAR") ? "down" : ""}`} title={`${k}: ${v}`}>{k} {v.includes("BULL") ? "▲" : v.includes("BEAR") ? "▼" : "•"}</span>;
            })}
            {layers.signal && eng.gate_chips.slice(0, 2).map((c) => <span key={c} className="badge down" title={c}>{c}</span>)}
          </div>}
          </div>
        </details>
      </div>
      {pick && <div className="chart-hint" role="status">Click the chart at the {pick === "sl" ? "stop" : "target"} price. It only fills the order ticket; nothing is sent. Esc cancels.</div>}
      <ErrorNote error={res.error && !candles.length ? `Chart data unavailable: ${res.error}` : !res.error && res.data && !candles.length && base === res.data.candles ? `Chart data unavailable: ${barsProv?.note || "the broker returned no bars"}` : null} onRetry={res.reload} />
      <CandleChart candles={candles} levels={levels} markers={markers} digits={spec?.digits} tips={tips} lines={lines}
        resetKey={`${symbol}|${tf}`} tfSec={sec} onPick={onPick} initialBars={100} />
      {layers.forecast && <ForecastStrip f={fc.f} error={fc.error} digits={spec?.digits} />}
      {layers.levels && <div className="chart-foot"><LevelList lv={intel.lv} symbol={symbol} market="FX" digits={spec?.digits} /></div>}
    </Card>
    <ChartRead symbol={symbol} market="FX" interval={tf} />
    </>
  );
}
