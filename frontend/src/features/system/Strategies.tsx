import { api } from "../../lib/api";
import type { Resource } from "../../lib/hooks";
import { useFeedback } from "../../components/feedback";
import { Badge, Card, ErrorNote, Loading, Seg, Stat, Switch } from "../../components/ui";
import { DivergingBars, EvidenceBar, Sparkline } from "../../components/viz";
import { cellNote, moduleLabel, moduleState } from "./logic";
import type { CfStats, LegacyRow, Mode, ModuleRow, StrategiesPayload, StyleCell, Version } from "./types";

const MODE_OPTS: { value: Mode; label: string }[] = [
  { value: "off", label: "Off" }, { value: "shadow", label: "Shadow" }, { value: "real", label: "Real" }, { value: "auto", label: "Auto" },
];
// A main-engine style is either on paper (scanned and scored, no orders) or real.
const STYLE_OPTS: { value: Mode; label: string }[] = [{ value: "shadow", label: "Paper" }, { value: "real", label: "Real" }];
const VERDICT = { edge: "edge confirmed", no_edge: "no edge", undecided: "undecided" } as const;
const money = (v?: number) => (v === undefined ? "–" : `${v >= 0 ? "+" : "−"}$${Math.abs(v).toFixed(2)}`);
const signed = (v: number, d = 2) => `${v >= 0 ? "+" : ""}${v.toFixed(d)}`;

/** One strategy module: what it is doing, the control, and the evidence Auto decides on. */
export function ModuleCard({ m, autoLive, onMode, onReset }: {
  m: ModuleRow; autoLive: boolean; onMode: (mode: Mode) => void; onReset: () => void;
}) {
  const st = moduleState(m);
  const a = m.allocator;
  return (
    <section className="card tile-card">
      <header className="row between wrap">
        <h3>{moduleLabel(m.module)}</h3>
        <Badge tone={st.tone} dot>{st.text}</Badge>
      </header>
      <Seg full value={m.mode} options={MODE_OPTS} onChange={(v) => v !== m.mode && onMode(v)} />
      {!m.real_now && m.why && m.mode !== "off" && <p className="faint small">{m.why}</p>}
      {m.kill_switch && (
        <div className="alert down small row wrap">
          <span className="grow">Kill switch: {m.kill_switch.reason}</span>
          <button className="btn sm" onClick={onReset}>Reset</button>
        </div>
      )}

      {a && (
        <div className="stack tight">
          <div className="row between small"><span className="muted">Chance the edge is real</span><b className="mono">{Math.round(a.p_positive * 100)}%</b></div>
          <EvidenceBar p={a.p_positive} label={`${moduleLabel(m.module)}: chance the edge is real`} />
          <p className="faint small">
            {a.explanation ?? `${a.trades} shadow trade${a.trades === 1 ? "" : "s"} so far. Auto ${autoLive ? "stops" : "would stop"} a module after 20 trades under 20%, and ${autoLive ? "starts" : "would start"} one after 40 trades over 90%.`}
          </p>
        </div>
      )}

      <div className="stack tight">
        <div className="row between small">
          <span className="muted">Shadow journal</span>
          <span className="mono">{m.shadow.trades} trades · {signed(m.shadow.sum_pct)}%</span>
        </div>
        <Sparkline values={m.shadow.curve} height={34} label={`${moduleLabel(m.module)} shadow result over ${m.shadow.trades} trades, total ${signed(m.shadow.sum_pct)} percent`} />
      </div>

      <div className="row between small">
        <span className="muted">Real trades</span>
        <span className="mono">{m.real.error ? "–" : `${m.real.closed} closed · ${money(m.real.pnl)}${m.real.open ? ` · ${m.real.open} open` : ""}`}</span>
      </div>

      <details className="fold">
        <summary>Show more</summary>
        <dl className="kv">
          <dt>Research test</dt><dd><Badge tone={m.gate === "PASSED" ? "up" : "down"}>{m.gate === "PASSED" ? "Passed" : "Failed"}</Badge></dd>
          <dt>Live evidence</dt><dd>{VERDICT[m.evidence.verdict]} · {m.evidence.trades} trades</dd>
          <dt>Smallest account</dt><dd>{m.needs_equity ? `$${m.needs_equity}` : "–"}</dd>
        </dl>
        {m.note && <p className="faint small">{m.note}</p>}
      </details>
    </section>
  );
}

const cfRow = (l: LegacyRow, s?: CfStats) => ({
  label: l.module.replace("legacy:", "").replace("_", " ").toLowerCase(), value: s ? s.mean_R : null,
  display: s ? `${signed(s.mean_R)}R` : "", title: s ? `${s.n} setups · ${s.win_pct}% winners` : "not tracked",
});

/** A style's measured record per symbol, from the daily calibration: mean R as a bar, and where each stands. */
export function StyleCells({ cells }: { cells?: StyleCell[] }) {
  if (!cells?.length) return null;
  const earned = cells.filter((c) => c.state === "earned").length;
  return (
    <details className="fold inline" style={{ flexBasis: "100%" }}>
      <summary>Per symbol ({cells.length}){earned ? ` · ${earned} earned real` : ""}</summary>
      <DivergingBars label="Measured result per symbol in R, if every would-send setup had been traded"
        rows={cells.map((c) => ({ label: c.symbol, value: c.mean_r, display: `${signed(c.mean_r)}R`,
          title: `${c.n} scored setups · ${cellNote(c)}` }))} />
      <div className="stack tight" style={{ marginTop: 6 }}>
        {cells.map((c) => <div key={c.symbol} className="faint small"><b>{c.symbol}</b> {cellNote(c)}</div>)}
      </div>
    </details>
  );
}

/** System › Strategies: what each strategy is doing, who decides (you or Auto), and the evidence. */
export function Strategies({ res }: { res: Resource<StrategiesPayload> }) {
  const { run } = useFeedback();
  if (!res.data) return res.error ? <ErrorNote error={res.error} onRetry={res.reload} /> : <Loading rows={6} />;
  const d = res.data;
  const autoLive = d.auto_live ?? d.allocator_validated;
  const post = (name: string, mode: Mode, gate: string) =>
    api.post("/api/action/set_strategy_mode", { name, mode, confirm_unproven: mode === "real" && gate !== "PASSED" });

  const setMode = (name: string, label: string, mode: Mode, gate: string, from: Mode) => {
    const unproven = gate !== "PASSED";
    const autoStops = mode === "auto" && !autoLive;   // Auto sends nothing here: a Real module would stop trading
    return run(() => post(name, mode, gate), {
      success: `${label}: ${mode}`,
      confirm: mode === "real" ? (unproven
        ? { title: `Trade real money on ${label}?`, danger: true, confirmLabel: "Trade an unproven rule",
            body: "This rule failed the research test. Real mode sends orders with real money on it. The kill switch and the position cap still apply." }
        : { title: `Allow real orders for ${label}?`, confirmLabel: "Allow real orders",
            body: "The module sends orders inside the shared risk gates and the position cap. Its shadow journal keeps running." })
        : mode === "auto" ? (autoStops
          ? { title: `${from === "real" ? "Stop real trading on" : "Set"} ${label} to Auto?`, danger: from === "real", confirmLabel: "Set to Auto",
              body: "Auto sends no real orders on this engine: its allocator failed its walk-forward test and the engine is not on a demo account. The module would only shadow-trade." }
          : { title: `Let Auto manage ${label}?`, confirmLabel: "Set to Auto",
              body: "Auto keeps the module as it is now, then decides by itself: it stops real orders after 20 shadow trades with under a 20% chance of an edge, and starts them after 40 trades with over 90% (only for a rule that passed research). The allocator behind it failed its walk-forward test, so on this demo account this is practice. The kill switch still wins." })
        : undefined,
    }).then(res.reload);
  };

  const running = d.modules.filter((m) => m.mode !== "off");
  const allAuto = running.length > 0 && running.every((m) => m.mode === "auto");
  const setAll = (on: boolean) => run(async () => {
    for (const m of running) {
      // Off: each module keeps the state Auto holds it in, and stops changing by itself.
      const to: Mode = on ? "auto" : m.allocator?.state === "real" ? "real" : "shadow";
      if (m.mode !== to && (on || m.mode === "auto")) await post(m.module, to, m.gate);
    }
  }, {
    success: on ? "Auto now manages the strategies" : "Strategies are back under manual control",
    confirm: on
      ? { title: "Let Auto manage every strategy?", danger: !autoLive, confirmLabel: "Turn Auto on",
          body: autoLive
            ? "Each running strategy keeps its current state, then Auto decides real or shadow from its results (stop after 20 trades under 20%, start after 40 over 90%). The allocator failed its walk-forward test: on this demo account this is practice. With only a few shadow trades recorded, expect no change for weeks. Kill switches still apply."
            : "Auto sends no real orders on this engine (unvalidated allocator, not a demo account). Strategies now trading for real would stop." }
      : { title: "Take the strategies back?", confirmLabel: "Turn Auto off",
          body: "Each strategy keeps the state Auto has it in now (real or shadow) and stops changing by itself." },
  }).then(res.reload);

  const resetKill = (name: string, label: string) => run(() => api.post("/api/action/reset_kill_switch", { name }), {
    success: `${label}: kill switch reset`,
    confirm: { title: `Reset the kill switch for ${label}?`, confirmLabel: "Reset",
      body: "Real mode becomes possible again. The losing streak or drawdown that tripped it is still in the journal." },
  }).then(res.reload);

  const rollback = (v: Version) => run(() => api.post("/api/action/rollback_settings", { version: v.version }), {
    success: `Settings restored to ${v.version}`,
    confirm: { title: `Restore settings ${v.version}?`, danger: true, confirmLabel: "Restore",
      body: <>The whole <span className="mono">config/settings.json</span> returns to this version. Strategy modes apply now; other settings apply at the next engine restart.</> },
  }).then(res.reload);

  const open = d.modules.reduce((n, m) => n + (m.real.open || 0), 0);
  const engineOn = d.legacy.some((l) => l.mode === "real");
  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="grid cols-4">
        <Stat label="Sending real orders" value={d.modules.filter((m) => m.real_now).length} hint={`of ${d.modules.length} strategies`} />
        <Stat label="Shadow only" value={running.filter((m) => !m.real_now && !m.kill_switch).length} hint="paper journal, no orders" />
        <Stat label="Stopped by kill switch" value={d.modules.filter((m) => m.kill_switch).length} tone={d.modules.some((m) => m.kill_switch) ? "down" : undefined} hint="reset on the strategy's card" />
        <Stat label="Real positions open" value={`${open} / ${d.max_real_positions || "∞"}`} hint="shared cap across strategies" />
      </div>

      <Card title="Strategies" sub={autoLive
        ? "Auto decides real or shadow from each strategy's own results. Its allocator is not validated, so it acts on the demo account only."
        : "Auto is shadow only on this engine: its allocator failed its walk-forward test."}
        actions={<label className="row small"><span className="muted">Let Auto manage all</span>
          <Switch checked={allAuto} onChange={setAll} label="Let Auto manage every strategy" /></label>}>
        <div className="card-grid">
          {d.modules.map((m) => (
            <ModuleCard key={m.module} m={m} autoLive={autoLive}
              onMode={(v) => setMode(m.module, moduleLabel(m.module), v, m.gate, m.mode)} onReset={() => resetKill(m.module, moduleLabel(m.module))} />
          ))}
        </div>
      </Card>

      <Card title="Main engine styles" sub={`${engineOn ? "The main engine sends orders for the styles set to Real." : "The main engine is off: no style is set to Real."} Every style failed the research test; Real here is your demo practice choice.`}>
        <div className="grid cols-2">
          <div className="list">
            {d.legacy.map((l) => {
              const style = l.module.replace("legacy:", "");
              return (
                <div key={l.module} className="list-item wrap">
                  <span className="grow"><b>{style.replace("_", " ").toLowerCase()}</b>{l.note && <div className="faint small">{l.note}</div>}</span>
                  {l.mode === "off" ? <Badge tone="flat">Not scanned</Badge>
                    : <Seg value={l.mode} options={STYLE_OPTS}
                        onChange={(v) => v !== l.mode && setMode(l.module, `${style.replace("_", " ").toLowerCase()} style`, v, "FAILED", l.mode)} />}
                  <StyleCells cells={l.cells} />
                </div>
              );
            })}
          </div>
          <div className="stack tight">
            <div className="muted small">Average result if every setup the engine called ready had been traded</div>
            <DivergingBars label="Average result per style if its ready setups had been traded, in R" rows={d.legacy.map((l) => cfRow(l, l.counterfactual?.engine_ready))} />
            <div className="faint small">Counted one trade at a time per symbol. A few weeks of trades is not evidence.</div>
          </div>
        </div>
      </Card>

      <details className="fold card">
        <summary>Settings history ({d.settings_versions.length})</summary>
        <div className="list">
          {d.settings_versions.length === 0 && <div className="list-item faint">No versions yet: the first change freezes today's file as v1.</div>}
          {d.settings_versions.map((v) => (
            <div key={v.version} className="list-item">
              <span className="mono" style={{ width: 48 }}>{v.version}</span>
              <span className="grow">{v.reason}<div className="faint small">{v.created} · {v.author}</div></span>
              {v.active ? <Badge tone="accent">Active</Badge> : <button className="btn sm" onClick={() => rollback(v)}>Restore</button>}
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}
