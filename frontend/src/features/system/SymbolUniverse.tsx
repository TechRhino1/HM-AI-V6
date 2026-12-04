import { useState } from "react";
import { api } from "../../lib/api";
import { usePoll } from "../../lib/hooks";
import { useStore } from "../../state/store";
import { useFeedback } from "../../components/feedback";
import { Badge, Card, Empty, Meter, Stat, Switch } from "../../components/ui";
import { DivergingBars } from "../../components/viz";
import { autoRow } from "../signals/AutoPicks";
import type { AutoResp, AutoRow } from "../signals/AutoPicks";
import type { StrategyRoute, SymbolIntel } from "../../lib/types";

const CLASSES = ["ALL", "FOREX", "COMMODITY", "CRYPTO", "INDEX"];

/** The symbol list only feeds the legacy engine; say so when that engine sends no orders. */
export function DispatchNotice({ routes }: { routes: StrategyRoute[] }) {
  const real = routes.filter((r) => r.real);
  return (
    <div className={`alert ${real.length ? "warn" : "down"}`} style={{ fontSize: 12.5, marginBottom: 10 }}>
      <b>The main engine is off (shadow only).</b> It still scans the symbols in this list, but sends no orders: it failed
      the research test (it loses money after broker costs). To turn it on, set a style to Real under System › Strategies › Main engine styles.{" "}
      {real.length
        ? <>Real orders come from the strategies: {real.map((r) => `${r.module} (${r.market})`).join(", ")}.</>
        : <><b>No real orders on any symbol right now.</b> Every strategy is shadow-only
          {routes.length ? <> ({routes.map((r) => `${r.module}: ${r.why}`).join("; ")})</> : null}. Set a strategy to Real in System › Strategies to trade.</>}
    </div>
  );
}

/** One symbol: is it scanned, is its market open, can it trade for real and why not, and what the
 *  automatic style picker decided for it on the last sweep. */
export function SymbolCard({ s, auto, overrides, onToggle }: {
  s: SymbolIntel; auto?: AutoRow; overrides: number; onToggle: (on: boolean) => void;
}) {
  const wide = s.spread_pips > s.max_spread_pips;
  const a = auto ? autoRow(auto) : null;
  return (
    <div className={`tile ${s.is_enabled ? "" : "off"}`}>
      <div className="row between">
        <span><b>{s.symbol}</b> <span className="faint small">{s.asset_class.toLowerCase()}</span></span>
        <Switch checked={s.is_enabled} onChange={onToggle} label={`Scan ${s.symbol}`} />
      </div>
      <div className="row wrap">
        <Badge tone={s.is_open ? "up" : "flat"} dot>{s.is_open ? s.session_name.toLowerCase() : "market closed"}</Badge>
        {s.orders && <Badge tone={s.orders.real ? "up" : "flat"} dot>{s.orders.real ? `Real: ${s.orders.via.join(", ")}` : "Shadow only"}</Badge>}
      </div>
      <div className="meter-row">
        <span className="muted">Spread</span>
        <Meter value={s.spread_pips} max={s.max_spread_pips || 1} tone={wide ? "danger" : "good"} />
        <span className={`mono ${wide ? "down" : ""}`}>{s.spread_pips} / {s.max_spread_pips}{wide ? " too wide" : ""}</span>
      </div>
      {a && (
        <div className="small">
          <span className="muted">Auto pick: </span><Badge tone={a.actionTone}>{a.actionLabel}</Badge>{" "}
          {[a.style, auto?.pick.bias?.toLowerCase(), a.size].filter(Boolean).join(" · ")}
          <div className="faint">{a.record}{a.reason && auto?.action !== "TRADE" ? ` · ${a.reason}` : ""}</div>
        </div>
      )}
      {overrides > 0 && <div className="faint small">Evidence says off for {overrides} style{overrides === 1 ? "" : "s"}; trading on your demo override.</div>}
      {s.orders && s.orders.why.length > 0 && (
        <details className="fold inline">
          <summary>Why not more ({s.orders.why.length})</summary>
          {s.orders.why.map((w) => <div key={w} className="faint small">{w}</div>)}
        </details>
      )}
    </div>
  );
}

/** Which symbols the engine scans and trades. Changes are persisted by the server. */
export function SymbolUniverse() {
  const { symbols, autoTune, reloadSymbols } = useStore();
  const { run } = useFeedback();
  const [cls, setCls] = useState("ALL");
  const auto = usePoll<AutoResp>("/api/intelligence/auto-style", 30000);
  // Only the demo overrides are read here; they change with the settings file, not with the market.
  const mon = usePoll<{ config?: { gates?: { deployment_overrides?: { symbol: string }[] } } }>("/api/monitor", 300000);
  const list = symbols.filter((s) => cls === "ALL" || s.asset_class === cls);
  const byAuto = new Map((auto.data?.symbols || []).map((r) => [r.symbol, r]));
  const overrides = (mon.data?.config?.gates?.deployment_overrides || []).reduce<Record<string, number>>(
    (m, o) => ({ ...m, [o.symbol]: (m[o.symbol] || 0) + 1 }), {});

  const toggle = (symbol: string, enabled: boolean) =>
    run(() => api.post("/api/action/toggle_symbol", { symbol, enabled }), { success: `${symbol} ${enabled ? "enabled" : "disabled"}` }).then(reloadSymbols);

  const batch = (action: "ENABLE_ALL" | "DISABLE_ALL" | "AUTO_TUNE") =>
    run(() => api.post("/api/action/batch_symbols", { action, asset_class: cls, mode: "DYNAMIC" }), {
      success: action === "AUTO_TUNE" ? "Tuning applied" : `${action === "ENABLE_ALL" ? "Enabled" : "Disabled"} ${cls === "ALL" ? "all symbols" : cls.toLowerCase()}`,
      confirm: { title: action === "AUTO_TUNE" ? "Tune the symbol list now?" : `${action === "ENABLE_ALL" ? "Enable" : "Disable"} ${cls === "ALL" ? "every symbol" : `all ${cls.toLowerCase()}`}?`,
        body: action === "AUTO_TUNE"
          ? "Keeps the symbols whose recent closed trades, weighed against their backtest, are not losing (at most 8 symbols and 3 US-dollar pairs), and saves the list."
          : "The engine's symbol list is saved and takes effect on the next scan." },
    }).then(reloadSymbols);

  const setAuto = (on: boolean) =>
    run(() => api.post("/api/action/batch_symbols", { action: "SET_AUTO_TUNE", auto_tune: on ? "dynamic" : "off" }), {
      success: on ? "Auto now tunes the symbol list every 30 min" : "The symbol list is yours again",
      confirm: on ? { title: "Let Auto choose the symbols?", confirmLabel: "Turn Auto on",
        body: "Every 30 minutes the engine keeps the symbols whose live results, weighed against their backtest, are not losing: at most 8 symbols and 3 US-dollar pairs. The list can shrink, and a symbol you switch on by hand can be switched off again at the next run." } : undefined,
    }).then(reloadSymbols);

  const last = autoTune.last;
  const scored = (last?.details || []).filter((d) => d.edge_r != null).sort((a, b) => (b.edge_r ?? 0) - (a.edge_r ?? 0));
  const unscored = (last?.details || []).filter((d) => d.edge_r == null);
  const dynamic = autoTune.mode === "dynamic";

  return (
    <>
    <div className="grid cols-4">
      <Stat label="In the scan list" value={`${symbols.filter((s) => s.is_enabled).length} / ${symbols.length}`} hint={dynamic ? "chosen by Auto" : "chosen by you"} />
      <Stat label="Can send real orders now" value={symbols.filter((s) => s.orders?.real).length} hint="through the engine or a strategy" />
      <Stat label="Markets open" value={symbols.filter((s) => s.is_open).length} hint={`of ${symbols.length}`} />
      <Stat label="Spread too wide" value={symbols.filter((s) => s.spread_pips > s.max_spread_pips).length} tone={symbols.some((s) => s.spread_pips > s.max_spread_pips) ? "warn" : undefined} hint="no entries while it lasts" />
    </div>

    <Card title="Symbol tuning" sub={dynamic ? "Auto re-checks the list every 30 minutes and changes it only when the evidence does" : "Manual: the list changes only when you change it or press Run now"}
      actions={
        <div className="row wrap" style={{ gap: 8, alignItems: "center" }}>
          <button className="btn sm" onClick={() => batch("AUTO_TUNE")}>Run now{cls === "ALL" ? "" : ` (${cls.toLowerCase()})`}</button>
          <label className="row small"><span className="muted">Let Auto choose</span>
            <Switch checked={dynamic} onChange={setAuto} label="Let Auto choose the symbols every 30 minutes" /></label>
        </div>
      }>
      {!autoTune.engineDispatch && <DispatchNotice routes={autoTune.routes} />}
      {!last ? <Empty title="No tuning run yet">Results appear here after the first run. They are kept until the engine restarts.</Empty> : (
        <div className="stack">
          <div className="muted small">
            Last run {new Date(last.at * 1000).toLocaleString()} · {last.trigger === "schedule" ? "by Auto" : "by you"} · {last.changed ? "list changed" : "no change"}
          </div>
          {scored.length > 0 && <>
            <div className="muted small">Edge per symbol: live result per trade, weighed against its backtest (R)</div>
            <DivergingBars label="Edge per symbol in R" rows={scored.map((d) => ({ label: `${d.symbol}${d.status === "ACTIVATED" ? "" : " (off)"}`,
              value: d.edge_r ?? null, display: `${(d.edge_r ?? 0) >= 0 ? "+" : ""}${(d.edge_r ?? 0).toFixed(2)}R`, title: d.reason }))} />
          </>}
          {unscored.length > 0 && (
            <details className="fold inline">
              <summary>{unscored.length} symbol{unscored.length === 1 ? "" : "s"} decided without an edge figure</summary>
              {unscored.map((d) => <div key={d.symbol} className="small"><b>{d.symbol}</b> <Badge tone={d.status === "ACTIVATED" ? "up" : "flat"}>{d.status === "ACTIVATED" ? "on" : "off"}</Badge> <span className="faint">{d.reason}</span></div>)}
            </details>
          )}
        </div>
      )}
    </Card>

    <Card title="Symbols" sub="Switch a symbol off to stop the main engine scanning it"
      actions={
        <div className="row wrap" style={{ gap: 6 }}>
          {CLASSES.map((c) => <button key={c} className={`chip ${cls === c ? "on" : ""}`} onClick={() => setCls(c)}>{c === "ALL" ? "All" : c.toLowerCase()}</button>)}
          <button className="btn sm" onClick={() => batch("ENABLE_ALL")}>Enable all</button>
          <button className="btn sm" onClick={() => batch("DISABLE_ALL")}>Disable all</button>
        </div>
      }>
      {!list.length ? <Empty title="No symbols" /> : (
        <div className="tile-grid wide">
          {list.map((s) => <SymbolCard key={s.symbol} s={s} auto={byAuto.get(s.symbol) ?? byAuto.get(s.canonical)} overrides={overrides[s.canonical] ?? overrides[s.symbol] ?? 0}
            onToggle={(v) => toggle(s.symbol, v)} />)}
        </div>
      )}
    </Card>
    </>
  );
}
