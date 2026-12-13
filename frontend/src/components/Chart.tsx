import { useEffect, useRef } from "react";
import {
  createChart, ColorType, CrosshairMode, IChartApi, IPriceLine, ISeriesApi, LineStyle, SeriesMarker, Time, UTCTimestamp,
} from "lightweight-charts";
import { price as fmtPrice } from "../lib/format";
import { appendFrom } from "../features/trade/chartModel";

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function baseOptions() {
  return {
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: css("--text-3"), fontFamily: css("--font") },
    grid: { vertLines: { color: css("--line") }, horzLines: { color: css("--line") } },
    rightPriceScale: { borderColor: css("--line") },
    timeScale: { borderColor: css("--line"), timeVisible: true, secondsVisible: false },
    crosshair: { mode: CrosshairMode.Normal },
    autoSize: true,
  };
}

export interface Candle { time: number; open: number; high: number; low: number; close: number; volume?: number }
export interface PriceLevel { price: number; label: string; tone: "up" | "down" | "accent" | "warn" | "flat"; dashed?: boolean }
/** An extra line over the candles (a moving average, a forecast range). A label shows it on the price axis. */
export interface ChartLine { id: string; tone: PriceLevel["tone"]; data: { time: number; value: number }[]; dashed?: boolean; dotted?: boolean; label?: string }

const toneColor = (t: PriceLevel["tone"]) => css(t === "accent" ? "--accent" : t === "flat" ? "--text-3" : `--${t}`);
const two = (n: number) => String(n).padStart(2, "0");
const clock = (s: number) => (s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}` : `${Math.floor(s / 60)}:${two(s % 60)}`);

export function CandleChart({ candles, levels, markers, digits, tips, lines, resetKey, tfSec, onPick, initialBars }: {
  candles: Candle[]; levels: PriceLevel[]; markers?: SeriesMarker<Time>[]; digits?: number;
  /** Hover text per bar time (epoch s), e.g. a pattern marker's historical stats. */
  tips?: Map<number, string>;
  lines?: ChartLine[];
  /** Changes when the chart shows something else (symbol, timeframe): the bars are loaded whole and fitted again. */
  resetKey?: string;
  /** Bar length in seconds; shows the time left in the forming bar. */
  tfSec?: number;
  /** When set, the next click on the chart reports the price under the cursor. */
  onPick?: (price: number) => void;
  /** Open on the last N bars (the rest is a scroll or "Fit" away) instead of squeezing every loaded bar in. */
  initialBars?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const tip = useRef<HTMLDivElement>(null);
  const read = useRef<HTMLSpanElement>(null);
  const left = useRef<HTMLSpanElement>(null);
  const live = useRef({ tips, candles, digits, tfSec, onPick, initialBars });
  live.current = { tips, candles, digits, tfSec, onPick, initialBars };
  const chart = useRef<IChartApi>();
  const series = useRef<ISeriesApi<"Candlestick">>();
  const vol = useRef<ISeriesApi<"Histogram">>();
  const priceLines = useRef<IPriceLine[]>([]);
  const extra = useRef(new Map<string, ISeriesApi<"Line">>());
  const prev = useRef<{ key?: string; candles: Candle[] }>();
  const hover = useRef<Candle>();

  /** Readout: the bar under the cursor, or the forming bar when the cursor is off the chart. */
  const paint = () => {
    const { candles: cs, digits: d } = live.current;
    const k = hover.current || cs[cs.length - 1];
    if (!read.current) return;
    if (!k) { read.current.textContent = ""; return; }
    const chg = k.open ? ((k.close - k.open) / k.open) * 100 : 0;
    read.current.textContent = `O ${fmtPrice(k.open, d)}  H ${fmtPrice(k.high, d)}  L ${fmtPrice(k.low, d)}  C ${fmtPrice(k.close, d)}  ${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%${k.volume ? `  Vol ${Math.round(k.volume).toLocaleString()}` : ""}`;
  };

  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, baseOptions());
    const up = css("--up"), down = css("--down");
    series.current = c.addCandlestickSeries({ upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false });
    vol.current = c.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: css("--surface-3") });
    c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    chart.current = c;
    c.subscribeCrosshairMove((p) => {
      const k = p.time !== undefined && series.current ? (p.seriesData.get(series.current) as Candle | undefined) : undefined;
      const v = vol.current ? (p.seriesData.get(vol.current) as { value?: number } | undefined) : undefined;
      hover.current = k && k.open !== undefined ? { ...k, volume: v?.value } : undefined;
      paint();
      const el = tip.current;
      const text = p.time !== undefined ? live.current.tips?.get(p.time as number) : undefined;
      if (!el) return;
      if (!text || !p.point) { el.style.display = "none"; return; }
      el.textContent = text;
      el.style.display = "block";
      el.style.left = `${Math.max(4, Math.min(p.point.x + 12, (box.current?.clientWidth || 300) - 244))}px`;
      el.style.top = `${Math.max(4, p.point.y - 40)}px`;
    });
    c.subscribeClick((p) => {
      const pick = live.current.onPick;
      const v = pick && p.point ? series.current?.coordinateToPrice(p.point.y) : null;
      if (pick && v !== null && v !== undefined) pick(v as number);
    });
    const timer = window.setInterval(() => {
      const { candles: cs, tfSec: tf } = live.current;
      const last = cs[cs.length - 1];
      const s = last && tf ? Math.round(last.time + tf - Date.now() / 1000) : 0;
      if (left.current) left.current.textContent = tf && s > 0 && s <= tf ? `bar closes in ${clock(s)}` : "";
    }, 1000);
    const obs = new MutationObserver(() => c.applyOptions(baseOptions()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      window.clearInterval(timer);
      obs.disconnect();
      c.remove();
      chart.current = undefined;
      prev.current = undefined;
      hover.current = undefined;
      priceLines.current = [];
      extra.current = new Map();
    };
  }, []);

  useEffect(() => {
    const s = series.current, v = vol.current;
    if (!s || !v) return;
    const upSoft = css("--up-soft"), downSoft = css("--down-soft");
    const bar = (k: Candle) => ({ time: k.time as UTCTimestamp, open: k.open, high: k.high, low: k.low, close: k.close });
    const vbar = (k: Candle) => ({ time: k.time as UTCTimestamp, value: k.volume || 0, color: k.close >= k.open ? upSoft : downSoft });
    const p = prev.current;
    // A moved or new last bar is sent as an update, so the zoom and scroll position stay where the user put them.
    const from = p && p.key === resetKey ? appendFrom(p.candles, candles) : -1;
    if (from >= 0) {
      for (let i = from; i < candles.length; i++) { s.update(bar(candles[i])); v.update(vbar(candles[i])); }
    } else {
      s.setData(candles.map(bar));
      v.setData(candles.map(vbar));
      if (candles.length && (!p || p.key !== resetKey || !p.candles.length)) {
        const n = candles.length, show = live.current.initialBars, ts = chart.current?.timeScale();
        // Room on the right for 14 future bars (a forecast range) plus about 130 px that the level labels cover.
        const px = Math.max(1, ((ts?.width() || 480) - 130) / ((show || 0) + 14));
        if (show && n > show) ts?.setVisibleLogicalRange({ from: n - show, to: n + 14 + 130 / px });
        else ts?.fitContent();
      }
    }
    prev.current = { key: resetKey, candles };
    paint();
  }, [candles, resetKey]);

  useEffect(() => {
    if (digits !== undefined) series.current?.applyOptions({ priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits } });
  }, [digits]);

  useEffect(() => {
    const s = series.current;
    if (!s) return;
    const want = levels.filter((l) => l.price > 0).map((l) => ({
      price: l.price, color: toneColor(l.tone), lineWidth: 1 as const, lineStyle: l.dashed ? LineStyle.Dashed : LineStyle.Solid, axisLabelVisible: true, title: l.label }));
    // Same set of lines (a running profit in a label, a trailed stop): move them in place.
    if (want.length === priceLines.current.length) want.forEach((o, i) => priceLines.current[i].applyOptions(o));
    else {
      priceLines.current.forEach((l) => s.removePriceLine(l));
      priceLines.current = want.map((o) => s.createPriceLine(o));
    }
  }, [levels]);

  useEffect(() => {
    // Only markers on a bar the chart actually has (overlays may span more history than is drawn).
    const have = new Set(candles.map((k) => k.time));
    series.current?.setMarkers((markers || []).filter((m) => have.has(m.time as number)));
  }, [markers, candles]);

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const keep = new Set((lines || []).map((l) => l.id));
    for (const [id, s] of extra.current) if (!keep.has(id)) { c.removeSeries(s); extra.current.delete(id); }
    for (const l of lines || []) {
      let s = extra.current.get(l.id);
      if (!s) {
        s = c.addLineSeries({ lineWidth: 1, priceLineVisible: false, crosshairMarkerVisible: false });
        extra.current.set(l.id, s);
      }
      s.applyOptions({ color: toneColor(l.tone), lineWidth: l.dotted ? 2 : 1, lineStyle: l.dotted ? LineStyle.Dotted : l.dashed ? LineStyle.Dashed : LineStyle.Solid, lastValueVisible: !!l.label, title: l.label || "",
        ...(digits !== undefined ? { priceFormat: { type: "price" as const, precision: digits, minMove: 1 / 10 ** digits } } : {}) });
      s.setData(l.data.map((d) => ({ time: d.time as UTCTimestamp, value: d.value })));
    }
  }, [lines, digits]);

  return (
    <div ref={box} className={`chart-box ${onPick ? "picking" : ""}`}>
      <div className="chart-readout">
        <button type="button" className="chip" title="Show all loaded bars" onClick={() => chart.current?.timeScale().fitContent()}>Fit</button>
        <span ref={read} className="mono" />
        <span ref={left} className="mono faint" />
      </div>
      <div ref={tip} className="chart-tip" role="tooltip" />
    </div>
  );
}

/** Area/line series over time (equity curve, drawdown). Values are {time: epoch seconds, value}. */
export function LineChart({ data, tone = "accent", height, baseline }: {
  data: { time: number; value: number }[]; tone?: "accent" | "up" | "down"; height?: number; baseline?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, { ...baseOptions(), handleScroll: false, handleScale: false });
    const col = css(tone === "accent" ? "--accent" : `--${tone}`);
    const s = baseline
      ? c.addBaselineSeries({ baseValue: { type: "price", price: 0 }, topLineColor: css("--up"), bottomLineColor: css("--down"),
          topFillColor1: css("--up-soft"), topFillColor2: "transparent", bottomFillColor1: "transparent", bottomFillColor2: css("--down-soft"), lineWidth: 2 })
      : c.addAreaSeries({ lineColor: col, topColor: col + "55", bottomColor: col + "05", lineWidth: 2 });
    // Several trades can share a second; the chart needs strictly increasing times.
    const seen = new Map<number, number>();
    for (const p of data) seen.set(p.time, p.value);
    s.setData([...seen.entries()].sort((a, b) => a[0] - b[0]).map(([t, v]) => ({ time: t as UTCTimestamp, value: v })));
    c.timeScale().fitContent();
    const obs = new MutationObserver(() => c.applyOptions(baseOptions()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      obs.disconnect();
      c.remove();
    };
  }, [data, tone, baseline]);
  return <div ref={box} className="chart-box sm" style={height ? { height } : undefined} />;
}
