import { api } from "../../lib/api";
import { usePoll } from "../../lib/hooks";
import { useFeedback } from "../../components/feedback";
import { Badge, Card, Loading, Seg } from "../../components/ui";

type Mode = "off" | "shadow" | "real" | "auto";
interface Evidence { verdict: "edge" | "no_edge" | "undecided"; trades: number; llr: number }
interface ModuleRow {
  module: string; real_now?: boolean; why?: string; strategy: string; mode: Mode; gate: "PASSED" | "FAILED"; needs_equity: number | null; note: string;
  kill_switch: { reason: string; tripped_utc: string } | null; evidence: Evidence;
  shadow: { trades: number; sum_pct: number }; real: { closed?: number; pnl?: number; open?: number; error?: string };
  allocator: { state: "real" | "shadow" | null; p_positive: number; trades: number; validated: boolean; explanation?: string } | null;
}
interface CfStats { n: number; mean_R: number; win_pct: number }
interface LegacyRow { module: string; mode: Mode; gate: string; note: string;
  counterfactual?: { engine_ready?: CfStats; engine_rejected?: CfStats } | null }
interface Version { version: string; active: boolean; created?: string; reason?: string; author?: string }
interface Payload { modules: ModuleRow[]; legacy: LegacyRow[]; max_real_positions: number; settings_versions: Version[]; allocator_validated: boolean }

const LABEL: Record<string, string> = {
  gold_asia: "Gold Asia session", index_ibs: "Index IBS (D1)", usdjpy_carry: "USDJPY carry (H1)", index_dipbuy: "Index dip-buy (D1)",
};
const MODE_OPTS: { value: Mode; label: string }[] = [
  { value: "off", label: "Off" }, { value: "shadow", label: "Shadow" }, { value: "real", label: "Real" }, { value: "auto", label: "Auto" },
];
const EVIDENCE: Record<Evidence["verdict"], { tone: "up" | "down" | "flat"; text: string }> = {
  edge: { tone: "up", text: "Edge confirmed" }, no_edge: { tone: "down", text: "No edge" }, undecided: { tone: "flat", text: "Undecided" },
};
const money = (v?: number) => (v === undefined ? "–" : `${v >= 0 ? "+" : "−"}$${Math.abs(v).toFixed(2)}`);

/** System › Strategies: run mode per strategy module and legacy style, kill switches, settings history. */
export function Strategies() {
  const res = usePoll<Payload>("/api/strategies", 15000);
  const { run } = useFeedback();
  if (!res.data) return <Loading rows={6} />;
  const d = res.data;

  const setMode = (name: string, label: string, mode: Mode, gate: string, from: Mode) => {
    const unproven = gate !== "PASSED";
    const real = mode === "real";
    // Auto sends no real order until the allocator is validated: switching a Real module to Auto stops its trading.
    const autoStops = mode === "auto" && !d?.allocator_validated;
    return run(() => api.post("/api/action/set_strategy_mode", { name, mode, confirm_unproven: real && unproven }), {
      success: `${label}: ${mode}`,
      confirm: real ? (unproven
        ? { title: `Trade real money on ${label}?`, danger: true, confirmLabel: "Trade an unproven rule",
            body: "This rule failed the research gate. Real mode sends orders with real money on it. The kill switch and the one-position cap still apply." }
        : { title: `Allow real orders for ${label}?`, confirmLabel: "Allow real orders",
            body: "The module sends orders inside the shared risk gates and the one-position cap. Its shadow journal keeps running." })
        : autoStops
          ? { title: `${from === "real" ? "Stop real trading on" : "Set"} ${label} to Auto?`, danger: from === "real", confirmLabel: "Set to Auto",
              body: "Auto sends no real orders while the allocator is unvalidated (it failed its walk-forward test): the module only shadow-trades. Choose Real to keep it trading." }
          : undefined,
    }).then(res.reload);
  };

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

  return (
    <div className="stack" style={{ gap: 18 }}>
      <Card title="Strategy modules" sub={`Shadow keeps a paper journal; real also sends orders. At most ${d.max_real_positions || "∞"} real position${d.max_real_positions === 1 ? "" : "s"} at once across all modules.`} flush>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Module</th><th>Research</th><th>Mode</th><th>Allocator</th><th>Live evidence</th><th>Shadow</th><th>Real</th><th>Min equity</th></tr></thead>
            <tbody>
              {d.modules.map((m) => {
                const label = LABEL[m.module] ?? m.module;
                const ev = EVIDENCE[m.evidence.verdict];
                return (
                  <tr key={m.module}>
                    <td><b>{label}</b>{m.note && <div className="faint" style={{ fontSize: 12 }}>{m.note}</div>}
                      {m.kill_switch && <div style={{ marginTop: 6 }}><Badge tone="down" dot>Kill switch: {m.kill_switch.reason}</Badge>{" "}
                        <button className="btn sm" onClick={() => resetKill(m.module, label)}>Reset</button></div>}</td>
                    <td><Badge tone={m.gate === "PASSED" ? "up" : "down"}>{m.gate === "PASSED" ? "Passed" : "Failed"}</Badge></td>
                    <td><Seg value={m.mode} options={MODE_OPTS} onChange={(v) => v !== m.mode && setMode(m.module, label, v, m.gate, m.mode)} />
                      {m.real_now != null && <div style={{ marginTop: 6 }}><Badge tone={m.real_now ? "up" : "flat"} dot>{m.real_now ? "Sending real orders" : "Shadow only"}</Badge></div>}
                      {!m.real_now && m.why && <div className="faint" style={{ fontSize: 12, maxWidth: 240 }}>{m.why}</div>}</td>
                    <td>{m.allocator && <>
                      <span className="mono">{Math.round(m.allocator.p_positive * 100)}% edge</span>
                      {m.allocator.state && <div>{m.allocator.validated
                        ? <Badge tone={m.allocator.state === "real" ? "up" : "flat"}>Auto: {m.allocator.state}</Badge>
                        : <Badge tone="flat">Auto: {m.allocator.state === "real" ? "would be real · " : ""}shadow only</Badge>}</div>}
                      {m.allocator.explanation && <div className="faint" style={{ fontSize: 12, maxWidth: 260 }}>{m.allocator.explanation}</div>}
                    </>}</td>
                    <td><Badge tone={ev.tone}>{ev.text}</Badge><div className="faint mono" style={{ fontSize: 12 }}>{m.evidence.trades} trades</div></td>
                    <td className="mono">{m.shadow.trades} · {m.shadow.sum_pct >= 0 ? "+" : ""}{m.shadow.sum_pct.toFixed(2)}%</td>
                    <td className="mono">{m.real.error ? "–" : `${m.real.closed} closed · ${money(m.real.pnl)}${m.real.open ? ` · ${m.real.open} open` : ""}`}</td>
                    <td className="mono">{m.needs_equity ? `$${m.needs_equity}` : "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="faint" style={{ fontSize: 12.5, padding: "10px 16px" }}>
          {d.allocator_validated ? "Auto: the allocator decides real or shadow from each module's live evidence."
            : "Auto runs as shadow: the allocator failed its pre-registered walk-forward test, so it only shows its view (the % edge column)."}
          {" "}The kill switch stops real orders after a losing streak or drawdown 1.5× the module's worst in 15 years of replay; reset it here.
        </div>
      </Card>

      <Card title="Main engine styles" sub={`${d.legacy.some((l) => l.mode === "real") ? "The main engine is ON for the styles set to Real." : "The main engine is OFF: no style is set to Real, so it sends no orders."} Every style failed the research test (it loses money after broker costs). Shadow = scanned and tracked as if traded; Real = may send orders.`} flush>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Style</th><th>Mode</th><th>If traded (engine-ready setups)</th><th>All tracked setups</th></tr></thead>
            <tbody>
              {d.legacy.map((l) => {
                const style = l.module.replace("legacy:", "");
                const cf = l.counterfactual;
                const fmt = (s?: CfStats) => (s ? `${s.n} · ${s.mean_R >= 0 ? "+" : ""}${s.mean_R.toFixed(2)}R · ${s.win_pct}% win` : "–");
                return (
                  <tr key={l.module}>
                    <td><b>{style.replace("_", " ")}</b>{l.note && <div className="faint" style={{ fontSize: 12 }}>{l.note}</div>}</td>
                    <td>{l.mode === "off" ? <Badge tone="flat">Not scanned</Badge>
                      : <Seg value={l.mode} options={MODE_OPTS.filter((o) => o.value === "shadow" || o.value === "real")}
                          onChange={(v) => v !== l.mode && setMode(l.module, `Legacy ${style}`, v, "FAILED", l.mode)} />}</td>
                    <td className="mono">{fmt(cf?.engine_ready)}</td>
                    <td className="mono">{fmt(cf?.engine_rejected)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="faint" style={{ fontSize: 12.5, padding: "10px 16px" }}>
          Tracked results come from <span className="mono">tools/research/counterfactual.py</span>. A few weeks of overlapping setups is not evidence.
        </div>
      </Card>

      <Card title="Settings history" sub="Every change from this page is a new version of config/settings.json" flush>
        <div className="list">
          {d.settings_versions.length === 0 && <div className="list-item faint">No versions yet: the first change freezes today's file as v1.</div>}
          {d.settings_versions.map((v) => (
            <div key={v.version} className="list-item">
              <span className="mono" style={{ width: 48 }}>{v.version}</span>
              <span className="grow">{v.reason}<div className="faint" style={{ fontSize: 12 }}>{v.created} · {v.author}</div></span>
              {v.active ? <Badge tone="accent">Active</Badge> : <button className="btn sm" onClick={() => rollback(v)}>Restore</button>}
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
